"""NAS features: disks, Samba and NFS shares, recycle bin and login summary."""
from __future__ import annotations

import getpass
import ipaddress
import os
import pwd
import re
import subprocess

from . import core
from . import ui

SHARE_ROOT = "/srv/shares"
SMB_CONF = "/etc/samba/smb.conf"
SHARES_CONF = "/etc/samba/zervermanager.conf"
EXPORTS = "/etc/exports.d/zervermanager.exports"
BANNER = "/etc/update-motd.d/99-zervermanager"
_NAME_RE = re.compile(r"[a-z][a-z0-9-]{0,29}")

BANNER_SCRIPT = """#!/bin/sh
# Added by Zervermanager: a short server summary at SSH login.
echo
echo "  Uptime : $(uptime -p)"
echo "  Memory : $(free -h | awk '/^Mem:/ {print $3 " of " $2}')"
df -h --output=target,pcent,avail -x tmpfs -x devtmpfs -x overlay -x squashfs -x efivarfs 2>/dev/null |
    awk 'NR>1 {print "  Disk   : " $1 " " $2 " used, " $3 " free"}'
failed=$(systemctl --failed --no-legend 2>/dev/null | wc -l)
[ "$failed" -gt 0 ] && echo "  WARNING: $failed failed service(s). Run: systemctl --failed"
echo
"""


def _read(path: str) -> str:
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ""


def _install(*packages: str) -> bool:
    if all(core.is_installed(p) for p in packages):
        return True
    core.run_live(["apt-get", "update"])
    return core.run_live(["apt-get", "install", "-y", *packages])[0] == 0


def mounts() -> list:
    """(mount point, percent used, free) for every real filesystem."""
    out = core.run(["df", "-hP", "-x", "tmpfs", "-x", "devtmpfs", "-x", "overlay",
                    "-x", "squashfs", "-x", "efivarfs"]).stdout
    rows = [line.split(None, 5) for line in out.splitlines()[1:]]
    return [(r[5], int(r[4].rstrip("%")), r[3]) for r in rows if len(r) == 6 and r[4] != "-"]


def show_disks() -> bool:
    for path, percent, free in mounts():
        print(f"  {path:24} {ui.usage_bar(percent)}  {free} free")
    print(core.run(["lsblk", "-o", "NAME,SIZE,TYPE,FSTYPE,MOUNTPOINT,MODEL"]).stdout)
    return True


def _disks() -> list:
    out = core.run(["lsblk", "-dno", "NAME,TYPE"]).stdout
    return [f"/dev/{p[0]}" for p in (l.split() for l in out.splitlines())
            if len(p) == 2 and p[1] == "disk" and not p[0].startswith(("zram", "ram"))]


def failing_disks() -> list:
    """Disks whose own SMART self-assessment says FAILED. Needs smartmontools."""
    return [d for d in _disks() if "FAILED" in core.run(["smartctl", "-H", d]).stdout]


def check_disks() -> bool:
    if not _install("smartmontools"):
        return False
    for disk in _disks():
        text = core.run(["smartctl", "-H", disk]).stdout
        if "PASSED" in text or ": OK" in text:
            core.ok(f"{disk}: healthy")
        elif "FAILED" in text:
            core.err(f"{disk}: FAILING. Back up its data now.")
        else:
            core.warn(f"{disk}: no SMART data (normal for virtual disks)")
    return True


def problems() -> list:
    """Extra findings for the health check: full data disks and failing drives."""
    found = [f"{path} is {percent}% full" for path, percent, _ in mounts()
             if path != "/" and percent >= 90]
    return found + [f"{disk} is failing" for disk in failing_disks()]


def big_files(path: str, count: int = 15) -> bool:
    if not os.path.isdir(path):
        core.err("That folder does not exist.")
        return False
    sizes = []
    for folder, _, files in os.walk(path):
        for name in files:
            full = os.path.join(folder, name)
            try:
                if not os.path.islink(full):
                    sizes.append((os.path.getsize(full), full))
            except OSError:
                pass
        sizes = sorted(sizes, reverse=True)[:count]
    for size, full in sizes:
        print(f"  {size / 1024 ** 2:10.1f} MB  {full}")
    return True


