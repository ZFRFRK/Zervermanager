from __future__ import annotations

import difflib

from . import core


import contextlib
import enum
import hashlib
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import uuid
from datetime import datetime

from . import auth
from . import constants


# Change Transaction

class _TxState(str, enum.Enum):
    PLANNED      = "planned"
    SNAPSHOTTING = "snapshotting"
    APPLYING     = "applying"
    VALIDATING   = "validating"
    RELOADING    = "reloading"
    VERIFYING    = "verifying"
    COMMITTED    = "committed"
    ROLLING_BACK = "rolling_back"
    ROLLED_BACK  = "rolled_back"
    ROLLBACK_FAILED = "rollback_failed"


class _Transaction:
    """Implements the snapshot→apply→validate→reload→verify→commit state machine."""

    def __init__(self, description: str, scope: list[str],
                 actor: str = "cli", dry_run: bool = False):
        self.id          = f"tx_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        self.description = description
        self.scope       = scope
        self.actor       = actor
        self.dry_run     = dry_run
        self.state       = _TxState.PLANNED
        self._steps: list[dict] = []            # journal of applied steps (for undo)
        self._before_files: dict[str, bytes|None] = {}  # path -> original content
        self._before_symlinks: dict[str, str|None] = {}  # path -> original target
        self._undo_actions: list[callable] = []
        self._irreversibles: list[str] = []
        self._validators: list[str] = []
        self._probes: list[callable] = []
        self._reloads: set[str] = set()
        self._snap_id = ""
        self._start_ts = time.time()
        auth._ensure_zm_dirs()
        self._journal_dir = os.path.join(auth.ZM_JOURNAL_DIR, self.id)
        os.makedirs(self._journal_dir, mode=0o700, exist_ok=True)
        self._write_manifest(_TxState.PLANNED)

    # journal helpers

    def _write_manifest(self, state: _TxState):
        m = {
            "id": self.id,
            "description": self.description,
            "scope": self.scope,
            "actor": self.actor,
            "started": datetime.utcnow().isoformat() + "Z",
            "state": state.value,
        }
        try:
            with open(os.path.join(self._journal_dir, "manifest.json"), "w") as f:
                json.dump(m, f, indent=2)
        except Exception:
            pass

    def _log_step(self, action: str, undo: str = "", result: str = "ok"):
        entry = {"action": action, "undo": undo, "result": result,
                 "ts": datetime.utcnow().isoformat() + "Z"}
        self._steps.append(entry)
        try:
            with open(os.path.join(self._journal_dir, "steps.jsonl"), "a") as f:
                f.write(json.dumps(entry) + "\n")
        except Exception:
            pass

    # pre-snapshot helpers

    def _snapshot_file(self, path: str):
        """Record the pre-change content of a file so we can restore it on rollback."""
        if path in self._before_files:
            return
        if os.path.isfile(path):
            with open(path, "rb") as f:
                self._before_files[path] = f.read()
        else:
            self._before_files[path] = None  # didn't exist → delete on rollback

    def _snapshot_symlink(self, path: str):
        if path in self._before_symlinks:
            return
        if os.path.islink(path):
            self._before_symlinks[path] = os.readlink(path)
        else:
            self._before_symlinks[path] = None

    # transaction primitives

    def preflight(self, *checks: auth.ValidatorResult):
        """Run preflight checks and raise on failure (before anything is touched)."""
        failures = [c for c in checks if not c.ok]
        if failures:
            msgs = "; ".join(c.msg for c in failures)
            raise RuntimeError(f"Preflight failed: {msgs}")

    def write(self, path: str, content: str | bytes):
        """Atomically write a file; snapshot the original first."""
        self._snapshot_file(path)
        if self.dry_run:
            print(f"  {_C_DIM}[dry-run] Would write: {path}{_C_RESET}")
            self._log_step(f"write:{path}", undo=f"restore:{path}")
            return
        os.makedirs(os.path.dirname(path) if os.path.dirname(path) else ".", exist_ok=True)
        mode = "wb" if isinstance(content, bytes) else "w"
        dir_ = os.path.dirname(os.path.abspath(path)) or "."
        with tempfile.NamedTemporaryFile(mode=mode, dir=dir_, delete=False) as tmp:
            tmp.write(content)
            tmp_name = tmp.name
        os.replace(tmp_name, path)  # atomic on POSIX
        self._log_step(f"write:{path}", undo=f"restore:{path}")
        # register undo
        before = self._before_files[path]
        def _undo_write(p=path, b=before):
            if b is None:
                if os.path.exists(p): os.remove(p)
            else:
                with open(p, "wb") as f: f.write(b)
        self._undo_actions.insert(0, _undo_write)

    def symlink(self, path: str, target: str):
        """Create or replace a symlink; snapshot original."""
        self._snapshot_symlink(path)
        if self.dry_run:
            print(f"  {_C_DIM}[dry-run] Would symlink: {path} → {target}{_C_RESET}")
            self._log_step(f"symlink:{path}", undo=f"restore_symlink:{path}")
            return
        if os.path.islink(path): os.unlink(path)
        os.symlink(target, path)
        self._log_step(f"symlink:{path}", undo=f"restore_symlink:{path}")
        before = self._before_symlinks[path]
        def _undo_sym(p=path, b=before):
            if os.path.islink(p): os.unlink(p)
            if b is not None: os.symlink(b, p)
        self._undo_actions.insert(0, _undo_sym)

    def remove_symlink(self, path: str):
        """Remove a symlink if it exists; snapshot first."""
        self._snapshot_symlink(path)
        if self.dry_run:
            print(f"  {_C_DIM}[dry-run] Would remove symlink: {path}{_C_RESET}")
            return
        if os.path.islink(path):
            os.unlink(path)
        before = self._before_symlinks[path]
        def _undo_rsym(p=path, b=before):
            if b is not None and not os.path.islink(p): os.symlink(b, p)
        self._undo_actions.insert(0, _undo_rsym)

    def run_cmd(self, cmd: list, undo_cmd: list | None = None, check: bool = True):
        """Run a subprocess command with an optional undo command."""
        if self.dry_run:
            print(f"  {_C_DIM}[dry-run] Would run: {' '.join(str(c) for c in cmd)}{_C_RESET}")
            self._log_step(f"cmd:{' '.join(str(c) for c in cmd)}")
            return
        r = subprocess.run(cmd, capture_output=True, text=True)
        self._log_step(f"cmd:{' '.join(str(c) for c in cmd)}",
                       undo=f"cmd:{' '.join(str(c) for c in undo_cmd)}" if undo_cmd else "",
                       result="ok" if r.returncode == 0 else f"rc={r.returncode}")
        if check and r.returncode != 0:
            raise RuntimeError(
                f"Command failed (rc={r.returncode}): {' '.join(str(c) for c in cmd)}\n"
                f"{r.stderr.strip()}"
            )
        if undo_cmd:
            def _undo_cmd(u=undo_cmd):
                subprocess.run(u, capture_output=True)
            self._undo_actions.insert(0, _undo_cmd)

    def irreversible(self, description: str):
        """Declare the next step as irreversible (cannot be undone)."""
        self._irreversibles.append(description)
        print(f"  ! Irreversible step: {description}")

    def validate(self, *subsystems: str):
        """Run validators for the given subsystems; raise on failure."""
        self._validators.extend(subsystems)
        for name in subsystems:
            result = auth.validate_subsystem(name)
            if not result.ok:
                raise RuntimeError(f"Validation failed ({name}): {result.msg}")

    def reload(self, *services: str):
        """Mark services for reload (deferred until commit or explicit call)."""
        self._reloads.update(services)

    def verify(self, *probes: auth.ValidatorResult):
        """Run functional probes; raise on failure."""
        failures = [p for p in probes if not p.ok]
        if failures:
            msgs = "; ".join(p.msg for p in failures)
            raise RuntimeError(f"Post-change verification failed: {msgs}")
        self._probes.extend([p.msg for p in probes])

    def add_probe(self, probe_fn: callable):
        """Add a lazy probe (called only on commit-verify)."""
        self._probes.append(probe_fn)

    # service reload

    def _do_reloads(self):
        for svc in self._reloads:
            r = subprocess.run(["systemctl", "is-active", svc],
                               capture_output=True, text=True)
            action = "reload" if r.stdout.strip() == "active" else "restart"
            subprocess.run(["systemctl", action, svc], capture_output=True)

    # rollback

    def _rollback(self):
        self.state = _TxState.ROLLING_BACK
        self._write_manifest(self.state)
        errors = []
        for fn in self._undo_actions:
            try:
                fn()
            except Exception as e:
                errors.append(str(e))
        # reload after rollback
        try:
            self._do_reloads()
        except Exception as e:
            errors.append(f"reload-after-rollback: {e}")
        if errors:
            self.state = _TxState.ROLLBACK_FAILED
            _raise_incident(
                "ROLLBACK_FAILED",
                severity="critical",
                evidence="\n".join(errors),
                tx_id=self.id,
            )
        else:
            self.state = _TxState.ROLLED_BACK
        self._write_manifest(self.state)
        return errors

    # context manager

    def __enter__(self):
        self.state = _TxState.SNAPSHOTTING
        self._write_manifest(self.state)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        duration_ms = int((time.time() - self._start_ts) * 1000)
        if exc_type is None:
            # Success path
            if not self.dry_run:
                self.state = _TxState.RELOADING
                self._write_manifest(self.state)
                self._do_reloads()
            self.state = _TxState.COMMITTED
            self._write_manifest(self.state)
            # Take a snapshot of committed state for undo
            try:
                snap_id = _snapshot_create(
                    label=f"post-commit: {self.description}",
                    trigger="post-change",
                    tx_id=self.id,
                )
                self._snap_id = snap_id
            except Exception:
                pass
            auth.audit(
                actor=self.actor,
                action=self.description,
                tx_id=self.id,
                snap_id=self._snap_id,
                result="committed",
                duration_ms=duration_ms,
                validators=self._validators,
                probes=[p if isinstance(p, str) else str(p) for p in self._probes],
            )
            return False  # don't suppress
        # Failure path → rollback
        errors = self._rollback()
        auth.audit(
            actor=self.actor,
            action=self.description,
            tx_id=self.id,
            result="rolled_back",
            duration_ms=duration_ms,
            extra={"rollback_errors": errors, "exception": str(exc_val)},
        )
        return False  # re-raise original exception


