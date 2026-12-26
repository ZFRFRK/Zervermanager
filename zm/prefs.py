"""Terminal preferences and menu search."""
from __future__ import annotations

from . import storage

from . import localssl

from . import minecraft

from . import dkim

import json
import os

from . import apps
from . import backups
from . import care
from . import core
from . import docker
from . import mariadb
from . import menus
from . import network
from . import services
from . import system
from . import wordpress
from .constants import C

SETTINGS_FILE = "/etc/zervermanager/settings.json"
DEFAULTS = {"color": True, "splash": True, "clear": False, "start": "ask"}
_COLORS = {k: v for k, v in vars(C).items() if not k.startswith("_")}
current = dict(DEFAULTS)


def load() -> dict:
    current.clear()
    current.update(DEFAULTS)
    try:
        with open(SETTINGS_FILE) as f:
            saved = json.load(f)
        current.update({k: v for k, v in saved.items()
                        if k in DEFAULTS and type(v) is type(DEFAULTS[k])})
    except (OSError, ValueError, AttributeError):
        pass
    apply()
    return current


def apply():
    color = current["color"] and "NO_COLOR" not in os.environ
    for name, value in _COLORS.items():
        setattr(C, name, value if color else "")
    core.SHOW_SPLASH = current["splash"]


def save():
    apply()
    if not core.DRY_RUN:
        os.makedirs(os.path.dirname(SETTINGS_FILE), mode=0o700, exist_ok=True)
    core.write_json(SETTINGS_FILE, current)


def settings_menu():
    while True:
        core.menu_header("Settings")
        print(f"1. Colors: {'on' if current['color'] else 'off'}")
        print(f"2. Startup banner: {'on' if current['splash'] else 'off'}")
        print(f"3. Clear screen before the main menu: {'on' if current['clear'] else 'off'}")
        print(f"4. Start in: {current['start']}")
        print("0. Back")
        choice = input("  \nChoice: ").strip()
        if choice == "0":
            return
        if choice in ("1", "2", "3"):
            key = ("color", "splash", "clear")[int(choice) - 1]
            current[key] = not current[key]
        elif choice == "4":
            order = ["ask", "cli", "web"]
            start = current["start"]
            current["start"] = order[(order.index(start) + 1) % 3] if start in order else "ask"
        else:
            core.warn("Choose 0-4.")
            continue
        save()


# (title, extra search words, what to run)
def _actions() -> list:
    return [
        ("Make a site", "website apache nginx lamp lemp wordpress", wordpress.make_site_menu),
        ("SSL certificate (Apache)", "https letsencrypt tls", wordpress.letsencrypt_apache_menu),
        ("Databases", "mariadb mysql user sql", mariadb.mariadb_menu),
        ("Mail, FTP, phpMyAdmin, Samba", "email postfix dovecot share services", services.make_services_menu),
        ("IP address", "network netplan static dhcp", network.manage_server_ip),
        ("Start or stop services", "restart systemctl", system.service_control_menu),
        ("Firewall", "ufw port", menus.manage_firewall_menu),
        ("Docker containers", "compose image", docker.docker_menu),
        ("App Store", "nextcloud gitea jellyfin vaultwarden postgres uptime", apps.apps_menu),
        ("Backups", "restore schedule", backups.backup_menu),
        ("Server care", "security health alert swap fail2ban update", care.care_menu),
        ("Minecraft server", "game paper java", minecraft.minecraft_menu),
        ("DKIM mail signing", "opendkim email dns", lambda: dkim.setup_dkim(input("  Mail domain: ").strip())),
        ("Local HTTPS", "ssl local ip testing certificate", lambda: localssl.issue(input("  Domain or IP: "))),
        ("Storage and NAS", "disk share samba nfs smart files recycle", storage.storage_menu),
        ("Settings", "color banner preferences", settings_menu),
        ("Help", "keys", menus.show_help),
    ]


def search(query: str) -> list:
    """Actions whose title or keywords contain every word of `query`."""
    words = query.lower().lstrip("/").split()
    if not words:
        return _actions()
    return [a for a in _actions() if all(w in f"{a[0]} {a[1]}".lower() for w in words)]


def run_search(query: str):
    found = search(query)
    if not found:
        core.warn(f"Nothing matches '{query.lstrip('/')}'. Type / to list everything.")
        return
    if len(found) > 1:
        print()
        for number, (title, _, _) in enumerate(found, 1):
            print(f"  {number}. {title}")
        pick = input("  Open which (Enter to cancel): ").strip()
        if not pick.isdigit() or not 1 <= int(pick) <= len(found):
            return
        found = [found[int(pick) - 1]]
    found[0][2]()
