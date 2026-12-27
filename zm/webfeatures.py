"""Web UI endpoints for the App Store, images, backups, certificates and server care."""
from __future__ import annotations

from . import webauth

from . import safety

from . import auth

from . import storage

from . import minecraft

from . import localssl

from . import dkim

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
        "servers": minecraft.servers(),
        "shares": storage.shares(),
        "snapshots": [s["id"] for s in safety.snapshot_list()],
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


def _minecraft_create(d):
    try:
        port, memory = int(d.get("port") or 25565), int(d.get("memory") or 2)
    except ValueError:
        core.err("Port and memory must be numbers.")
        return False
    return minecraft.create(str(d.get("name", "")).strip().lower(), d.get("eula") == "on", port, memory,
                            str(d.get("type") or "PAPER"), str(d.get("version") or "LATEST").upper())


def _mc_name(d):
    return str(d.get("name", "")).strip().lower()


def _share_name(d):
    return str(d.get("name", "")).strip().lower()


def _snapshot_restore(d):
    snap = str(d.get("id", ""))
    if snap not in [s.get("id") for s in safety.snapshot_list()]:
        core.err("Choose a saved snapshot.")
        return False
    preview = d.get("preview") == "on" or core.DRY_RUN
    if not preview and not safety.cli_snapshot_create("before restore"):
        core.err("Could not save the current settings first, so nothing was restored.")
        return False
    return safety.snapshot_restore(snap, dry_run=preview)


def _doctor(d):
    safety.cli_doctor(None, fix=d.get("fix") == "on")
    return True


def _password(d):
    new = str(d.get("password", ""))
    if not webauth.stored_hash():
        core.err("Set the first password from the terminal: sudo zervermanager passwd")
        return False
    if len(new) < 8 or new != d.get("repeat"):
        core.err("Passwords must match and have at least 8 characters.")
        return False
    if not core.DRY_RUN:
        auth.auth_reset(new)
    core.ok("Password changed. Your browser will ask you to sign in again.")
    return True


def _mc_volume(action):
    def run(d):
        name = _mc_name(d)
        if name not in minecraft.servers():
            core.err("No such Minecraft server.")
            return False
        if action == "logs":
            return apps.show_logs(f"mc-{name}")
        if action == "backup":
            return apps.backup_app(f"mc-{name}")
        return apps.remove_app(f"mc-{name}", d.get("delete_data") == "on")
    return run


def _safe_mode(d):
    on = d.get("state") == "on"
    (safety.safe_mode_on if on else safety.safe_mode_off)()
    core.ok(f"Safe mode is {'on' if on else 'off'}.")
    return True


# Still allowed while safe mode is on.
RECOVERY = {"safe_mode", "snapshot_create", "snapshot_diff", "snapshot_restore", "audit", "doctor", "password"}


ACTIONS = {
    "safe_mode": _safe_mode,
    "snapshot_create": lambda d: bool(safety.cli_snapshot_create(str(d.get("label", ""))[:60])),
    "snapshot_diff": lambda d: safety.cli_snapshot_diff(str(d.get("id", ""))) or True,
    "snapshot_restore": _snapshot_restore,
    "audit": lambda d: safety.cli_audit_tail(50) or True,
    "doctor": _doctor,
    "password": _password,
    "mc_logs": _mc_volume("logs"),
    "mc_backup": _mc_volume("backup"),
    "mc_remove": _mc_volume("remove"),
    "disks": lambda d: storage.show_disks(),
    "disk_health": lambda d: storage.check_disks(),
    "share_add": lambda d: storage.add_share(_share_name(d), str(d.get("user", "")).strip().lower(),
                                             str(d.get("password", "")), d.get("timemachine") == "on"),
    "share_remove": lambda d: storage.remove_share(_share_name(d)),
    "nfs_add": lambda d: storage.add_export(_share_name(d), str(d.get("network", "")).strip()),
    "nfs_remove": lambda d: storage.remove_export(_share_name(d)),
    "big_files": lambda d: storage.big_files(str(d.get("path", "")).strip() or storage.SHARE_ROOT),
    "recycle_empty": lambda d: storage.empty_recycle(),
    "banner": lambda d: storage.login_banner(d.get("state") == "on"),
    "mc_create": _minecraft_create,
    "mc_power": lambda d: minecraft.power(_mc_name(d), d.get("do", "")),
    "mc_command": lambda d: minecraft.command(_mc_name(d), str(d.get("command", ""))),
    "mc_list": lambda d: print("Servers: " + (", ".join(minecraft.servers()) or "none")) or True,
    "dkim_setup": lambda d: dkim.setup_dkim(str(d.get("domain", "")).strip()),
    "local_cert": lambda d: localssl.issue(str(d.get("name", ""))),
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
    if safety.is_safe_mode() and data.get("action") not in RECOVERY:
        core.err("Safe mode is on. Only recovery actions work until you turn it off.")
        return False
    return bool(action(data))