# Convenience alias for the context manager
_C_DIM   = "\033[2m"
_C_RESET = "\033[0m"


@contextlib.contextmanager
def change(description: str, scope: list[str],
           actor: str = "cli", dry_run: bool = False):
    """Entry-point: use `with change(...) as tx:` to wrap any mutation."""
    with auth.operation_lock(actor, description):
        tx = _Transaction(description, scope, actor=actor, dry_run=dry_run)
        with tx:
            yield tx


# Snapshot system

_CONFIG_SCOPE_PATHS = [
    "/etc/nginx", "/etc/apache2", "/etc/bind", "/etc/postfix",
    "/etc/dovecot", "/etc/roundcube", "/etc/mailname",
    "/etc/ufw", "/etc/vsftpd.conf", "/etc/samba/smb.conf",
    "/etc/servermanager",
]
_MAX_AUTO_SNAPSHOTS  = 30
_SNAPSHOT_MAX_MB     = 500
_TRASH_RETENTION_DAYS = 14


def _snapshot_id() -> str:
    return f"snap_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"


def _snapshot_create(
    label: str = "",
    trigger: str = "manual",
    tx_id: str = "",
    paths: list[str] | None = None,
) -> str:
    """Create a snapshot of the config scope. Returns snap_id."""
    auth._ensure_zm_dirs()
    sid = _snapshot_id()
    snap_dir = os.path.join(auth.ZM_SNAPSHOT_DIR, sid)
    os.makedirs(snap_dir, mode=0o700)

    scope = paths or _CONFIG_SCOPE_PATHS
    # A missing zstd makes tar fail without raising, so pick the format up front.
    packed = shutil.which("zstd") is not None
    tar_path = os.path.join(snap_dir, "files.tar.zst" if packed else "files.tar.gz")
    existing = [p for p in scope if os.path.exists(p)]
    if existing:
        result = subprocess.run(
            ["tar", "--zstd" if packed else "--gzip", "-cpf", tar_path, "--ignore-failed-read"] + existing,
            capture_output=True, timeout=60)
        if result.returncode > 1:       # 1 only means a file changed while being read
            shutil.rmtree(snap_dir, ignore_errors=True)
            print("  Snapshot failed: could not archive the configuration.")
            return ""

    # SHA256 checksums
    sha_path = os.path.join(snap_dir, "SHA256SUMS")
    if os.path.exists(tar_path):
        r = subprocess.run(["sha256sum", tar_path], capture_output=True, text=True)
        with open(sha_path, "w") as f:
            f.write(r.stdout)

    # Service state
    services_state = {}
    for svc in ("nginx", "apache2", "bind9", "postfix", "dovecot"):
        r = subprocess.run(["systemctl", "is-active", svc],
                           capture_output=True, text=True)
        services_state[svc] = {"active": r.stdout.strip() == "active"}

    manifest = {
        "id": sid,
        "created": datetime.utcnow().isoformat() + "Z",
        "trigger": trigger,
        "tx": tx_id,
        "label": label,
        "lkg": False,
        "scope": scope,
        "services": services_state,
        "size_bytes": os.path.getsize(tar_path) if os.path.exists(tar_path) else 0,
    }
    with open(os.path.join(snap_dir, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=2)
    os.chmod(snap_dir, 0o700)

    _snapshot_prune()
    return sid


def snapshot_list() -> list[dict]:
    """List all snapshots, newest first."""
    auth._ensure_zm_dirs()
    snaps = []
    for entry in os.scandir(auth.ZM_SNAPSHOT_DIR):
        if not entry.is_dir():
            continue
        mf = os.path.join(entry.path, "manifest.json")
        try:
            with open(mf) as f:
                snaps.append(json.load(f))
        except Exception:
            pass
    snaps.sort(key=lambda s: s.get("created", ""), reverse=True)
    return snaps


_SNAP_ID_RE = re.compile(r"snap_[A-Za-z0-9_]+")


def _unpack(snap_id: str, target: str) -> bool:
    """Extract a snapshot into `target`. False if it is missing, damaged or empty."""
    if not _SNAP_ID_RE.fullmatch(snap_id):
        return False
    for ext in (".tar.zst", ".tar.gz"):
        archive = os.path.join(auth.ZM_SNAPSHOT_DIR, snap_id, f"files{ext}")
        if os.path.exists(archive) and os.path.getsize(archive):
            result = subprocess.run(["tar", "-xpf", archive, "-C", target],
                                    capture_output=True, timeout=120)
            return result.returncode == 0 and bool(os.listdir(target))
    return False


def _lines(path: str) -> list:
    if os.path.islink(path):
        return [f"link to {os.readlink(path)}\n"]
    try:
        with open(path, encoding="utf-8") as f:
            return f.readlines()
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError):
        return [f"(binary or unreadable, {os.path.getsize(path)} bytes)\n"]


