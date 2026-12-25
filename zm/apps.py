"""One-click apps, run as Docker Compose projects under STACK_DIR."""
from __future__ import annotations

import os
import re
import secrets
import shutil
from datetime import datetime

from . import certs
from . import core
from . import docker
from . import mail
from . import nginx as nginx_mod
from .constants import C

STACK_DIR = "/opt/zervermanager/stacks"

# name: (description, local web port or None, compose file). ${SECRET} comes from .env.
APPS = {
    "uptime-kuma": ("Uptime monitoring", 3001, """services:
  app:
    image: louislam/uptime-kuma:2
    restart: unless-stopped
    ports: ["127.0.0.1:3001:3001"]
    volumes: ["data:/app/data"]
volumes: {data: {}}
"""),
    "gitea": ("Git hosting", 3000, """services:
  app:
    image: gitea/gitea:1
    restart: unless-stopped
    ports: ["127.0.0.1:3000:3000"]
    volumes: ["data:/data"]
volumes: {data: {}}
"""),
    "vaultwarden": ("Password manager (needs HTTPS)", 8222, """services:
  app:
    image: vaultwarden/server:latest
    restart: unless-stopped
    ports: ["127.0.0.1:8222:80"]
    volumes: ["data:/data"]
volumes: {data: {}}
"""),
    "nextcloud": ("Files, calendar and contacts", 8081, """services:
  app:
    image: nextcloud:apache
    restart: unless-stopped
    ports: ["127.0.0.1:8081:80"]
    volumes: ["data:/var/www/html"]
    environment:
      MYSQL_HOST: db
      MYSQL_DATABASE: nextcloud
      MYSQL_USER: nextcloud
      MYSQL_PASSWORD: ${SECRET}
    depends_on: [db]
  db:
    image: mariadb:11.4
    restart: unless-stopped
    volumes: ["db:/var/lib/mysql"]
    environment:
      MARIADB_DATABASE: nextcloud
      MARIADB_USER: nextcloud
      MARIADB_PASSWORD: ${SECRET}
      MARIADB_RANDOM_ROOT_PASSWORD: "1"
volumes: {data: {}, db: {}}
"""),
    "jellyfin": ("Media server", 8096, """services:
  app:
    image: jellyfin/jellyfin:latest
    restart: unless-stopped
    ports: ["127.0.0.1:8096:8096"]
    volumes: ["config:/config", "/srv/media:/media:ro"]
volumes: {config: {}}
"""),
    "postgres": ("PostgreSQL database on 127.0.0.1:5432", None, """services:
  app:
    image: postgres:17-alpine
    restart: unless-stopped
    ports: ["127.0.0.1:5432:5432"]
    environment:
      POSTGRES_PASSWORD: ${SECRET}
    volumes: ["data:/var/lib/postgresql/data"]
volumes: {data: {}}
"""),
}


def installed_apps() -> list:
    if not os.path.isdir(STACK_DIR):
        return []
    return sorted(n for n in os.listdir(STACK_DIR)
                  if os.path.isfile(os.path.join(STACK_DIR, n, "compose.yaml")))


def _compose(name: str, *args: str):
    return core.run_live(["docker", "compose", "--project-directory", os.path.join(STACK_DIR, name),
                          "-p", f"zm-{name}", *args])


def _known(name: str) -> bool:
    if name in installed_apps():
        return True
    core.err(f"{name} is not installed.")
    return False


def install_app(name: str) -> bool:
    if name not in APPS:
        core.err(f"Unknown app. Choose from: {', '.join(APPS)}")
        return False
    if not core.DRY_RUN and not docker.is_docker_installed():
        core.err("Install Docker first (Docker menu, option 1).")
        return False
    folder = os.path.join(STACK_DIR, name)
    if not core.DRY_RUN:
        os.makedirs(folder, mode=0o700, exist_ok=True)
    env = os.path.join(folder, ".env")
    if not os.path.exists(env):      # keep the password so existing data still opens
        core.write_file(env, f"SECRET={secrets.token_urlsafe(24)}\n")
        if not core.DRY_RUN:
            os.chmod(env, 0o600)
    core.write_file(os.path.join(folder, "compose.yaml"), APPS[name][2])
    code, error = _compose(name, "up", "-d")
    if code != 0:
        core.err(f"Could not start {name}:\n{error}")
        return False
    port = APPS[name][1]
    core.ok(f"{name} is running." + (f" Local address: http://127.0.0.1:{port}" if port else ""))
    if "${SECRET}" in APPS[name][2]:
        core.info(f"Its password is in {env}")
    return True


def show_logs(name: str) -> bool:
    # core.run, not run_live: run_live hides everything but install progress.
    if not _known(name):
        return False
    result = core.run(["docker", "compose", "--project-directory", os.path.join(STACK_DIR, name),
                       "-p", f"zm-{name}", "logs", "--tail", "100"])
    print(result.stdout or result.stderr)
    return result.returncode == 0


