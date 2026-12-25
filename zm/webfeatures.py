"""Web UI endpoints for the App Store, images, backups, certificates and server care."""
from __future__ import annotations

from . import apps
from . import backups
from . import care
from . import certs
from . import core
from . import docker


def state() -> dict:
    """Everything the new tabs display. Read-only."""
    images = []
    if docker.is_docker_installed():
        result = core.run(["docker", "image", "ls", "--format",
                           "{{.Repository}}:{{.Tag}}|{{.ID}}|{{.Size}}"])
        images = [line.split("|") for line in result.stdout.splitlines() if line.count("|") == 2]
    have = apps.installed_apps()
    timer = core.run(["systemctl", "is-enabled", "zervermanager-backup.timer"])
    return {
        "apps": [{"name": n, "about": about, "port": port, "installed": n in have}
                 for n, (about, port, _) in apps.APPS.items()],
        "images": images,
        "backups": backups.list_backups(),
        "scheduled": timer.stdout.strip() == "enabled",
    }


def _image(*command):
    def action(data):
        name = str(data.get("image", "")).strip()
        if not name or name.startswith("-"):
            core.err("Enter an image name.")
            return False
        code, error = core.run_live(["docker", *command, name])
        if code != 0:
            core.err(error)
        return code == 0
    return action


def _stats(data):
    result = core.run(["docker", "stats", "--no-stream"])
    print(result.stdout or result.stderr)
    return result.returncode == 0


def _security(data):
    for passed, finding in care.security_report():
        (core.ok if passed else core.warn)(finding)
    return True


def _health(data):
    care.check_health()
    return True


def _alerts(data):
    return care.set_alerts(str(data.get("webhook", "")).strip()) and (
        core.DRY_RUN or care.send_alert("Alerts are set up."))


def _swap(data):
    size = str(data.get("size", ""))
    if not size.isdigit():
        core.err("Enter a number.")
        return False
    return care.create_swap(int(size))


def _unschedule(data):
    backups.unschedule_backup()
    return True


ACTIONS = {
    "app_install": lambda d: apps.install_app(d.get("name", "")),
    "app_update": lambda d: apps.update_app(d.get("name", "")),
    "app_backup": lambda d: apps.backup_app(d.get("name", "")),
    "app_remove": lambda d: apps.remove_app(d.get("name", ""), d.get("delete_data") == "on"),
    "app_publish": lambda d: apps.publish_app(d.get("name", ""), str(d.get("domain", "")).strip().lower(),
                                              str(d.get("email", "")).strip()),
    "app_logs": lambda d: apps.show_logs(d.get("name", "")),
    "image_pull": _image("pull"),
    "image_remove": _image("rmi"),
    "image_prune": lambda d: core.run_live(["docker", "image", "prune", "-a", "-f"])[0] == 0,
    "stats": _stats,
    "backup_now": lambda d: backups.run_backup(),
    "backup_schedule": lambda d: backups.schedule_backup(d.get("frequency", ""), d.get("time", "")),
    "backup_unschedule": _unschedule,
    "backup_extract": lambda d: backups.extract_backup(d.get("name", "")),
    "cert_issue": lambda d: certs.issue_certificate(
        str(d.get("domain", "")).strip(), str(d.get("email", "")).strip(),
        "apache" if d.get("server") == "apache" else "nginx"),
    "cert_renew": lambda d: certs.renew_certificates(),
    "security": _security,
    "health": _health,
    "alerts": _alerts,
    "auto_updates": lambda d: care.enable_auto_updates(),
    "fail2ban": lambda d: care.enable_fail2ban(),
    "swap": _swap,
}


def run_action(data: dict) -> bool:
    action = ACTIONS.get(data.get("action"))
    if not action:
        core.err("Unknown action.")
        return False
    return bool(action(data))
