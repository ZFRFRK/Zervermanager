from __future__ import annotations

import contextlib
import fcntl
import hashlib
import hmac
import ipaddress
import json
import os
import re
import socket
import subprocess
import threading
import time
import uuid
from datetime import datetime
from functools import wraps

from . import constants
from . import webserver


SCRIPT_VERSION = "1.5.0"
ZM_JOURNAL_DIR   = f"{constants.ZM_STATE_DIR}/journal"
ZM_SNAPSHOT_DIR  = f"{constants.ZM_STATE_DIR}/snapshots"
ZM_TRASH_DIR     = f"{constants.ZM_STATE_DIR}/trash"
ZM_LOCK_DIR      = f"{constants.ZM_STATE_DIR}/lock"
ZM_INCIDENTS_LOG = f"{constants.ZM_STATE_DIR}/incidents.jsonl"
ZM_STATE_FILE    = f"{constants.ZM_STATE_DIR}/state.json"
ZM_AUTH_FILE     = "/etc/zervermanager/auth.json"
ZM_AUDIT_LOG     = "/var/log/zervermanager/audit.jsonl"

# Auth (session, scrypt, CSRF)

_SESSION_STORE: dict = {}          # session_id -> {"actor": str, "ts": float, "csrf": str}
_LOGIN_ATTEMPTS: dict = {}         # ip -> [timestamps]
_SESSION_TTL   = 86400 * 7         # 7 days
_LOGIN_RATE    = 10                # max attempts per window
_LOGIN_WINDOW  = 300               # 5 minutes
_SAFE_MODE     = False             # toggled by startup recovery or manual override

def _ensure_zm_dirs():
    """Create all runtime directories with strict permissions."""
    for d in (constants.ZM_STATE_DIR, ZM_JOURNAL_DIR, ZM_SNAPSHOT_DIR,
              ZM_TRASH_DIR, ZM_LOCK_DIR):
        os.makedirs(d, mode=0o700, exist_ok=True)
    audit_dir = os.path.dirname(ZM_AUDIT_LOG)
    os.makedirs(audit_dir, mode=0o750, exist_ok=True)
    os.makedirs(os.path.dirname(ZM_AUTH_FILE), mode=0o700, exist_ok=True)


def _load_auth_config() -> dict:
    """Load auth.json, return {} if missing or corrupt."""
    try:
        with open(ZM_AUTH_FILE) as f:
            return json.load(f)
    except Exception:
        return {}


def _save_auth_config(cfg: dict):
    _ensure_zm_dirs()
    with open(ZM_AUTH_FILE, "w") as f:
        json.dump(cfg, f, indent=2)
    os.chmod(ZM_AUTH_FILE, 0o600)


def _hash_password(password: str) -> str:
    """Hash a password with scrypt via stdlib hashlib."""
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)
    return salt.hex() + ":" + dk.hex()


def _verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, dk_hex = stored.split(":")
        salt = bytes.fromhex(salt_hex)
        dk   = bytes.fromhex(dk_hex)
        candidate = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)
        return hmac.compare_digest(candidate, dk)
    except Exception:
        return False


def auth_init(admin_password: str):
    """Initialise auth config with a single admin account."""
    cfg = {"admin": {"hash": _hash_password(admin_password), "role": "admin"}}
    cfg["session_secret"] = os.urandom(32).hex()
    _save_auth_config(cfg)


def auth_reset(new_password: str):
    """CLI: reset the admin password."""
    cfg = _load_auth_config()
    if "admin" not in cfg:
        cfg["admin"] = {"role": "admin"}
    cfg["admin"]["hash"] = _hash_password(new_password)
    _save_auth_config(cfg)


def auth_login(username: str, password: str, client_ip: str = "") -> tuple[bool, str]:
    """Attempt login. Returns (success, session_id_or_error)."""
    # Rate limiting
    now = time.time()
    bucket = _LOGIN_ATTEMPTS.setdefault(client_ip, [])
    _LOGIN_ATTEMPTS[client_ip] = [t for t in bucket if now - t < _LOGIN_WINDOW]
    if len(_LOGIN_ATTEMPTS[client_ip]) >= _LOGIN_RATE:
        return False, "Too many attempts — try again later."
    _LOGIN_ATTEMPTS[client_ip].append(now)

    cfg = _load_auth_config()
    user = cfg.get(username)
    if not user or not _verify_password(password, user.get("hash", "")):
        return False, "Invalid credentials."

    sid = uuid.uuid4().hex
    csrf = uuid.uuid4().hex
    _SESSION_STORE[sid] = {
        "actor": username,
        "role": user.get("role", "viewer"),
        "ts": now,
        "csrf": csrf,
    }
    return True, sid