def update_app(name: str) -> bool:
    return _known(name) and _compose(name, "pull")[0] == 0 and _compose(name, "up", "-d")[0] == 0


def remove_app(name: str, delete_data: bool = False) -> bool:
    if not _known(name):
        return False
    if _compose(name, "down", *(["--volumes"] if delete_data else []))[0] != 0:
        core.err("Could not stop it, so nothing was deleted.")
        return False
    if delete_data and not core.DRY_RUN:
        shutil.rmtree(os.path.join(STACK_DIR, name))
    elif not delete_data and not core.DRY_RUN:
        os.remove(os.path.join(STACK_DIR, name, "compose.yaml"))
    core.ok(f"Removed {name}." + ("" if delete_data else " Its data was kept."))
    return True


def backup_app(name: str) -> bool:
    """Stop the app, archive its volumes, start it again."""
    if not _known(name):
        return False
    listed = core.run(["docker", "volume", "ls", "-q", "--filter",
                       f"label=com.docker.compose.project=zm-{name}"])
    volumes = listed.stdout.split()
    if not volumes:
        core.err("No data volumes found.")
        return False
    target = f"/var/backups/zervermanager/apps/{name}-{datetime.now():%Y%m%d-%H%M%S}"
    if not core.DRY_RUN:
        os.makedirs(target, mode=0o700)
    _compose(name, "stop")
    try:
        failed = [v for v in volumes if core.run(
            ["docker", "run", "--rm", "-v", f"{v}:/data:ro", "-v", f"{target}:/out",
             "alpine", "tar", "-czf", f"/out/{v}.tar.gz", "-C", "/data", "."]).returncode != 0]
    finally:
        _compose(name, "start")
    if failed:
        core.err(f"Backup failed for: {', '.join(failed)}")
        return False
    core.ok(f"Saved to {target}")
    return True


def publish_app(name: str, domain: str, email: str = "") -> bool:
    """Serve an installed app on a domain through nginx, with HTTPS if an email is given."""
    if not _known(name) or not APPS.get(name, (None, None))[1]:
        core.err("That app has no web page to publish.")
        return False
    if not re.fullmatch(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9-]+)+", domain):
        core.err("Invalid domain name.")
        return False
    path = os.path.join(core.NGINX_SITES_AVAILABLE, f"{domain}.conf")
    if os.path.exists(path):
        core.err(f"A site for {domain} already exists.")
        return False
    if not nginx_mod.ensure_nginx():
        return False
    # WebSocket headers are required by Uptime Kuma, Jellyfin and others.
    vhost = mail.nginx_front_door_vhost(domain).replace(
        "proxy_pass http://127.0.0.1:8080;",
        f"proxy_pass http://127.0.0.1:{APPS[name][1]};\n        proxy_http_version 1.1;\n"
        "        proxy_set_header Upgrade $http_upgrade;\n"
        '        proxy_set_header Connection "upgrade";')
    nginx_mod.write_nginx_vhost(domain, vhost)
    nginx_mod.nginx_enable_site(domain)
    valid, message = nginx_mod.validate_nginx()
    if not valid:
        nginx_mod.nginx_disable_site(domain)
        core.err(message)
        return False
    nginx_mod.reload_nginx()
    core.apply_reloads()
    if email:
        return certs.issue_certificate(domain, email, "nginx")
    core.ok(f"Published at http://{domain}")
    return True


def apps_menu():
    names = list(APPS)
    while True:
        have = installed_apps()
        core.menu_header("App Store")
        for i, name in enumerate(names, 1):
            mark = f"{C.GREEN}installed{C.RESET}" if name in have else ""
            print(f"{i}. {name:12} {APPS[name][0]} {mark}")
        print("0. Back")
        pick = input("  \nApp: ").strip()
        if pick == "0":
            return
        if not pick.isdigit() or not 1 <= int(pick) <= len(names):
            core.warn("Invalid choice.")
            continue
        name = names[int(pick) - 1]
        if name not in have:
            if core.prompt_confirm(f"Install {name}?"):
                install_app(name)
            continue
        print("1. Update  2. Logs  3. Publish on a domain  4. Back up data  5. Remove  0. Back")
        action = input("  Choice: ").strip()
        if action == "1":
            update_app(name)
        elif action == "2":
            show_logs(name)
        elif action == "3":
            domain = input("  Domain: ").strip().lower()
            publish_app(name, domain, input("  Email for HTTPS (blank for HTTP only): ").strip())
        elif action == "4":
            backup_app(name)
        elif action == "5" and core.prompt_confirm(f"Remove {name}?", default="no"):
            remove_app(name, core.prompt_confirm("Also DELETE its data?", default="no"))
