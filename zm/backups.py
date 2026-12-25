from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from datetime import datetime

from . import core
from . import ui


#  Backups (manual and scheduled)

BACKUP_DIR = "/var/backups/zervermanager"
BACKUP_KEEP = 7
BACKUP_PATHS = ["/var/www", "/etc/apache2", "/etc/nginx", "/etc/bind",
                "/etc/postfix", "/etc/dovecot", "/etc/servermanager",
                "/opt/zervermanager/stacks"]
BACKUP_UNIT = "/etc/systemd/system/zervermanager-backup"
_BACKUP_NAME_RE = re.compile(r"\d{8}-\d{6}")


def list_backups() -> list:
    """Names of completed backups, newest first."""
    if not os.path.isdir(BACKUP_DIR):
        return []
    return sorted((n for n in os.listdir(BACKUP_DIR) if _BACKUP_NAME_RE.fullmatch(n)), reverse=True)


def run_backup() -> bool:
    """Archive sites, configs and databases, then prune old backups."""
    if core.DRY_RUN:
        core.step(f"[dry-run] Would back up to {BACKUP_DIR}")
        return True
    partial = None
    try:
        os.makedirs(BACKUP_DIR, mode=0o700, exist_ok=True)
        os.chmod(BACKUP_DIR, 0o700)
        name = datetime.now().strftime("%Y%m%d-%H%M%S")
        work = os.path.join(BACKUP_DIR, name + ".partial")
        os.mkdir(work, 0o700)
        partial = work
        paths = [p for p in BACKUP_PATHS if os.path.exists(p)]
        if paths:
            # pigz writes the same .gz format using every core
            compress = "--use-compress-program=pigz" if shutil.which("pigz") else "--gzip"
            r = subprocess.run(["tar", compress, "-cpf", f"{work}/files.tar.gz", *paths],
                               capture_output=True, text=True)
            if r.returncode > 1:        # 1 only means a file changed while being read
                raise RuntimeError(f"tar failed: {r.stderr.strip()[-300:]}")
        if shutil.which("mysqldump"):
            with open(f"{work}/databases.sql", "wb") as out:
                r = subprocess.run(["mysqldump", "--all-databases", "--single-transaction"],
                                   stdout=out, stderr=subprocess.PIPE)
            if r.returncode != 0:
                raise RuntimeError(f"mysqldump failed: {r.stderr.decode(errors='replace').strip()[-300:]}")
        if not os.listdir(work):
            raise RuntimeError("nothing to back up")
        os.rename(work, os.path.join(BACKUP_DIR, name))
    except (OSError, RuntimeError) as e:
        if partial:
            shutil.rmtree(partial, ignore_errors=True)
        core.err(f"Backup failed: {e}")
        return False
    for old in list_backups()[BACKUP_KEEP:]:
        shutil.rmtree(os.path.join(BACKUP_DIR, old), ignore_errors=True)
    core.ok(f"Backup saved: {BACKUP_DIR}/{name}")
    return True


RESTORE_DIR = "/root/zervermanager-restore"


def extract_backup(name: str) -> bool:
    """Unpack a backup into RESTORE_DIR for review. Live files are not touched."""
    if name not in list_backups():
        core.err(f"No backup named {name}. See: backup list")
        return False
    source, target = os.path.join(BACKUP_DIR, name), os.path.join(RESTORE_DIR, name)
    if core.DRY_RUN:
        core.step(f"[dry-run] Would extract {name} to {target}")
        return True
    os.makedirs(target, mode=0o700, exist_ok=True)
    archive = os.path.join(source, "files.tar.gz")
    if os.path.exists(archive):
        r = subprocess.run(["tar", "-xzpf", archive, "-C", target], capture_output=True, text=True)
        if r.returncode != 0:
            core.err(f"Could not extract: {r.stderr.strip()[-300:]}")
            return False
    dump = os.path.join(source, "databases.sql")
    if os.path.exists(dump):
        shutil.copy2(dump, target)
    core.ok(f"Extracted to {target}. Copy back what you need.")
    return True


def backup_units(frequency: str, at: str) -> tuple:
    """Return (service, timer) unit text. Raises ValueError on bad input."""
    if frequency not in ("daily", "weekly"):
        raise ValueError("Frequency must be daily or weekly.")
    match = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", at)
    if not match:
        raise ValueError("Time must be HH:MM, for example 02:30.")
    when = f"{int(match[1]):02d}:{match[2]}:00"
    day = "Sun " if frequency == "weekly" else ""
    script = core.SCRIPT_PATH.replace("%", "%%")
    service = ("[Unit]\nDescription=Zervermanager backup\n\n[Service]\nType=oneshot\n"
               f'ExecStart="{sys.executable}" "{script}" --scheduled-backup\n')
    timer = ("[Unit]\nDescription=Zervermanager backup schedule\n\n[Timer]\n"
             f"OnCalendar={day}*-*-* {when}\nPersistent=true\n\n"
             "[Install]\nWantedBy=timers.target\n")
    return service, timer


def schedule_backup(frequency: str, at: str) -> bool:
    service, timer = backup_units(frequency, at)
    if core.DRY_RUN:
        core.step(f"[dry-run] Would schedule a {frequency} backup at {at}")
        return True
    try:
        for suffix, text in ((".service", service), (".timer", timer)):
            with open(BACKUP_UNIT + suffix, "w") as f:
                f.write(text)
    except OSError as e:
        core.err(f"Could not write the schedule: {e}")
        return False
    for args in (["daemon-reload"], ["enable", "zervermanager-backup.timer"],
                 ["restart", "zervermanager-backup.timer"]):
        r = core.run(["systemctl", *args])
        if r.returncode != 0:
            core.err(f"systemctl {args[0]} failed: {r.stderr.strip()}")
            return False
    core.ok(f"Scheduled {frequency} backup at {at}.")
    return True


def unschedule_backup():
    r = core.run(["systemctl", "disable", "--now", "zervermanager-backup.timer"])
    if r.returncode != 0:
        core.err(f"Could not turn off the schedule: {r.stderr.strip()}")
        return
    core.ok("Automatic backups are off.")


def backup_menu():
    while True:
        saved = list_backups()
        on = core.run(["systemctl", "is-enabled", "zervermanager-backup.timer"]).stdout.strip() == "enabled"
        print()
        ui.ui_box([f"Automatic: {'on' if on else 'off'}",
                f"Latest:    {saved[0] if saved else 'none yet'}",
                f"Kept:      {len(saved)} of {BACKUP_KEEP}",
                "",
                "1  Back up now",
                "2  Schedule automatic backups",
                "3  Turn automatic backups off",
                "4  List backups",
                "0  Back"], "Backups")
        choice = input("  Choice: ").strip()
        if choice == "1":
            run_backup()
        elif choice == "2":
            freq = input("  daily or weekly (Sunday) [daily]: ").strip().lower() or "daily"
            at = input("  Time, 24h HH:MM [02:00]: ").strip() or "02:00"
            try:
                schedule_backup(freq, at)
            except ValueError as e:
                core.warn(str(e))
        elif choice == "3":
            unschedule_backup()
        elif choice == "4":
            for name in saved:
                print(f"    {BACKUP_DIR}/{name}")
            if not saved:
                core.info("No backups yet.")
        elif choice == "0":
            return
        else:
            core.warn("Choose 0-4.")