def auth_logout(session_id: str):
    _SESSION_STORE.pop(session_id, None)


def auth_session(session_id: str) -> dict | None:
    """Return session dict if valid, else None."""
    sess = _SESSION_STORE.get(session_id)
    if sess and time.time() - sess["ts"] < _SESSION_TTL:
        sess["ts"] = time.time()
        return sess
    _SESSION_STORE.pop(session_id, None)
    return None


def auth_csrf_ok(session_id: str, csrf_token: str) -> bool:
    sess = _SESSION_STORE.get(session_id)
    if not sess:
        return False
    return hmac.compare_digest(sess.get("csrf", ""), csrf_token)


def web_require_auth(handler_method):
    """Decorator for WebUIHandler methods: enforce session + CSRF for mutating routes."""
    @wraps(handler_method)
    def wrapper(self, *args, **kwargs):
        # Origin / Host check (CSRF / DNS-rebinding protection)
        origin = self.headers.get("Origin", "")
        host   = self.headers.get("Host", "")
        if not webserver._origin_allowed(origin, host):
            self.send_error(403, "Forbidden: cross-origin request")
            return None
        # Session check
        cookie = self.headers.get("Cookie", "")
        sid = ""
        for part in cookie.split(";"):
            part = part.strip()
            if part.startswith("zm_session="):
                sid = part[len("zm_session="):]
        sess = auth_session(sid)
        if not sess:
            self.send_error(401, "Unauthorised: login required")
            return None
        self.zm_session = sess
        return handler_method(self, *args, **kwargs)
    return wrapper


def web_require_csrf(handler_method):
    """Decorator: additionally enforce the X-ZM-CSRF header on POST routes."""
    @wraps(handler_method)
    def wrapper(self, *args, **kwargs):
        cookie = self.headers.get("Cookie", "")
        sid = ""
        for part in cookie.split(";"):
            part = part.strip()
            if part.startswith("zm_session="):
                sid = part[len("zm_session="):]
        csrf = self.headers.get("X-ZM-CSRF", "")
        if not auth_csrf_ok(sid, csrf):
            self.send_error(403, "Forbidden: invalid CSRF token")
            return None
        return handler_method(self, *args, **kwargs)
    return wrapper


def auth_is_configured() -> bool:
    cfg = _load_auth_config()
    return bool(cfg.get("admin", {}).get("hash"))


# Single-instance lock

_INSTANCE_LOCK_FD = None

def acquire_instance_lock() -> bool:
    """Try to acquire the instance-level flock. Returns False if another instance is running."""
    global _INSTANCE_LOCK_FD
    _ensure_zm_dirs()
    lock_path = f"{ZM_LOCK_DIR}/instance.lock"
    try:
        fd = open(lock_path, "w")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fd.write(str(os.getpid()))
        fd.flush()
        _INSTANCE_LOCK_FD = fd
        return True
    except OSError:
        return False


# Operation lock (one mutation at a time)

_OPERATION_LOCK   = threading.Lock()
_OPERATION_HOLDER = {"who": None, "what": None, "since": None}
_OP_LOCK_FD       = None


@contextlib.contextmanager
def operation_lock(actor: str = "cli", what: str = "operation"):
    """Context manager: hold the operation flock for the duration of a mutation.
    Raises RuntimeError(409) if another mutation is already running."""
    _ensure_zm_dirs()
    lock_path = f"{ZM_LOCK_DIR}/operation.lock"
    try:
        fd = open(lock_path, "w")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        holder = _OPERATION_HOLDER
        raise RuntimeError(
            f"409 Busy: another operation is running "
            f"(by {holder['who']} since {holder['since']}: {holder['what']})"
        )
    _OPERATION_HOLDER.update({"who": actor, "what": what,
                               "since": datetime.now().isoformat()})
    try:
        yield
    finally:
        _OPERATION_HOLDER.update({"who": None, "what": None, "since": None})
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
            fd.close()
        except Exception:
            pass


# Audit log

_SECRET_PATTERNS = [
    re.compile(r'(?i)(password|passwd|secret|token|key|pass)\s*[=:]\s*\S+'),
    re.compile(r'\$[A-Za-z_]+PWD\s*=\s*\S+'),
]


def _redact(text: str) -> str:
    for pat in _SECRET_PATTERNS:
        text = pat.sub(r'\1=***REDACTED***', text)
    return text


_AUDIT_LOCK = threading.Lock()

