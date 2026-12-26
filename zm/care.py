"""Server care: security check, health alerts, updates, fail2ban and swap."""
from __future__ import annotations

from . import storage

import json
import os
import re
import shutil
import socket
import sys
import urllib.request

from . import core
from . import webauth

ALERT_FILE = "/etc/zervermanager/alerts.json"
UNIT = "/etc/systemd/system/zervermanager-health"
WATCHED = ("apache2", "nginx", "mariadb", "named", "postfix", "dovecot", "docker")


def security_report() -> list:
    """Return (passed, finding) pairs. Read-only."""
    ssh = core.run(["sshd", "-T"]).stdout.lower()
    checks = [("permitrootlogin yes" not in ssh, "SSH: root cannot log in with a password"),
              ("passwordauthentication yes" not in ssh, "SSH: password login is off (use keys)")]
    if not ssh:
        checks = [(False, "SSH settings could not be read")]
    checks += [
        ("Status: active" in core.run(["ufw", "status"]).stdout, "Firewall is on"),
        (core.is_installed("fail2ban"), "fail2ban blocks repeated login attempts"),
        (core.is_installed("unattended-upgrades"), "Automatic security updates are installed"),
        (bool(webauth.stored_hash()), "Web UI has a password"),
        (not os.path.exists("/var/run/reboot-required"), "No reboot is pending"),
    ]
    return checks


def health_problems(disk_limit: int = 90) -> list:
    problems = []
    usage = shutil.disk_usage("/")
    percent = 100 * usage.used / usage.total
    if percent >= disk_limit:
        problems.append(f"Disk is {percent:.0f}% full")
    # Only units that are enabled count: a stopped, unused service is not a fault.
    for name in WATCHED:
        if (core.run(["systemctl", "is-enabled", name]).stdout.strip() == "enabled"
                and core.run(["systemctl", "is-active", name]).stdout.strip() != "active"):
            problems.append(f"{name} is not running")
    return problems


def _webhook() -> str:
    try:
        with open(ALERT_FILE) as f:
            return json.load(f).get("webhook", "")
    except (OSError, ValueError, AttributeError):
        return ""


def send_alert(text: str) -> bool:
    url = _webhook()
    if not url:
        return False
    message = f"[{socket.gethostname()}] {text}"
    if "ntfy" in url:
        body, kind = message.encode(), "text/plain"
    else:       # Discord reads "content", Slack reads "text"
        body, kind = json.dumps({"content": message, "text": message}).encode(), "application/json"
    request = urllib.request.Request(url, data=body, headers={
        "Content-Type": kind, "User-Agent": "Zervermanager"})
    try:
        urllib.request.urlopen(request, timeout=10).close()
        return True
    except (OSError, ValueError) as e:
        core.err(f"Alert not sent: {e}")
        return False


def check_health(alert: bool = False) -> int:
    problems = health_problems() + storage.problems()
    for problem in problems:
        core.warn(problem)
    if not problems:
        core.ok("No problems found.")
    elif alert:
        send_alert("; ".join(problems))
    return 1 if problems else 0


def set_alerts(url: str) -> bool:
    """Save the webhook and check every 15 minutes."""
    if not re.fullmatch(r"https://\S+", url):
        core.err("The webhook must be an https:// address.")
        return False
    if core.DRY_RUN:
        core.step("[dry-run] Would save the webhook and schedule health checks")
        return True
    os.makedirs(os.path.dirname(ALERT_FILE), mode=0o700, exist_ok=True)
    core.write_json(ALERT_FILE, {"webhook": url})
    os.chmod(ALERT_FILE, 0o600)
    script = core.SCRIPT_PATH.replace("%", "%%")
    core.write_file(f"{UNIT}.service", "[Unit]\nDescription=Zervermanager health check\n\n"
                    f'[Service]\nType=oneshot\nExecStart="{sys.executable}" "{script}" health --alert\n'
                    "SuccessExitStatus=1\n")
    core.write_file(f"{UNIT}.timer", "[Unit]\nDescription=Health check schedule\n\n[Timer]\n"
                    "OnBootSec=5min\nOnUnitActiveSec=15min\n\n[Install]\nWantedBy=timers.target\n")
    core.run(["systemctl", "daemon-reload"])
    if core.run(["systemctl", "enable", "--now", "zervermanager-health.timer"]).returncode != 0:
        core.err("Could not start the health timer.")
        return False
    core.ok("Alerts are on.")
    return True


def _install(*packages: str) -> bool:
    core.run_live(["apt-get", "update"])
    code, error = core.run_live(["apt-get", "install", "-y", *packages])
    if code != 0:
        core.err(error)
    return code == 0


def enable_auto_updates() -> bool:
    if not _install("unattended-upgrades"):
        return False
    core.write_file("/etc/apt/apt.conf.d/20auto-upgrades",
                    'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n')
    core.ok("Automatic security updates are on.")
    return True


def enable_fail2ban() -> bool:
    # python3-systemd lets fail2ban read the journal; Debian 12 has no auth.log.
    if not _install("fail2ban", "python3-systemd"):
        return False
    core.write_file("/etc/fail2ban/jail.d/zervermanager.local",
                    "[sshd]\nenabled = true\nbackend = systemd\nmaxretry = 5\nbantime = 1h\n")
    core.run(["systemctl", "enable", "fail2ban"])
    if core.run(["systemctl", "restart", "fail2ban"]).returncode != 0:
        core.err("fail2ban did not start.")
        return False
    core.ok("fail2ban is protecting SSH.")
    return True


def create_swap(gigabytes: int, path: str = "/swapfile") -> bool:
    if not 1 <= gigabytes <= 32:
        core.err("Choose between 1 and 32 GB.")
        return False
    if os.path.exists(path):
        core.err(f"{path} already exists.")
        return False
    if shutil.disk_usage("/").free < (gigabytes + 2) * 1024 ** 3:
        core.err("Not enough free disk space.")
        return False
    for command in (["fallocate", "-l", f"{gigabytes}G", path], ["chmod", "600", path],
                    ["mkswap", path], ["swapon", path]):
        result = core.run(command)
        if result.returncode != 0:
            core.err(f"{command[0]} failed: {result.stderr.strip()}")
            if not core.DRY_RUN and os.path.exists(path):
                os.remove(path)
            return False
    if not core.DRY_RUN:
        with open("/etc/fstab", "a+") as f:
            f.seek(0)
            text = f.read()
            if path not in text.split():
                f.write(("" if text.endswith("\n") else "\n") + f"{path} none swap sw 0 0\n")
    core.ok(f"{gigabytes} GB of swap added.")
    return True


def care_menu():
    while True:
        core.menu_header("Server Care")
        print("1. Security check\n2. Health check\n3. Set up alerts (Discord, Slack or ntfy)\n"
              "4. Turn on automatic security updates\n5. Protect SSH with fail2ban\n"
              "6. Add swap space\n0. Back")
        choice = input("  \nChoice: ").strip()
        if choice == "0":
            return
        if choice == "1":
            for passed, finding in security_report():
                (core.ok if passed else core.warn)(finding)
        elif choice == "2":
            check_health()
        elif choice == "3":
            if set_alerts(input("  Webhook address: ").strip()):
                send_alert("Alerts are set up.")
        elif choice == "4":
            enable_auto_updates()
        elif choice == "5":
            enable_fail2ban()
        elif choice == "6":
            size = input("  Size in GB [2]: ").strip() or "2"
            create_swap(int(size)) if size.isdigit() else core.warn("Enter a number.")
        else:
            core.warn("Invalid choice.")
