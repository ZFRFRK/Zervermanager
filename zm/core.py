from __future__ import annotations

from . import nginx

import json

import os
import re
import shutil
import socket
import subprocess
from datetime import datetime

from . import network
from . import ui
from .constants import C


def detect_server_ip():
    """Return the primary non‑loopback IPv4 address of the server, or None.
    Uses a UDP socket to an external address to discover the outbound interface.
    """
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(2)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return None

def prompt_for_ip(msg="Server IP"):
    auto_ip = detect_server_ip()
    prompt_str = f"{msg} [{auto_ip}]: " if auto_ip else f"{msg}: "
    val = input(prompt_str).strip()
    return val if val else auto_ip


def ask_domain(prompt="  Domain: "):
    while True:
        val = input(prompt).strip()
        if not val:
            return ""
        if re.match(r"^[a-zA-Z0-9.-]+$", val):
            return val
        err("Invalid domain. Only letters, numbers, dots, and hyphens are allowed.")

def ask_db_name(prompt="Database name", default=""):
    prompt_str = f"  {prompt} [{default}]: " if default else f"  {prompt}: "
    while True:
        val = input(prompt_str).strip()
        val = val or default
        if not val:
            return ""
        if re.match(r"^[a-zA-Z0-9_]+$", val):
            return val
        err("Invalid database name. Only letters, numbers, and underscores are allowed.")

def ask_db_user(prompt="Database user", default=""):
    prompt_str = f"  {prompt} [{default}]: " if default else f"  {prompt}: "
    while True:
        val = input(prompt_str).strip()
        val = val or default
        if not val:
            return ""
        if re.match(r"^[a-zA-Z0-9_]+$", val):
            return val
        err("Invalid database user. Only letters, numbers, and underscores are allowed.")


def validate_docroot(path):
    if not path:
        return False, "Document root cannot be empty."
    p = os.path.abspath(path)
    protected = {
        "/", "/etc", "/var", "/usr", "/bin", "/sbin", "/lib", "/boot", 
        "/proc", "/sys", "/dev", "/home", "/root", "/run", "/tmp", "/srv",
        "/var/www"
    }
    if p in protected:
        return False, f"Cannot use protected system directory: {p}"
    parts = [part for part in p.split("/") if part]
    if len(parts) < 2:
        return False, f"Path too shallow: {p}"
    return True, ""

def ask_docroot(prompt, default=""):
    # Ensure no leading/trailing spaces in the prefix, we format it consistently
    clean_prompt = prompt.strip()
    prompt_str = f"  {clean_prompt} [{default}]: " if default else f"  {clean_prompt}: "
    while True:
        val = input(prompt_str).strip()
        val = val or default
        valid, msg = validate_docroot(val)
        if valid:
            return val
        print(f"  \033[91m✗ {msg}\033[0m")

def safe_write(filepath, content):
    try:
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        if not str(filepath).endswith('.json'):
            backup_config(filepath)
        if DRY_RUN:
            step(f"[dry-run] Would write to { filepath }")
        else:
            with open(filepath, "w") as f:
                f.write(content)
        return True
    except Exception as e:
        err(f"Error writing to {filepath}: {e}")
        return False

#  Config

APACHE_SITES_AVAILABLE = "/etc/apache2/sites-available"
APACHE_SITES_ENABLED   = "/etc/apache2/sites-enabled"
NAMED_CONF_LOCAL = "/etc/bind/named.conf.local"
BIND_DIR         = "/etc/bind"
META_DIR         = "/etc/servermanager/sites"
NGINX_SITES_AVAILABLE = "/etc/nginx/sites-available"
NGINX_SITES_ENABLED   = "/etc/nginx/sites-enabled"

# Set to True via --dry-run CLI flag; makes run()/run_live() print-and-no-op.
DRY_RUN = False