def audit(
    actor: str,
    action: str,
    resource: str = "",
    tier: int = 0,
    tx_id: str = "",
    snap_id: str = "",
    result: str = "ok",
    duration_ms: int = 0,
    validators: list | None = None,
    probes: list | None = None,
    src: str = "",
    extra: dict | None = None,
):
    """Append one JSON line to the audit log."""
    _ensure_zm_dirs()
    entry = {
        "ts": datetime.utcnow().isoformat() + "Z",
        "actor": actor,
        "src": src,
        "action": action,
        "tier": tier,
        "resource": _redact(resource),
        "tx": tx_id,
        "snapshot": snap_id,
        "result": result,
        "duration_ms": duration_ms,
        "validators": validators or [],
        "probes": probes or [],
    }
    if extra:
        entry.update(extra)
    line = json.dumps(entry) + "\n"
    with _AUDIT_LOCK:
        try:
            with open(ZM_AUDIT_LOG, "a") as f:
                f.write(line)
        except Exception:
            pass  # audit failure must never crash the app


# Protected resources

_PROTECTED_ACCOUNTS = {
    "root", "www-data", "postfix", "dovecot", "mysql",
    "bind", "nobody", "daemon", "sync", "games", "man",
    "lp", "news", "uucp", "proxy", "backup", "list",
    "irc", "gnats", "sshd", "systemd-network",
    "systemd-resolve", "messagebus", "avahi",
}

_PROTECTED_PORTS = {22, 8080, 8443}   # extended with WEB_UI_DEFAULT_PORT at startup

_PROTECTED_PATHS = {
    "/", "/etc", "/var", "/usr", "/bin", "/sbin", "/lib", "/boot",
    "/proc", "/sys", "/dev", "/home", "/root", "/run", "/tmp", "/srv",
    "/var/www", "/var/lib/zervermanager",
}

_PROTECTED_DATABASES = {
    "mysql", "information_schema", "performance_schema", "sys",
}


def _check_protected_account(username: str):
    """Raise ValueError if username is a protected system account."""
    try:
        import pwd
        uid = pwd.getpwnam(username).pw_uid
        if uid < 1000:
            raise ValueError(f"'{username}' is a protected system account (UID {uid}).")
    except KeyError:
        pass  # user doesn't exist yet — OK
    if username in _PROTECTED_ACCOUNTS:
        raise ValueError(f"'{username}' is a protected account.")


def _check_protected_path(path: str):
    real = os.path.realpath(path)
    if real in _PROTECTED_PATHS:
        raise ValueError(f"Path '{real}' is protected.")
    for p in _PROTECTED_PATHS:
        if real.startswith(p + "/") and p in ("/", "/etc", "/var/lib/zervermanager"):
            if p == "/var/lib/zervermanager":
                raise ValueError(f"Path '{real}' is inside the protected state directory.")


def _check_protected_port(port: int):
    if port in _PROTECTED_PORTS:
        raise ValueError(f"Port {port} is reserved and cannot be used.")


def _check_protected_database(name: str):
    if name.lower() in _PROTECTED_DATABASES:
        raise ValueError(f"Database '{name}' is protected.")


# Server-side confirmation tokens (plan/apply API)

_PLAN_STORE: dict = {}   # plan_id -> {"action": str, "data": dict, "tier": int, "ts": float, "used": bool}
_PLAN_TTL = 120          # seconds a plan_id is valid


def plan_create(action: str, data: dict, tier: int, impact: list) -> str:
    """Register a pending plan and return a one-time plan_id."""
    pid = uuid.uuid4().hex
    _PLAN_STORE[pid] = {
        "action": action,
        "data": data,
        "tier": tier,
        "impact": impact,
        "ts": time.time(),
        "used": False,
    }
    return pid


def plan_consume(plan_id: str) -> dict | None:
    """Mark a plan as used and return it, or None if invalid/expired/already used."""
    plan = _PLAN_STORE.get(plan_id)
    if not plan:
        return None
    if plan["used"]:
        return None
    if time.time() - plan["ts"] > _PLAN_TTL:
        del _PLAN_STORE[plan_id]
        return None
    plan["used"] = True
    return plan


# Input validation module

_DOMAIN_RE   = re.compile(r'^(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$')
_USERNAME_RE = re.compile(r'^[a-z_][a-z0-9_.\-]{0,30}[a-z0-9_]$')
_DBNAME_RE   = re.compile(r'^[A-Za-z0-9_]{1,64}$')