def snapshot_diff(snap_id: str) -> str:
    """Changes to the snapshot's files since it was taken."""
    with tempfile.TemporaryDirectory() as tmp:
        if not _unpack(snap_id, tmp):
            return "Snapshot archive not found or empty."
        chunks = []
        for root, _, files in os.walk(tmp):
            for name in files:
                saved = os.path.join(root, name)
                live = "/" + os.path.relpath(saved, tmp)
                chunks += difflib.unified_diff(_lines(saved), _lines(live), f"snapshot{live}", live)
    return "".join(chunks) or "(no differences)"


def snapshot_restore(snap_id: str, only: list[str] | None = None, dry_run: bool = False) -> bool:
    """Restore a snapshot (transactionally). Returns True on success."""
    snap_dir = os.path.join(auth.ZM_SNAPSHOT_DIR, snap_id)
    if not os.path.isdir(snap_dir):
        return False

    # Verify checksum
    sha_path = os.path.join(snap_dir, "SHA256SUMS")
    tar_path = None
    for ext in (".tar.zst", ".tar.gz"):
        p = os.path.join(snap_dir, f"files{ext}")
        if os.path.exists(p):
            tar_path = p
            break
    if tar_path and os.path.exists(sha_path):
        r = subprocess.run(["sha256sum", "-c", sha_path], capture_output=True, cwd=snap_dir)
        if r.returncode != 0:
            print(f"  \033[91m✗ Snapshot {snap_id} checksum mismatch — refusing to restore.\033[0m")
            return False

    if dry_run:
        print(f"  [dry-run] Would restore snapshot {snap_id}")
        print(snapshot_diff(snap_id))
        return True

    # Restore as a transaction
    with tempfile.TemporaryDirectory() as tmp:
        if not _unpack(snap_id, tmp):
            print("  Snapshot archive is missing or empty. Nothing was restored.")
            return False
        complete = True
        for root, _, files in os.walk(tmp):
            for name in files:
                src = os.path.join(root, name)
                dst = "/" + os.path.relpath(src, tmp)
                if only and not any(dst.startswith(o) for o in only):
                    continue
                try:
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    if os.path.islink(src):     # keep sites-enabled entries as links
                        if os.path.lexists(dst):
                            os.remove(dst)
                        os.symlink(os.readlink(src), dst)
                    else:
                        if os.path.islink(dst):     # never write through a link
                            os.remove(dst)
                        shutil.copy2(src, dst)
                except OSError as e:
                    complete = False
                    print(f"  ! Could not restore {dst}: {e}")
        if not complete:
            return False

    auth.audit(actor="cli", action=f"snapshot.restore:{snap_id}", result="committed")
    return True


