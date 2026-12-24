"""Optional password for the web UI (HTTP Basic, user "admin")."""
from __future__ import annotations

import base64
import hashlib
import time

from . import auth

_VERIFIED: set = set()      # avoids running scrypt on every poll
_FAILURES: dict = {}        # client ip -> times of recent wrong passwords
MAX_FAILURES = 10
WINDOW = 300


def stored_hash() -> str:
    return auth._load_auth_config().get("admin", {}).get("hash", "")


def check(header: str, client_ip: str) -> int:
    """Return 200 (allowed), 401 (ask for password) or 429 (too many attempts)."""
    stored = stored_hash()
    if not stored:
        return 200
    key = hashlib.sha256(f"{header}\0{stored}".encode()).hexdigest()
    if key in _VERIFIED:
        return 200
    now = time.time()
    recent = [t for t in _FAILURES.get(client_ip, []) if now - t < WINDOW]
    _FAILURES[client_ip] = recent
    if len(recent) >= MAX_FAILURES:
        return 429
    if not header.startswith("Basic "):
        return 401
    try:
        user, _, password = base64.b64decode(header[6:]).decode().partition(":")
    except ValueError:
        return 401
    if user == "admin" and auth._verify_password(password, stored):
        _VERIFIED.add(key)
        return 200
    recent.append(now)
    return 401
