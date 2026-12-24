from __future__ import annotations

import json
import os
from datetime import datetime

from . import core
from .constants import C


#  Site metadata (type tracking)

def save_site_meta(domain, site_type, docroot, db_name=None, db_user=None, web_server="apache", dns=False, container_name=None, host_port=None):
    os.makedirs(core.META_DIR, exist_ok=True)

    meta = {
        "type":       site_type,
        "domain":     domain,
        "docroot":    docroot,
        "web_server": web_server,
        "created":    datetime.now().strftime("%Y-%m-%d %H:%M"),
        "dns":        dns,                     # MODIFICATION
    }

    if db_name:
        meta["db_name"] = db_name
    if db_user:
        meta["db_user"] = db_user
    if container_name:
        meta["container_name"] = container_name
    if host_port:
        meta["host_port"] = host_port

    core.safe_write(f"{core.META_DIR}/{domain}.json", json.dumps(meta, indent=2))


def get_site_meta(domain):
    path = f"{core.META_DIR}/{domain}.json"

    if not os.path.isfile(path):
        return None

    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return None


def delete_site_meta(domain):
    path = f"{core.META_DIR}/{domain}.json"

    if os.path.isfile(path):
        os.remove(path)


def site_type_label(domain):
    meta = get_site_meta(domain)

    if not meta:
        return f"{C.DIM}[unknown]{C.RESET}"

    t = meta.get("type", "unknown")

    if t == "lamp":
        return f"{C.BLUE}[LAMP]{C.RESET}"
    if t == "static":
        return f"{C.DIM}[static]{C.RESET}"
    if t == "docker":
        return f"{C.BLUE}[docker]{C.RESET}"

    return f"{C.DIM}[{t}]{C.RESET}"