def _snapshot_prune():
    """Prune old auto-snapshots according to retention policy."""
    try:
        snaps = snapshot_list()
        auto = [s for s in snaps if s.get("trigger") in ("auto", "pre-change", "post-change")]
        if len(auto) > _MAX_AUTO_SNAPSHOTS:
            for s in auto[_MAX_AUTO_SNAPSHOTS:]:
                if s.get("lkg"):
                    continue
                snap_dir = os.path.join(auth.ZM_SNAPSHOT_DIR, s["id"])
                shutil.rmtree(snap_dir, ignore_errors=True)
    except Exception:
        pass


# Trash (archive-before-delete)

def trash_archive(kind: str, name: str, paths: list[str], extra_fn: callable | None = None) -> str:
    """Archive paths into trash before destructive deletion. Returns trash_id."""
    auth._ensure_zm_dirs()
    ts   = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    tid  = f"{ts}-{kind}-{name}"
    tdir = os.path.join(auth.ZM_TRASH_DIR, tid)
    os.makedirs(tdir, mode=0o700)

    if extra_fn:
        try:
            extra_fn(tdir)
        except Exception as e:
            print(f"  ! Trash extra-fn failed: {e}")

    existing = [p for p in paths if os.path.exists(p)]
    if existing:
        tar_path = os.path.join(tdir, "archive.tar.gz")
        subprocess.run(["tar", "-czpf", tar_path, "--ignore-failed-read"] + existing,
                       capture_output=True, timeout=120)

    with open(os.path.join(tdir, "meta.json"), "w") as f:
        json.dump({"id": tid, "kind": kind, "name": name,
                   "created": datetime.utcnow().isoformat() + "Z",
                   "paths": paths}, f, indent=2)
    return tid


def trash_mysqldump(db_name: str, dest_dir: str):
    """Dump a MySQL/MariaDB database into dest_dir (used as trash extra_fn)."""
    dump_path = os.path.join(dest_dir, f"{db_name}.sql.gz")
    subprocess.run(["sh", "-c", f"mysqldump {db_name} | gzip > {dump_path}"],
                   capture_output=True, timeout=300)


def trash_list() -> list[dict]:
    auth._ensure_zm_dirs()
    items = []
    for entry in os.scandir(auth.ZM_TRASH_DIR):
        mf = os.path.join(entry.path, "meta.json")
        try:
            with open(mf) as f:
                items.append(json.load(f))
        except Exception:
            pass
    items.sort(key=lambda i: i.get("created", ""), reverse=True)
    return items


def trash_restore(trash_id: str) -> bool:
    tdir = os.path.join(auth.ZM_TRASH_DIR, trash_id)
    tar  = os.path.join(tdir, "archive.tar.gz")
    if not os.path.exists(tar):
        return False
    r = subprocess.run(["tar", "-xzpf", tar, "-C", "/", "--keep-directory-symlink"],
                       capture_output=True, timeout=120)
    return r.returncode == 0


def trash_purge(older_than_days: int = _TRASH_RETENTION_DAYS):
    cutoff = time.time() - older_than_days * 86400
    for item in trash_list():
        try:
            ts_str = item.get("created", "")
            ts = datetime.fromisoformat(ts_str.rstrip("Z")).timestamp()
            if ts < cutoff:
                shutil.rmtree(os.path.join(auth.ZM_TRASH_DIR, item["id"]), ignore_errors=True)
        except Exception:
            pass