# configure_apache_ports() moves Apache to 8080 (HTTP) / 8443 (HTTPS) and puts nginx
# in front of it, and every nginx proxy template points at 127.0.0.1:8080.
# Nothing else may ever claim these ports: not this web UI, not Docker sites.
APACHE_BACKEND_PORTS = (8080, 8443)
SHOW_SPLASH = True        # set to False to disable the splash screen
EASTER_EGG_ENABLED = True # set to False to disable the easter egg entirely
MAI_PERSONAL_MESSAGE = "[ I love you, Mai ]"   # ← replace this with your own words
current_menu_width = 45

def ok(msg):   print(f"{C.GREEN}  ✓ {msg}{C.RESET}")
def err(msg):  print(f"{C.RED}  ✗ {msg}{C.RESET}")
def warn(msg): print(f"{C.YELLOW}  ! {msg}{C.RESET}")
def info(msg): print(f"{C.BLUE}  → {msg}{C.RESET}")
def step(msg): print(f"{C.CYAN}  • {msg}{C.RESET}")
def backup_config(path):
    """
    Creates a timestamped .bak copy of a config file before it is overwritten.
    Does nothing if the file does not exist yet (new file creation).
    Respects DRY_RUN mode.
    """
    if not os.path.isfile(path):
        return  # file doesn't exist yet, nothing to back up
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = f"{path}.{timestamp}.bak"
    if DRY_RUN:
        step(f"[DRY RUN] Would backup: {path} → {backup_path}")
        return
    shutil.copy2(path, backup_path)
    step(f"Backed up: {backup_path}")


#  Splash screen

HEART = "♥"

def prompt_confirm(msg, default="no"):
    """Ask a yes/no question via input() and return True/False."""
    prompt = f"  {msg} (Y/n): " if default == "yes" else f"  {msg} (y/N): "
    val = input(prompt).strip().lower()
    if not val:
        return default == "yes"
    return val in ("y", "yes")

def menu_header(title):
    """Print a standardized bold menu header with a separator."""
    global current_menu_width
    # Strip any ANSI escape sequences from the title
    clean_title = re.sub(r"\x1b\[[0-9;]*m", "", title)
    clean_title = re.sub(r"\033\[[0-9;]*m", "", clean_title)

    # Check if "Made by ZFRFRK" is already in the title to avoid doubling it up
    if "Made by ZFRFRK" in clean_title:
        title = re.split(r"Made by ZFRFRK", title)[0].strip()
        clean_title = re.split(r"Made by ZFRFRK", clean_title)[0].strip()
        title = re.sub(r"\s+$", "", title)
        clean_title = re.sub(r"\s+$", "", clean_title)

    # Dynamic layout: fit title on left, "Made by ZFRFRK" on right
    # minimum width of 45 characters. Title and credit must have at least 2 spaces between them.
    credit_len = 14  # len("Made by ZFRFRK")
    current_menu_width = max(45, len(clean_title) + credit_len + 2)
    spacing = current_menu_width - len(clean_title) - credit_len

    print(f"\n{C.BOLD}{title}{' ' * spacing}{C.BLUE}Made by ZFRFRK{C.RESET}")
    print("━" * current_menu_width)

def menu_separator():
    """Print a separator line matching the current menu width."""
    print("━" * current_menu_width)

def mark_reload(service):
    ui._pending.add(service)