def shares() -> list:
    return re.findall(r"^\[([a-z0-9-]+)\]", _read(SHARES_CONF), re.M)


def share_block(name: str, user: str, timemachine: bool = False) -> str:
    modules = "recycle"
    extra = ""
    if timemachine:     # lets macOS use the share as a backup disk
        modules = "catia fruit streams_xattr recycle"
        extra = "   fruit:time machine = yes\n"
    return (f"[{name}]\n   path = {SHARE_ROOT}/{name}\n   valid users = {user}\n"
            "   read only = no\n   create mask = 0660\n   directory mask = 0770\n"
            f"   vfs objects = {modules}\n   recycle:repository = .recycle/%U\n"
            "   recycle:keeptree = yes\n   recycle:touch = yes\n" + extra)


def _without(text: str, name: str) -> str:
    return re.sub(rf"^\[{re.escape(name)}\]\n(?:[ \t].*\n)*", "", text, flags=re.M)


def _apply_samba(content: str) -> bool:
    """Write our share file, keep it only if Samba accepts it."""
    old = _read(SHARES_CONF)
    core.write_file(SHARES_CONF, content)
    if f"include = {SHARES_CONF}" not in _read(SMB_CONF):
        core.backup_config(SMB_CONF)
        core.write_file(SMB_CONF, _read(SMB_CONF) + f"\n[global]\n   include = {SHARES_CONF}\n")
    if core.run(["testparm", "-s"]).returncode != 0:
        core.write_file(SHARES_CONF, old)
        core.err("Samba rejected the configuration, so nothing changed.")
        return False
    core.run(["systemctl", "restart", "smbd"])
    return True


def add_share(name: str, user: str, password: str, timemachine: bool = False) -> bool:
    if not (_NAME_RE.fullmatch(name) and _NAME_RE.fullmatch(user)):
        core.err("Share and user names: lowercase letters, numbers and dashes.")
        return False
    if len(password) < 8 or "\n" in password:
        core.err("The password needs at least 8 characters.")
        return False
    if name in shares() or name in ("global", "homes", "printers"):
        core.err(f"A share called {name} already exists.")
        return False
    try:
        existing = pwd.getpwnam(user)
    except KeyError:
        existing = None
    if existing and existing.pw_uid < 1000:
        core.err(f"{user} is a system account. Choose another name.")
        return False
    if not _install("samba"):
        return False
    folder = f"{SHARE_ROOT}/{name}"
    if core.DRY_RUN:
        core.step(f"[dry-run] Would create user {user} and share {folder}")
        return True
    if not existing:        # file access only: no login shell
        core.run(["useradd", "--no-create-home", "--shell", "/usr/sbin/nologin", user])
    os.makedirs(folder, exist_ok=True)
    core.run(["chown", f"{user}:", folder])
    os.chmod(folder, 0o770)
    # The password goes through stdin so it never shows up in the process list.
    result = subprocess.run(["smbpasswd", "-s", "-a", user], input=f"{password}\n{password}\n",
                            capture_output=True, text=True)
    if result.returncode != 0:
        core.err(result.stderr.strip())
        return False
    if not _apply_samba(_read(SHARES_CONF) + share_block(name, user, timemachine)):
        return False
    if "Status: active" in core.run(["ufw", "status"]).stdout:
        core.run(["ufw", "allow", "Samba"])
    core.ok(f"Share ready: \\\\{os.uname().nodename}\\{name}  (smb://{os.uname().nodename}/{name})")
    return True


def remove_share(name: str) -> bool:
    if name not in shares():
        core.err("No such share.")
        return False
    if not _apply_samba(_without(_read(SHARES_CONF), name)):
        return False
    core.ok(f"Share removed. The files are still in {SHARE_ROOT}/{name}")
    return True