# Incidents

_INCIDENTS: dict[str, dict] = {}  # incident_id -> incident dict
_INCIDENTS_LOCK = threading.Lock()


def _raise_incident(source: str, severity: str = "medium",
                    evidence: str = "", suggested_action: str = "",
                    tx_id: str = "") -> str:
    """Create or merge an incident. Returns incident_id."""
    iid = f"inc_{source.lower().replace(' ', '_')}_{uuid.uuid4().hex[:4]}"
    now = datetime.utcnow().isoformat() + "Z"
    incident = {
        "id": iid,
        "severity": severity,
        "source": source,
        "first_seen": now,
        "last_seen": now,
        "count": 1,
        "evidence": evidence,
        "suggested_action": suggested_action,
        "tx": tx_id,
        "status": "open",
    }
    with _INCIDENTS_LOCK:
        # Merge duplicates (same source + severity)
        for existing in _INCIDENTS.values():
            if (existing["source"] == source
                    and existing["severity"] == severity
                    and existing["status"] == "open"):
                existing["last_seen"] = now
                existing["count"] += 1
                if evidence:
                    existing["evidence"] = evidence
                iid = existing["id"]
                incident = existing
                break
        else:
            _INCIDENTS[iid] = incident

    # Persist
    try:
        with open(auth.ZM_INCIDENTS_LOG, "a") as f:
            f.write(json.dumps(incident) + "\n")
    except Exception:
        pass
    return iid


def incidents_list(status: str = "open") -> list[dict]:
    with _INCIDENTS_LOCK:       # other threads may add incidents mid-iteration
        return [i for i in _INCIDENTS.values() if i["status"] == status]


def incident_ack(incident_id: str):
    if incident_id in _INCIDENTS:
        _INCIDENTS[incident_id]["status"] = "ack"


def incident_resolve(incident_id: str):
    if incident_id in _INCIDENTS:
        _INCIDENTS[incident_id]["status"] = "resolved"


# Desired-state registry