def validate_domain_input(domain: str) -> str:
    """Validate and normalise a domain name. Returns lowercased domain or raises ValueError."""
    d = domain.strip().lower()
    if not d:
        raise ValueError("Domain cannot be empty.")
    if len(d) > 253:
        raise ValueError("Domain too long (>253 chars).")
    if not _DOMAIN_RE.match(d):
        raise ValueError(f"Invalid domain name: '{d}'.")
    return d


def validate_username_input(username: str, protected_check: bool = True) -> str:
    u = username.strip().lower()
    if not u:
        raise ValueError("Username cannot be empty.")
    if not _USERNAME_RE.match(u):
        raise ValueError(
            f"Invalid username '{u}'. Use lowercase letters, digits, '.', '-', '_'; "
            "start with a letter or '_'; 3–32 chars."
        )
    if protected_check:
        _check_protected_account(u)
    return u


def validate_dbname_input(name: str, protected_check: bool = True) -> str:
    n = name.strip()
    if not n:
        raise ValueError("Database name cannot be empty.")
    if not _DBNAME_RE.match(n):
        raise ValueError(f"Invalid database name '{n}'. Use letters, digits, underscores (1–64 chars).")
    if protected_check:
        _check_protected_database(n)
    return n


def validate_ip_input(ip: str) -> str:
    try:
        addr = ipaddress.ip_address(ip.strip())
        if addr.is_unspecified or addr.is_multicast:
            raise ValueError(f"IP address '{ip}' is not valid for this use.")
        return str(addr)
    except ValueError as e:
        raise ValueError(f"Invalid IP address: {e}")


def validate_port_input(port: int | str) -> int:
    p = int(port)
    if not 1 <= p <= 65535:
        raise ValueError(f"Port {p} out of range (1–65535).")
    _check_protected_port(p)
    return p


def validate_path_input(path: str, must_exist: bool = False) -> str:
    if not path:
        raise ValueError("Path cannot be empty.")
    real = os.path.realpath(path)
    _check_protected_path(real)
    if must_exist and not os.path.exists(real):
        raise ValueError(f"Path does not exist: {real}")
    return real


def validate_email_input(email: str) -> str:
    e = email.strip().lower()
    if "@" not in e:
        raise ValueError(f"Invalid email address: '{e}'.")
    local, _, domain = e.partition("@")
    try:
        validate_domain_input(domain)
    except ValueError:
        raise ValueError(f"Invalid domain in email: '{email}'.")
    if not _USERNAME_RE.match(local.replace("+", "_").replace(".", "_")):
        raise ValueError(f"Invalid local part in email: '{local}'.")
    return e


# Validator registry

class ValidatorResult:
    __slots__ = ("ok", "msg")
    def __init__(self, ok: bool, msg: str = ""):
        self.ok  = ok
        self.msg = msg
    def __bool__(self): return self.ok