def empty_recycle(days: int = 30) -> bool:
    """Delete recycled files older than `days`."""
    command = ["find", SHARE_ROOT, "-type", "f", "-path", "*/.recycle/*", "-mtime", f"+{days}", "-delete"]
    if core.run(command).returncode != 0:
        core.err("Could not clean the recycle bin.")
        return False
    core.ok(f"Removed recycled files older than {days} days.")
    return True


def add_export(name: str, network: str) -> bool:
    """Share SHARE_ROOT/name over NFS with one private network."""
    try:
        net = ipaddress.ip_network(network, strict=False)
    except ValueError:
        net = None
    # NFS trusts the client's user IDs, so it is never offered to public addresses.
    if not _NAME_RE.fullmatch(name) or not net or not net.is_private or net.prefixlen < 8:
        core.err("Give a share name and a private network such as 192.168.1.0/24.")
        return False
    if not _install("nfs-kernel-server"):
        return False
    folder = f"{SHARE_ROOT}/{name}"
    if not core.DRY_RUN:
        os.makedirs(folder, exist_ok=True)
        os.makedirs(os.path.dirname(EXPORTS), exist_ok=True)
    old = _read(EXPORTS)
    kept = "".join(l for l in old.splitlines(True) if not l.startswith(folder + " "))
    core.write_file(EXPORTS, kept + f"{folder} {net}(rw,sync,no_subtree_check,root_squash)\n")
    if core.run(["exportfs", "-ra"]).returncode != 0:
        core.write_file(EXPORTS, old)
        core.err("NFS rejected the export, so nothing changed.")
        return False
    core.ok(f"Mount it with: mount -t nfs SERVER_IP:{folder} /mnt/{name}")
    return True


def remove_export(name: str) -> bool:
    folder = f"{SHARE_ROOT}/{name}"
    lines = _read(EXPORTS).splitlines(True)
    kept = [l for l in lines if not l.startswith(folder + " ")]
    if len(kept) == len(lines):
        core.err("No such NFS export.")
        return False
    core.write_file(EXPORTS, "".join(kept))
    core.run(["exportfs", "-ra"])
    core.ok("Export removed. The files were kept.")
    return True


def login_banner(on: bool) -> bool:
    if core.DRY_RUN:
        core.step(f"[dry-run] Would turn the login summary {'on' if on else 'off'}")
    elif on:
        core.write_file(BANNER, BANNER_SCRIPT)
        os.chmod(BANNER, 0o755)
    elif os.path.exists(BANNER):
        os.remove(BANNER)
    core.ok(f"Login summary is {'on' if on else 'off'}.")
    return True


def storage_menu():
    while True:
        core.menu_header("Storage and NAS")
        print(f"Shares: {', '.join(shares()) or 'none yet'}\n")
        print("1. Disk usage\n2. Disk health\n3. Add file share (Windows, macOS, Linux)\n"
              "4. Remove file share\n5. Add NFS export\n6. Remove NFS export\n7. Find large files\n"
              "8. Empty old recycle bin files\n9. Turn login summary on or off\n0. Back")
        choice = input("  \nChoice: ").strip()
        if choice == "0":
            return
        if choice == "1":
            show_disks()
        elif choice == "2":
            check_disks()
        elif choice == "3":
            name = input("  Share name: ").strip().lower()
            user = input("  User name: ").strip().lower()
            password = getpass.getpass("  Password (8+ characters): ")
            add_share(name, user, password,
                      core.prompt_confirm("Use it for macOS Time Machine?", default="no"))
        elif choice in ("4", "5", "6"):
            name = input("  Share name: ").strip().lower()
            if choice == "4":
                remove_share(name)
            elif choice == "5":
                add_export(name, input("  Allowed network [192.168.1.0/24]: ").strip() or "192.168.1.0/24")
            else:
                remove_export(name)
        elif choice == "7":
            big_files(input(f"  Folder [{SHARE_ROOT}]: ").strip() or SHARE_ROOT)
        elif choice == "8":
            empty_recycle()
        elif choice == "9":
            login_banner(not os.path.exists(BANNER))
        else:
            core.warn("Choose 0-9.")