def _load_state() -> dict:
    try:
        with open(auth.ZM_STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {"services": {}, "vhosts": {}, "zones": {}, "lkg": None}


def _save_state(state: dict):
    auth._ensure_zm_dirs()
    with open(auth.ZM_STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


def state_register_service(name: str, active: bool = True, port: int | None = None):
    s = _load_state()
    s["services"][name] = {"active": active, "port": port}
    _save_state(s)


def state_register_vhost(domain: str, server: str, config_hash: str = ""):
    s = _load_state()
    s["vhosts"][domain] = {"server": server, "hash": config_hash}
    _save_state(s)


def state_set_lkg(snap_id: str):
    s = _load_state()
    s["lkg"] = snap_id
    _save_state(s)
    # Mark the snapshot manifest
    mf = os.path.join(auth.ZM_SNAPSHOT_DIR, snap_id, "manifest.json")
    if os.path.exists(mf):
        try:
            with open(mf) as f:
                m = json.load(f)
            m["lkg"] = True
            with open(mf, "w") as f:
                json.dump(m, f, indent=2)
        except Exception:
            pass


# Watchdog thread

class _Watchdog(threading.Thread):
    """Background daemon that checks service health, drift, port conflicts, and resources."""

    CHECKS = {
        "service_health":  10,
        "port_conflicts":  60,
        "config_drift":    300,
        "disk_pressure":   60,
        "cert_expiry":     86400,
        "log_patterns":    60,
        "front_door":      120,
        "dns_health":      300,
        "mail_health":     300,
        "failed_units":    60,
    }

    def __init__(self):
        super().__init__(daemon=True, name="ZM-Watchdog")
        self._last_run: dict[str, float] = {}
        self._stop_evt = threading.Event()

    def stop(self):
        self._stop_evt.set()

    def run(self):
        while not self._stop_evt.wait(timeout=5):
            now = time.time()
            for check, interval in self.CHECKS.items():
                last = self._last_run.get(check, 0)
                if now - last >= interval:
                    self._last_run[check] = now
                    with contextlib.suppress(Exception):
                        getattr(self, f"_check_{check}")()

    # Individual checks

    def _check_service_health(self):
        state = _load_state()
        for svc, meta in state.get("services", {}).items():
            if not meta.get("active"):
                continue
            r = subprocess.run(["systemctl", "is-active", svc], capture_output=True, text=True)
            if r.stdout.strip() != "active":
                _raise_incident(f"service_down:{svc}", severity="high",
                                evidence=f"{svc} is {r.stdout.strip()}",
                                suggested_action=f"Run: systemctl restart {svc}")
                self._autoheal_service(svc)

    def _autoheal_service(self, svc: str):
        """Restart a stopped managed service if its config validates (max 3/hr)."""
        key = f"autoheal:{svc}"
        now = time.time()
        bucket = _AUTOHEAL_COUNTS.setdefault(key, [])
        _AUTOHEAL_COUNTS[key] = [t for t in bucket if now - t < 3600]
        if len(_AUTOHEAL_COUNTS[key]) >= 3:
            _raise_incident(f"autoheal_circuit_open:{svc}", severity="high",
                            evidence="Auto-restart circuit breaker open (3 restarts/hr).",
                            suggested_action="Investigate the service manually.")
            return
        _AUTOHEAL_COUNTS[key].append(now)
        subprocess.run(["systemctl", "restart", svc], capture_output=True, timeout=30)
        auth.audit(actor="watchdog", action=f"autoheal.restart:{svc}", result="ok")

    def _check_port_conflicts(self):
        state = _load_state()
        reserved = {8080, 8443, 22}
        for svc, meta in state.get("services", {}).items():
            if meta.get("port"):
                reserved.add(meta["port"])
        out = subprocess.run(["ss", "-H", "-ltnp"], capture_output=True, text=True).stdout
        for line in out.splitlines():
            m = re.search(r':(\d+)\s', line)
            if not m:
                continue
            port = int(m.group(1))
            if port in reserved:
                procs = re.findall(r'users:\(\("([^"]+)",pid=(\d+)', line)
                for name, pid in procs:
                    if name not in ("nginx", "apache2", "httpd", "python3", "python"):
                        _raise_incident(
                            f"port_conflict:{port}",
                            severity="high",
                            evidence=f"Port {port} held by {name} (pid {pid})",
                            suggested_action=f"Stop {name} or reassign port {port}.",
                        )

    def _check_config_drift(self):
        """Detect files managed by the tool that have been edited externally."""
        state = _load_state()
        for domain, meta in state.get("vhosts", {}).items():
            for conf_dir in ("/etc/nginx/sites-available", "/etc/apache2/sites-available"):
                path = f"{conf_dir}/{domain}.conf"
                if not os.path.exists(path):
                    continue
                with open(path, "rb") as f:
                    current_hash = hashlib.sha256(f.read()).hexdigest()[:16]
                if meta.get("hash") and current_hash != meta["hash"]:
                    _raise_incident(
                        f"config_drift:{domain}",
                        severity="low",
                        evidence=f"{path} was edited outside the tool.",
                        suggested_action="Review the change or click 'Adopt' to accept it.",
                    )

    def _check_disk_pressure(self):
        for path in ("/", "/var", "/etc"):
            try:
                st = os.statvfs(path)
                used_pct = 100 - (st.f_bavail * 100 // st.f_blocks) if st.f_blocks else 0
                if used_pct >= 90:
                    _raise_incident(f"disk_critical:{path}", severity="high",
                                    evidence=f"Disk on {path}: {used_pct}% used",
                                    suggested_action="Free disk space immediately.")
                elif used_pct >= 80:
                    _raise_incident(f"disk_warning:{path}", severity="medium",
                                    evidence=f"Disk on {path}: {used_pct}% used")
            except Exception:
                pass

    def _check_cert_expiry(self):
        import ssl as _ssl
        state = _load_state()
        for domain in state.get("vhosts", {}):
            try:
                ctx = _ssl.create_default_context()
                with ctx.wrap_socket(socket.socket(), server_hostname=domain) as s:
                    s.settimeout(5)
                    s.connect((domain, 443))
                    cert = s.getpeercert()
                    expire = datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z")
                    days_left = (expire - datetime.utcnow()).days
                    if days_left <= 7:
                        _raise_incident(f"cert_expiry:{domain}", severity="high",
                                        evidence=f"Certificate expires in {days_left} days.",
                                        suggested_action="Renew the TLS certificate.")
                    elif days_left <= 30:
                        _raise_incident(f"cert_expiry:{domain}", severity="medium",
                                        evidence=f"Certificate expires in {days_left} days.")
            except Exception:
                pass

    def _check_log_patterns(self):
        pattern = re.compile(r'emerg|crit|fatal|panic', re.I)
        logs = ["/var/log/nginx/error.log", "/var/log/apache2/error.log",
                "/var/log/mail.err"]
        for log in logs:
            try:
                with open(log) as f:
                    f.seek(0, 2)
                    size = f.tell()
                    f.seek(max(0, size - 4096))
                    tail = f.read()
                matches = [l for l in tail.splitlines() if pattern.search(l)]
                if matches:
                    _raise_incident(f"log_pattern:{os.path.basename(log)}",
                                    severity="medium",
                                    evidence="\n".join(matches[-3:]))
            except Exception:
                pass

    def _check_front_door(self):
        state = _load_state()
        for domain in list(state.get("vhosts", {}))[:5]:  # cap at 5
            result = auth.probe_http("http://127.0.0.1/", host=domain)
            if not result.ok:
                _raise_incident(f"front_door:{domain}", severity="medium",
                                evidence=result.msg,
                                suggested_action="Check nginx/Apache config for this vhost.")

    def _check_dns_health(self):
        state = _load_state()
        for domain in list(state.get("zones", {}))[:5]:
            result = auth.probe_dns_record(domain)
            if not result.ok:
                _raise_incident(f"dns_health:{domain}", severity="medium", evidence=result.msg)

    def _check_mail_health(self):
        if not os.path.exists("/usr/sbin/postfix"):
            return
        result = auth.probe_port_listening(25)
        if not result.ok:
            _raise_incident("mail_smtp_down", severity="high", evidence=result.msg,
                            suggested_action="Check Postfix: systemctl status postfix")
        result = auth.probe_port_listening(143)
        if not result.ok:
            _raise_incident("mail_imap_down", severity="high", evidence=result.msg,
                            suggested_action="Check Dovecot: systemctl status dovecot")

    def _check_failed_units(self):
        r = subprocess.run(["systemctl", "--failed", "--no-pager", "--plain"],
                           capture_output=True, text=True)
        if "0 loaded units" not in r.stdout and r.stdout.strip():
            lines = [l for l in r.stdout.splitlines() if "●" in l or "UNIT" in l]
            if lines:
                _raise_incident("failed_systemd_units", severity="medium",
                                evidence="\n".join(lines[:5]),
                                suggested_action="Check with: systemctl --failed")


_AUTOHEAL_COUNTS: dict[str, list] = {}
_watchdog: _Watchdog | None = None


def watchdog_start():
    global _watchdog
    if _watchdog is None or not _watchdog.is_alive():
        _watchdog = _Watchdog()
        _watchdog.start()


def watchdog_stop():
    global _watchdog
    if _watchdog:
        _watchdog.stop()
        _watchdog = None


# Dead-man's switch

_DEADMAN_TIMERS: dict[str, dict] = {}   # tx_id -> {"timer": Timer, "tx_id": str}


def deadman_arm(tx_id: str, timeout_s: int = 60,
                rollback_fn: callable | None = None):
    """Arm a dead-man's switch for a risky change. Call deadman_confirm() to cancel."""
    def _fire():
        print(f"\n  ! Dead-man's switch fired — reverting {tx_id}")
        if rollback_fn:
            try:
                rollback_fn()
                auth.audit(actor="deadman", action=f"deadman.revert:{tx_id}", result="ok")
            except Exception as e:
                auth.audit(actor="deadman", action=f"deadman.revert:{tx_id}",
                      result="failed", extra={"error": str(e)})
        _DEADMAN_TIMERS.pop(tx_id, None)

    t = threading.Timer(timeout_s, _fire)
    t.daemon = True
    _DEADMAN_TIMERS[tx_id] = {"timer": t, "tx_id": tx_id}
    t.start()


def deadman_confirm(tx_id: str) -> bool:
    """Confirm a risky change, cancelling the dead-man's timer. Returns True if was armed."""
    entry = _DEADMAN_TIMERS.pop(tx_id, None)
    if entry:
        entry["timer"].cancel()
        auth.audit(actor="user", action=f"deadman.confirmed:{tx_id}", result="ok")
        return True
    return False


# Job runner & crash recovery

_JOBS: dict[str, dict] = {}
_JOB_LOG_DIR = f"{constants.ZM_STATE_DIR}/job_logs"


def _job_log_path(job_id: str) -> str:
    return os.path.join(_JOB_LOG_DIR, f"{job_id}.log")


def job_submit(fn: callable, description: str, actor: str = "web") -> str:
    """Submit a function to run in a background thread. Returns job_id."""
    auth._ensure_zm_dirs()
    os.makedirs(_JOB_LOG_DIR, mode=0o700, exist_ok=True)
    job_id = f"job_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    log_path = _job_log_path(job_id)

    _JOBS[job_id] = {
        "id": job_id,
        "description": description,
        "actor": actor,
        "status": "queued",
        "started": None,
        "finished": None,
        "success": None,
        "log_path": log_path,
    }

    def _run():
        _JOBS[job_id]["status"] = "running"
        _JOBS[job_id]["started"] = datetime.utcnow().isoformat() + "Z"
        try:
            with open(log_path, "w", buffering=1) as log_f:
                # Redirect stdout/stderr to log file for the duration
                old_out, old_err = sys.stdout, sys.stderr

                class _Tee:
                    def __init__(self, original, logfile):
                        self.orig = original
                        self.log  = logfile
                    def write(self, t):
                        self.orig.write(t)
                        self.log.write(t)
                    def flush(self):
                        with contextlib.suppress(BaseException): self.orig.flush()
                        with contextlib.suppress(BaseException): self.log.flush()
                    def isatty(self): return False
                    def fileno(self): raise io.UnsupportedOperation()

                sys.stdout = _Tee(old_out, log_f)
                sys.stderr = _Tee(old_err, log_f)
                try:
                    fn()
                    _JOBS[job_id]["success"] = True
                except Exception:
                    traceback.print_exc()
                    _JOBS[job_id]["success"] = False
                finally:
                    sys.stdout = old_out
                    sys.stderr = old_err
        except Exception:
            _JOBS[job_id]["success"] = False
        finally:
            _JOBS[job_id]["status"]   = "done"
            _JOBS[job_id]["finished"] = datetime.utcnow().isoformat() + "Z"

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    return job_id


def job_status(job_id: str) -> dict | None:
    return _JOBS.get(job_id)


def job_log_tail(job_id: str, from_offset: int = 0) -> tuple[str, int]:
    """Return (new_log_text, new_offset) for incremental streaming."""
    log_path = _job_log_path(job_id)
    try:
        with open(log_path, errors="replace") as f:
            f.seek(from_offset)
            text = f.read()
            return text, f.tell()
    except Exception:
        return "", from_offset


def _startup_journal_recovery():
    """Scan journal for non-terminal transactions and raise critical incidents."""
    if not os.path.isdir(auth.ZM_JOURNAL_DIR):
        return
    terminal = {_TxState.COMMITTED.value, _TxState.ROLLED_BACK.value,
                _TxState.ROLLBACK_FAILED.value}
    for entry in os.scandir(auth.ZM_JOURNAL_DIR):
        mf = os.path.join(entry.path, "manifest.json")
        try:
            with open(mf) as f:
                m = json.load(f)
        except Exception:
            continue
        if m.get("state") not in terminal:
            _raise_incident(
                f"interrupted_tx:{m['id']}",
                severity="critical",
                evidence=f"Transaction '{m.get('description', m['id'])}' was "
                         f"interrupted in state '{m.get('state')}'.",
                suggested_action="Roll back, continue, or ignore from the Recovery menu.",
                tx_id=m["id"],
            )
            auth._SAFE_MODE = True


def _safe_flag() -> str:
    return os.path.join(constants.ZM_STATE_DIR, "safe-mode")


def is_safe_mode() -> bool:
    return auth._SAFE_MODE or os.path.exists(_safe_flag())


def safe_mode_on():
    """Stays on across restarts until turned off."""
    auth._SAFE_MODE = True
    try:
        os.makedirs(constants.ZM_STATE_DIR, mode=0o700, exist_ok=True)
        with open(_safe_flag(), "w"):
            pass
    except OSError as e:
        core.warn(f"Safe mode could not be saved (use sudo): {e}")


def safe_mode_off():
    auth._SAFE_MODE = False
    try:
        if os.path.exists(_safe_flag()):
            os.remove(_safe_flag())
    except OSError as e:
        core.warn(f"Safe mode could not be turned off (use sudo): {e}")


# Version handshake

API_VERSION = "2.0.0"   # increment when the API surface changes


#  CLI — Recovery commands (zervermanager snapshot/changes/trash/doctor/audit)

def cli_snapshot_create(label: str = "", deep: bool = False) -> str:
    sid = _snapshot_create(label=label or "manual", trigger="manual")
    print(f"  Snapshot created: {sid}")
    return sid


def cli_snapshot_list():
    for s in snapshot_list():
        lkg = " [LKG]" if s.get("lkg") else ""
        print(f"  {s['id']}  {s.get('created','?')}  {s.get('trigger','?')}  "
              f"{s.get('label','')}  {s.get('size_bytes',0)//1024} KB{lkg}")


def cli_snapshot_diff(snap_id: str):
    print(snapshot_diff(snap_id))


def cli_snapshot_restore(snap_id: str, only: list[str] | None = None, dry_run: bool = False):
    ok_flag = snapshot_restore(snap_id, only=only, dry_run=dry_run)
    if ok_flag:
        print(f"  Snapshot {snap_id} restored.")
    else:
        print(f"  Failed to restore snapshot {snap_id}.")


def cli_audit_tail(n: int = 50):
    try:
        with open(auth.ZM_AUDIT_LOG) as f:
            lines = f.readlines()
        for line in lines[-n:]:
            try:
                e = json.loads(line)
                print(f"  {e.get('ts','')}  {e.get('actor','')}  "
                      f"{e.get('action','')}  [{e.get('result','')}]")
            except Exception:
                print(f"  {line.strip()}")
    except FileNotFoundError:
        print("  Audit log is empty.")


def cli_doctor(subsystems: list[str] | None = None, fix: bool = False):
    """Generalised check/repair."""
    targets = subsystems or ["nginx", "apache2", "named", "postfix", "dovecot"]
    packages = {"named": "bind9", "dovecot": "dovecot-core"}
    for name in targets:
        if not core.DRY_RUN and not core.is_installed(packages.get(name, name)):
            print(f"  - {name}: not installed")
            continue
        result = auth.validate_subsystem(name)
        if result.ok:
            print(f"  \033[92m✓ {name}: ok\033[0m")
            if fix and core.service_statuses([name])[name] == "stopped":
                done = core.run(["systemctl", "restart", name]).returncode == 0
                print(f"    {name} was stopped: " + ("restarted" if done else "restart failed"))
        else:
            print(f"  \033[91m✗ {name}: {result.msg}\033[0m")


def cli_auth_reset(new_password: str):
    auth.auth_reset(new_password)
    print("  Admin password updated.")


#  Startup self-check (Phase 0 / §9.10)

def startup_selfcheck():
    """Verify that all functions referenced in the handler table actually exist.
    Prints a warning for each missing function but does not abort."""
    _HANDLER_NAMES = [
        "create_full_site", "create_lamp_site", "create_lemp_site",
        "create_forward_zone", "create_reverse_zone",
        "setup_mail_server", "add_mail_user", "delete_mail_user",
        "setup_phpmyadmin", "delete_phpmyadmin",
        "setup_ftp_server", "delete_ftp_server",
        "setup_samba", "delete_samba",
        "install_docker", "docker_system_cleanup",
        "mariadb_create_database", "mariadb_drop_database",
        "mariadb_list_databases", "mariadb_create_user", "mariadb_drop_user",
        "diagnose_mail", "repair_mail",
        "reload_all_services",
    ]
    import builtins
    g = set().union(*[vars(m) for n, m in list(sys.modules.items()) if n.startswith("zm.")])
    missing = [name for name in _HANDLER_NAMES
               if name not in g and not hasattr(builtins, name)]
    for name in missing:
        print(f"  \033[93m! startup_selfcheck: function '{name}' not found "
              f"(referenced in handler table but not defined).\033[0m")
    return missing