def _run_validator(cmd: list, label: str) -> ValidatorResult:
    """Run an external validator command; return ValidatorResult."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if r.returncode == 0:
            return ValidatorResult(True, f"{label}: ok")
        return ValidatorResult(False, f"{label}: {(r.stdout + r.stderr).strip()}")
    except FileNotFoundError:
        return ValidatorResult(False, f"{label}: binary not found ({cmd[0]})")
    except subprocess.TimeoutExpired:
        return ValidatorResult(False, f"{label}: timed out")


VALIDATOR_REGISTRY = {
    "nginx":    lambda: _run_validator(["/usr/sbin/nginx", "-t"], "nginx"),
    "apache2":  lambda: _run_validator(["/usr/sbin/apache2ctl", "configtest"], "apache2"),
    "named":    lambda: _run_validator(["named-checkconf"], "named"),
    "postfix":  lambda: _run_validator(["postfix", "check"], "postfix"),
    "dovecot":  lambda: _run_validator(["doveconf", "-n"], "dovecot"),
    "roundcube": lambda: _run_validator(
        ["php", "-l", "/etc/roundcube/config.inc.php"], "roundcube"
    ),
    "docker-compose": lambda compose_file="": _run_validator(
        ["docker", "compose", "-f", compose_file, "config"], "docker-compose"
    ),
}


def validate_subsystem(name: str, *args) -> ValidatorResult:
    fn = VALIDATOR_REGISTRY.get(name)
    if not fn:
        return ValidatorResult(False, f"No validator registered for '{name}'")
    return fn(*args) if args else fn()


# Preflight checks

def preflight_disk_free(path: str = "/var", mb: int = 200) -> ValidatorResult:
    try:
        st = os.statvfs(path)
        free_mb = (st.f_frsize * st.f_bavail) // (1024 * 1024)
        if free_mb < mb:
            return ValidatorResult(False, f"Disk too full on {path}: {free_mb} MB free, need {mb} MB.")
        return ValidatorResult(True, f"Disk free: {free_mb} MB on {path}")
    except Exception as e:
        return ValidatorResult(False, f"Cannot check disk space on {path}: {e}")


def preflight_port_free(port: int) -> ValidatorResult:
    try:
        out = subprocess.run(
            ["ss", "-H", "-ltnp", f"sport = :{port}"],
            capture_output=True, text=True, timeout=5
        ).stdout
        if out.strip():
            return ValidatorResult(False, f"Port {port} is already in use:\n{out.strip()}")
        return ValidatorResult(True, f"Port {port} is free")
    except Exception as e:
        return ValidatorResult(False, f"Cannot check port {port}: {e}")


def preflight_no_dpkg_lock() -> ValidatorResult:
    lock = "/var/lib/dpkg/lock-frontend"
    try:
        with open(lock, "w") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(f, fcntl.LOCK_UN)
        return ValidatorResult(True, "dpkg lock free")
    except OSError:
        return ValidatorResult(False, "dpkg/apt lock held — another package operation is running.")
    except FileNotFoundError:
        return ValidatorResult(True, "dpkg lock free")


def preflight_binary_exists(binary: str) -> ValidatorResult:
    import shutil as _shutil
    path = _shutil.which(binary)
    if path:
        return ValidatorResult(True, f"{binary} found at {path}")
    return ValidatorResult(False, f"Required binary not found: {binary}")


def preflight_running_as_root() -> ValidatorResult:
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return ValidatorResult(True, "running as root")
    return ValidatorResult(False, "Must run as root.")


def run_preflights(*checks: ValidatorResult) -> list[ValidatorResult]:
    """Run a list of preflight checks; return list of failures (empty = all good)."""
    failures = [c for c in checks if not c.ok]
    return failures


# Functional probes

def probe_http(url: str, host: str = "", expected_codes=(200, 301, 302)) -> ValidatorResult:
    import urllib.request
    try:
        req = urllib.request.Request(url)
        if host:
            req.add_header("Host", host)
        resp = urllib.request.urlopen(req, timeout=8)
        code = resp.getcode()
        if code in expected_codes:
            return ValidatorResult(True, f"HTTP probe {url} → {code}")
        return ValidatorResult(False, f"HTTP probe {url} → unexpected {code}")
    except Exception as e:
        return ValidatorResult(False, f"HTTP probe {url} failed: {e}")


def probe_smtp_rcpt(domain: str, rcpt: str = "") -> ValidatorResult:
    import smtplib
    rcpt = rcpt or f"postmaster@{domain}"
    try:
        with smtplib.SMTP("127.0.0.1", 25, timeout=8) as smtp:
            smtp.ehlo()
            smtp.mail(f"check@{domain}")
            code, _ = smtp.rcpt(rcpt)
            smtp.rset()
        if code in (250, 251):
            return ValidatorResult(True, f"SMTP RCPT {rcpt} → {code}")
        return ValidatorResult(False, f"SMTP RCPT {rcpt} → {code}")
    except Exception as e:
        return ValidatorResult(False, f"SMTP probe failed: {e}")


def probe_port_listening(port: int, host: str = "127.0.0.1") -> ValidatorResult:
    try:
        with socket.create_connection((host, port), timeout=4):
            return ValidatorResult(True, f"Port {port} listening on {host}")
    except Exception as e:
        return ValidatorResult(False, f"Port {port} not listening on {host}: {e}")


def probe_dns_record(domain: str, record_type: str = "A") -> ValidatorResult:
    try:
        out = subprocess.run(
            ["dig", "+short", record_type, domain, "@127.0.0.1"],
            capture_output=True, text=True, timeout=8
        )
        result = out.stdout.strip()
        if result:
            return ValidatorResult(True, f"DNS {record_type} {domain} → {result}")
        return ValidatorResult(False, f"DNS {record_type} {domain} → no answer from local BIND")
    except Exception as e:
        return ValidatorResult(False, f"DNS probe failed: {e}")


def probe_service_active(service: str) -> ValidatorResult:
    try:
        r = subprocess.run(["systemctl", "is-active", service],
                           capture_output=True, text=True, timeout=5)
        if r.stdout.strip() == "active":
            return ValidatorResult(True, f"{service} is active")
        return ValidatorResult(False, f"{service} is {r.stdout.strip()}")
    except Exception as e:
        return ValidatorResult(False, f"Cannot check {service}: {e}")
