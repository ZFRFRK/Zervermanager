"""Minecraft Java servers, run with the itzg/minecraft-server image."""
from __future__ import annotations

import os
import re

from . import apps
from . import core
from . import docker

TYPES = ("PAPER", "VANILLA", "FABRIC", "FORGE", "PURPUR")


def _folder(name: str) -> str:
    return os.path.join(apps.STACK_DIR, f"mc-{name}")


def servers() -> list:
    return [n[3:] for n in apps.installed_apps() if n.startswith("mc-")]


def status() -> list:
    """Name, port and running state of each server."""
    found = []
    for name in servers():
        try:
            with open(os.path.join(_folder(name), "compose.yaml")) as f:
                port = re.search(r'"(\d+):25565"', f.read())
        except OSError:
            port = None
        running = core.run(["docker", "ps", "-q", "--filter",
                            f"label=com.docker.compose.project=zm-mc-{name}"]).stdout.strip()
        found.append({"name": name, "port": port[1] if port else "?", "running": bool(running)})
    return found


def compose_text(port: int, memory: int, kind: str, version: str) -> str:
    return f"""services:
  app:
    image: itzg/minecraft-server
    restart: unless-stopped
    stdin_open: true
    tty: true
    ports: ["{port}:25565"]
    environment:
      EULA: "TRUE"
      TYPE: "{kind}"
      VERSION: "{version}"
      MEMORY: "{memory}G"
    volumes: ["data:/data"]
volumes: {{data: {{}}}}
"""


def create(name: str, accept_eula: bool, port: int = 25565, memory: int = 2,
           kind: str = "PAPER", version: str = "LATEST") -> bool:
    kind = kind.upper()
    problem = None
    if not accept_eula:
        problem = "You must accept the Minecraft EULA: https://aka.ms/MinecraftEULA"
    elif not re.fullmatch(r"[a-z0-9-]{1,30}", name):
        problem = "Use lowercase letters, numbers and dashes in the name."
    elif name in servers():
        problem = f"A server called {name} already exists."
    elif not 1024 <= port <= 65535 or not 1 <= memory <= 64:
        problem = "Port must be 1024-65535 and memory 1-64 GB."
    elif kind not in TYPES or not re.fullmatch(r"LATEST|\d+\.\d+(\.\d+)?", version):
        problem = f"Type must be one of {', '.join(TYPES)}; version like 1.21.1 or LATEST."
    elif not core.DRY_RUN and not docker.is_docker_installed():
        problem = "Install Docker first (Docker menu, option 1)."
    if problem:
        core.err(problem)
        return False
    if not core.DRY_RUN:
        os.makedirs(_folder(name), mode=0o700, exist_ok=True)
    core.write_file(os.path.join(_folder(name), "compose.yaml"),
                    compose_text(port, memory, kind, version))
    code, error = apps._compose(f"mc-{name}", "up", "-d")
    if code != 0:
        core.err(f"Could not start it:\n{error}")
        return False
    core.ok(f"{name} is starting on port {port}. The first start takes a few minutes.")
    return True


def _known(name: str) -> bool:
    if name in servers():
        return True
    core.err(f"No Minecraft server called {name}.")
    return False


def power(name: str, action: str) -> bool:
    """action is "start", "stop" or "restart"."""
    return action in ("start", "stop", "restart") and _known(name) \
        and apps._compose(f"mc-{name}", action)[0] == 0


def command(name: str, text: str) -> bool:
    """Send a console command such as `op Steve` or `whitelist add Alex`."""
    text = text.strip().lstrip("/")
    if not text or text.startswith("-") or not _known(name):
        return False
    result = core.run(["docker", "compose", "--project-directory", _folder(name), "-p",
                       f"zm-mc-{name}", "exec", "-T", "app", "rcon-cli", *text.split()])
    print(result.stdout or result.stderr)
    return result.returncode == 0


def minecraft_menu():
    while True:
        core.menu_header("Minecraft")
        print(f"Servers: {', '.join(servers()) or 'none yet'}\n")
        print("1. Create server\n2. Start\n3. Stop\n4. Console command\n5. Logs\n"
              "6. Back up world\n7. Remove\n0. Back")
        choice = input("  \nChoice: ").strip()
        if choice == "0":
            return
        if choice == "1":
            name = input("  Name: ").strip().lower()
            port = input("  Port [25565]: ").strip() or "25565"
            memory = input("  Memory in GB [2]: ").strip() or "2"
            kind = input("  Type [PAPER]: ").strip() or "PAPER"
            version = input("  Version [LATEST]: ").strip().upper() or "LATEST"
            if not (port.isdigit() and memory.isdigit()):
                core.warn("Port and memory must be numbers.")
                continue
            agreed = core.prompt_confirm(
                "Do you accept the Minecraft EULA (https://aka.ms/MinecraftEULA)?", default="no")
            create(name, agreed, int(port), int(memory), kind, version)
        elif choice in ("2", "3", "4", "5", "6", "7"):
            name = input("  Server name: ").strip().lower()
            if choice == "2":
                power(name, "start")
            elif choice == "3":
                power(name, "stop")
            elif choice == "4":
                command(name, input("  Command: "))
            elif _known(name):
                if choice == "5":
                    apps.show_logs(f"mc-{name}")
                elif choice == "6":
                    apps.backup_app(f"mc-{name}")
                elif core.prompt_confirm(f"Remove {name}?", default="no"):
                    apps.remove_app(f"mc-{name}",
                                    core.prompt_confirm("Also DELETE the world?", default="no"))
        else:
            core.warn("Choose 0-7.")