def apply_reloads():
    if not ui._pending:
        return

    if ui._pending & {"apache2", "nginx"} and not DRY_RUN:
        nginx.sync_https_front_doors()

    print()

    if "apache2" in ui._pending:
        print(f"  {C.CYAN}Reloading Apache2...{C.RESET}", end=" ", flush=True)
        _is_active = run(["systemctl", "is-active", "apache2"]).stdout.strip() == "active"
        _action = "reload" if _is_active else "restart"
        result = run(["systemctl", _action, "apache2"])

        if result.returncode == 0:
            print(f"{C.GREEN}✓{C.RESET}")
        else:
            print(f"{C.RED}✗{C.RESET}")
            err(result.stderr.strip())

    if "bind9" in ui._pending:
        print(f"  {C.CYAN}Reloading BIND9...{C.RESET}", end=" ", flush=True)
        _bind9_svc = network.get_bind9_service_name()
        _is_active = run(["systemctl", "is-active", _bind9_svc]).stdout.strip() == "active"
        _action = "reload" if _is_active else "restart"
        result = run(["systemctl", _action, _bind9_svc])

        if result.returncode == 0:
            print(f"{C.GREEN}✓{C.RESET}")
        else:
            print(f"{C.RED}✗{C.RESET}")
            err(result.stderr.strip())

    if "nginx" in ui._pending:
        print(f"  {C.CYAN}Reloading Nginx...{C.RESET}", end=" ", flush=True)
        _is_active = run(["systemctl", "is-active", "nginx"]).stdout.strip() == "active"
        _action = "reload" if _is_active else "restart"
        result = run(["systemctl", _action, "nginx"])

        if result.returncode == 0:
            print(f"{C.GREEN}✓{C.RESET}")
        else:
            print(f"{C.RED}✗{C.RESET}")
            err(result.stderr.strip())


#  Shared helpers

class _MockProcessResult:
    def __init__(self, returncode, stdout, stderr):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr

def run(cmd):
    """Silent subprocess wrapper.  In --dry-run mode prints the command instead."""
    if DRY_RUN:
        print(f"  {C.DIM}[dry-run] Would run: {' '.join(str(c) for c in cmd)}{C.RESET}")
        return _MockProcessResult(0, "", "")
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True
        )
    except FileNotFoundError:
        return _MockProcessResult(127, "", f"Command not found: {cmd[0]}")


def run_live(cmd):
    """Run a command and stream its output in real time.
    Returns (returncode, stderr_string).
    Only shows meaningful lines — filters apt/dpkg noise.
    In --dry-run mode prints the command and returns success immediately.
    """
    if DRY_RUN:
        print(f"  {C.DIM}[dry-run] Would run (live): {' '.join(str(c) for c in cmd)}{C.RESET}")
        return 0, ""

    SHOW_PREFIXES = (
        "Get:", "Fetched", "Unpacking", "Setting up",
        "Processing", "Reading", "Building", "Selecting",
        "Preparing", "Removing", "Update",
    )

    try:
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1
        )
    except FileNotFoundError:
        return 127, f"Command not found: {cmd[0]}"

    for line in process.stdout:
        line = line.rstrip()
        if line and any(line.startswith(p) for p in SHOW_PREFIXES):
            print(f"    {C.DIM}{line}{C.RESET}")

    _, stderr = process.communicate()
    return process.returncode, stderr


def get_serial():
    return datetime.now().strftime("%Y%m%d01")


def service_statuses(names) -> dict:
    """Map each unit to "running"/"stopped" using a single systemctl call."""
    result = run(["systemctl", "is-active", *names])
    states = result.stdout.split()      # one line per unit, in argument order
    states += [""] * (len(names) - len(states))
    return {n: "running" if st == "active" else "stopped" for n, st in zip(names, states)}


def service_status(name):
    active = service_statuses([name])[name] == "running"
    return f"{C.GREEN}running{C.RESET}" if active else f"{C.RED}stopped{C.RESET}"


# The program folder (holds web_config/) and the script the backup timer runs.
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT_PATH = os.path.join(ROOT_DIR, "zervermanager.py")


def show(cmd: list) -> bool:
    """Run a command and print all of its output (run_live hides most of it)."""
    result = run(cmd)
    print((result.stdout or result.stderr or "").rstrip())
    return result.returncode == 0


def write_file(path: str, content: str):
    """Write a text file, or only say so in dry-run mode."""
    if DRY_RUN:
        step(f"[dry-run] Would write to {path}")
        return
    with open(path, "w") as f:
        f.write(content)


def write_json(path: str, data):
    write_file(path, json.dumps(data, indent=2))


def is_installed(package: str) -> bool:
    """True only if fully installed (removed-but-configured doesn't count)."""
    result = run(["dpkg-query", "-W", "-f=${Status}", package])
    return result.returncode == 0 and result.stdout.endswith("install ok installed")
