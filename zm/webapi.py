from __future__ import annotations

from . import constants


import json
import os
import re

from . import auth
from . import safety


#  Web-API helpers (new endpoints from §7)

def _web_json(handler, obj: dict | list, code: int = 200):
    body = json.dumps(obj).encode("utf-8")
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _web_read_json(handler) -> dict:
    length = int(handler.headers.get("Content-Length", 0))
    if length == 0:
        return {}
    return json.loads(handler.rfile.read(length).decode("utf-8"))


def web_handle_auth(handler, path: str) -> bool:
    """Legacy auth endpoints. Login is disabled: every request is a guest admin."""
    if path == "/api/login":
        _web_read_json(handler)          # drain the body
        _web_json(handler, {"ok": True, "actor": "web", "role": "admin", "csrf": ""})
        return True

    if path == "/api/logout":
        _web_json(handler, {"ok": True})
        return True

    if path == "/api/session":
        _web_json(handler, {"ok": True, "actor": "web", "role": "admin", "csrf": ""})
        return True

    return False


def web_handle_new_api(handler, path: str) -> bool:
    """Handle new Phase 2–6 API endpoints. Returns True if handled."""

    # Health summary
    if path == "/api/health":
        open_incidents = safety.incidents_list("open")
        high_count = sum(1 for i in open_incidents if i["severity"] in ("high", "critical"))
        _web_json(handler, {
            "ok": len(open_incidents) == 0,
            "open_incidents": len(open_incidents),
            "high_severity": high_count,
            "safe_mode": safety.is_safe_mode(),
            "api_version": safety.API_VERSION,
            "backend_version": constants.SCRIPT_VERSION,
        })
        return True

    # Incidents
    if path == "/api/incidents":
        _web_json(handler, safety.incidents_list())
        return True

    if path.startswith("/api/incidents/") and (path.endswith(("/ack", "/snooze"))):
        iid = path.split("/")[3]
        safety.incident_ack(iid)
        _web_json(handler, {"ok": True})
        return True

    # Snapshots
    if path == "/api/snapshots" and handler.command == "GET":
        _web_json(handler, safety.snapshot_list())
        return True

    if path == "/api/snapshots" and handler.command == "POST":
        data = _web_read_json(handler)
        sid = safety._snapshot_create(label=data.get("label", ""), trigger="manual")
        _web_json(handler, {"id": sid})
        return True

    if re.match(r"^/api/snapshots/[^/]+/diff$", path):
        snap_id = path.split("/")[3]
        _web_json(handler, {"diff": safety.snapshot_diff(snap_id)})
        return True

    if re.match(r"^/api/snapshots/[^/]+/restore$", path):
        snap_id = path.split("/")[3]
        data = _web_read_json(handler)
        dry  = data.get("dry_run", False)
        only = data.get("only")
        ok_flag = safety.snapshot_restore(snap_id, only=only, dry_run=dry)
        _web_json(handler, {"ok": ok_flag})
        return True

    # Jobs
    if re.match(r"^/api/jobs/[^/]+$", path):
        job_id = path.split("/")[3]
        st = safety.job_status(job_id)
        if st:
            _web_json(handler, st)
        else:
            _web_json(handler, {"error": "not found"}, 404)
        return True

    if re.match(r"^/api/jobs/[^/]+/log$", path):
        import urllib.parse as _up
        job_id = path.split("/")[3]
        parsed = _up.urlparse(handler.path)
        qs = _up.parse_qs(parsed.query)
        offset = int(qs.get("from", ["0"])[0])
        text, new_offset = safety.job_log_tail(job_id, offset)
        _web_json(handler, {"text": text, "offset": new_offset})
        return True

    # Trash
    if path == "/api/trash" and handler.command == "GET":
        _web_json(handler, safety.trash_list())
        return True

    if re.match(r"^/api/trash/[^/]+/restore$", path):
        tid = path.split("/")[3]
        ok_flag = safety.trash_restore(tid)
        _web_json(handler, {"ok": ok_flag})
        return True

    # Dead-man's confirmation
    if re.match(r"^/api/confirm/[^/]+$", path):
        tx_id = path.split("/")[3]
        confirmed = safety.deadman_confirm(tx_id)
        _web_json(handler, {"confirmed": confirmed})
        return True

    # Plan/Apply
    if path == "/api/plan":
        data = _web_read_json(handler)
        pid = auth.plan_create(
            action=data.get("action", ""),
            data=data,
            tier=data.get("tier", 1),
            impact=data.get("impact", []),
        )
        _web_json(handler, {"plan_id": pid, "ttl": auth._PLAN_TTL})
        return True

    if path == "/api/apply":
        data = _web_read_json(handler)
        plan = auth.plan_consume(data.get("plan_id", ""))
        if not plan:
            _web_json(handler, {"error": "invalid, expired, or already-used plan_id"}, 400)
            return True
        # Execute the stored plan — for now return the plan data; actual execution
        # is done by the existing handlers after confirming via plan_id.
        _web_json(handler, {"ok": True, "plan": plan})
        return True

    # Doctor
    if re.match(r"^/api/doctor/[^/]+/(check|repair)$", path):
        parts = path.strip("/").split("/")
        subsystem = parts[2]
        action    = parts[3]
        if action == "check":
            result = auth.validate_subsystem(subsystem)
            _web_json(handler, {"ok": result.ok, "msg": result.msg})
        else:
            result = auth.validate_subsystem(subsystem)
            _web_json(handler, {"ok": result.ok, "msg": result.msg})
        return True

    # Changes / undo
    if path == "/api/changes":
        # List recent transactions from journal
        txs = []
        if os.path.isdir(auth.ZM_JOURNAL_DIR):
            for entry in sorted(os.scandir(auth.ZM_JOURNAL_DIR),
                                key=lambda e: e.name, reverse=True)[:20]:
                mf = os.path.join(entry.path, "manifest.json")
                try:
                    with open(mf) as f:
                        txs.append(json.load(f))
                except Exception:
                    pass
        _web_json(handler, txs)
        return True

    # Auth management
    if path == "/api/auth/reset":
        data = _web_read_json(handler)
        new_pw = data.get("password", "")
        if len(new_pw) < 8:
            _web_json(handler, {"error": "Password must be at least 8 characters."}, 400)
            return True
        auth.auth_reset(new_pw)
        _web_json(handler, {"ok": True})
        return True

    return False
