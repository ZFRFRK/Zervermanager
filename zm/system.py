from __future__ import annotations

from . import network

import re

import os

from . import apache
from . import core
from . import menus
from .constants import C


def service_control_menu():
    """Interactive menu to start/stop/restart/enable/disable system services with multi‑select."""
    services = ["apache2", "nginx", "bind9", "mariadb"]

    while True:
        # Display current status for each service
        core.menu_header("Manage Server Services")

        for svc, state in core.service_statuses(services).items():
            colour = C.GREEN if state == "running" else C.RED
            print(f"  {C.BOLD}{svc}{C.RESET}: {colour}{state}{C.RESET}")

        print("-" * 35)
        print("1. Start service(s)")
        print("2. Stop service(s)")
        print("3. Restart service(s)")
        print("4. Enable service(s) (start at boot)")
        print("5. Disable service(s) (don't start at boot)")
        print("6. Show detailed status of service(s)")
        print("0. Back")

        choice = input("  \nChoice: ").strip()

        if choice == "0":
            break

        if choice not in ("1", "2", "3", "4", "5", "6"):
            core.warn("Invalid choice.")
            continue

        # Show numbered list of services
        print()
        for i, svc in enumerate(services, 1):
            print(f"  {C.BOLD}{i}.{C.RESET} {svc}")
        print()

        # Get multi‑selection
        raw = input("  Select service(s) (e.g. 1, 1-3, 1,2,3 or all): ").strip().lower()
        if not raw:
            core.warn("No services selected.")
            continue

        selected_indices = set()

        if raw == "all":
            selected_indices = set(range(len(services)))
        else:
            # Parse comma‑separated or range (1-3)
            parts = raw.replace(" ", "").split(",")
            for part in parts:
                if "-" in part:
                    try:
                        start, end = map(int, part.split("-"))
                        for idx in range(start - 1, end):
                            if 0 <= idx < len(services):
                                selected_indices.add(idx)
                    except ValueError:
                        core.warn(f"Invalid range: {part}")
                else:
                    try:
                        idx = int(part) - 1
                        if 0 <= idx < len(services):
                            selected_indices.add(idx)
                        else:
                            core.warn(f"Invalid number: {part}")
                    except ValueError:
                        core.warn(f"Invalid input: {part}")

        if not selected_indices:
            core.warn("No valid services selected.")
            continue

        selected_services = [services[i] for i in sorted(selected_indices)]

        # Perform the chosen action on each selected service
        for svc in selected_services:
            if choice == "1":   # start
                core.step(f"Starting {svc}...")
                result = core.run(["systemctl", "start", svc])
            elif choice == "2": # stop
                core.step(f"Stopping {svc}...")
                result = core.run(["systemctl", "stop", svc])
            elif choice == "3": # restart
                core.step(f"Restarting {svc}...")
                result = core.run(["systemctl", "restart", svc])
            elif choice == "4": # enable
                core.step(f"Enabling {svc}...")
                result = core.run(["systemctl", "enable", svc])
            elif choice == "5": # disable
                core.step(f"Disabling {svc}...")
                result = core.run(["systemctl", "disable", svc])
            elif choice == "6": # status
                core.step(f"Status of {svc}:")
                result = core.run(["systemctl", "status", svc, "--no-pager"])
                print(result.stdout)
                continue  # no need to print success/failure for status

            if result.returncode == 0:
                core.ok(f"{svc}: command successful. New status: {core.service_status(svc)}")
            else:
                core.err(f"{svc}: command failed:\n{result.stderr.strip()}")
        print()  # blank line after processing all selected services


#  Reload all related services

def reload_all_services():
    core.menu_header("Reload All Related Services")

    services = [
        ("apache2", "Apache2", "reload"),
        ("nginx",   "Nginx",   "reload"),
        ("bind9",   "BIND9",   "reload"),
        ("mariadb", "MariaDB", "restart"),
    ]

    any_action = False

    for service, label, action in services:
        status = core.run(["systemctl", "is-active", service])

        if status.stdout.strip() == "active":
            any_action = True
            print(
                f"  {C.CYAN}{action.capitalize()}ing {label}...{C.RESET}",
                end=" ", flush=True
            )
            result = core.run(["systemctl", action, service])

            if result.returncode == 0:
                print(f"{C.GREEN}✓{C.RESET}")
            else:
                print(f"{C.RED}✗{C.RESET}")
                core.err(result.stderr.strip())
        else:
            print(f"  {C.DIM}{label}: not running — skipped.{C.RESET}")

    print()

    if any_action:
        core.ok("All active services reloaded.")
    else:
        core.warn("No services were running.")


#  Dependency check / auto-install

def fix_dpkg():
    """Run dpkg --configure -a and apt --fix-broken install to repair any interrupted package installs."""
    core.info("Repairing package state (dpkg --configure -a)...")
    rc, stderr = core.run_live(["dpkg", "--configure", "-a"])
    if rc != 0 and stderr.strip():
        core.warn(f"dpkg repair note: {stderr.strip()[:200]}")
    core.info("Running apt --fix-broken install -y...")
    core.run_live(["apt", "--fix-broken", "install", "-y"])
    core.ok("OS Maintenance package repair complete.")


def ensure_dependencies(auto_install=True):
    """Check Apache2 and BIND9 are installed; auto-install any that are missing."""
    packages = required_packages()
    # One query for all four. Unknown packages only add a line on stderr.
    result = core.run(["dpkg-query", "-W", "-f=${Package}\t${Status}\n", *packages])
    installed = {line.split("\t")[0] for line in result.stdout.splitlines()
                 if line.endswith("install ok installed")}
    missing = [pkg for pkg in packages if pkg not in installed]

    if not missing:
        return []

    if not auto_install:
        return missing

    print(f"\n{C.YELLOW}  Missing packages: {', '.join(missing)}{C.RESET}")
    print(f"  {C.CYAN}Auto-installing...{C.RESET}\n")

    core.run_live(["apt-get", "update"])

    rc, stderr = core.run_live(
        ["apt-get", "install", "-y", "--no-install-recommends"] + missing
    )

    if rc != 0:
        core.err(f"Install failed:\n{stderr.strip()}")
        return missing

    core.ok(f"Installed: {', '.join(missing)}")

    if "apache2" in missing:
        apache.ensure_modules()
        r = core.run(["systemctl", "enable", "--now", "apache2"])
        core.ok("Apache2 enabled.") if r.returncode == 0 else core.err(r.stderr.strip())

    if "bind9" in missing:
        r = core.run(["systemctl", "enable", "--now", "bind9"])
        core.ok("BIND9 enabled.") if r.returncode == 0 else core.err(r.stderr.strip())

        # Create an empty named.conf.local if it doesn't exist yet
        if not os.path.isfile(core.NAMED_CONF_LOCAL):
            if core.DRY_RUN:
                core.step(f"[dry-run] Would create {core.NAMED_CONF_LOCAL}")
            else:
                core.backup_config(core.NAMED_CONF_LOCAL)
                core.write_file(core.NAMED_CONF_LOCAL, "// Local zones\n")
                core.ok("Created empty named.conf.local.")

    print()
    return []


def is_ubuntu_lts(os_name: str) -> bool:
    """The Ubuntu Server LTS releases this program targets."""
    return re.search(r"ubuntu (22|24|26)\.04", os_name.lower()) is not None


def has_desktop() -> bool:
    return any(core.is_installed(p) for p in ("ubuntu-desktop", "ubuntu-desktop-minimal"))


def required_packages() -> list:
    packages = ["apache2", "bind9", "mariadb-server"]
    # ifupdown competes with netplan, which Ubuntu Server uses.
    if not network.detect_netplan():
        packages.insert(2, "ifupdown")
    return packages


def detect_codename():
    """Extract and return the OS codename (e.g. 'bullseye', 'bookworm', 'trixie')."""
    os_name = menus.get_os_version().lower()
    for codename in ("bullseye", "bookworm", "trixie"):
        if codename in os_name:
            return codename
    return ""

def check_os_compatibility():
    """Return a 3-tier compatibility status for the running OS."""
    os_name = menus.get_os_version()
    lower = os_name.lower()
    
    if "debian" in lower and any(kw in lower for kw in ("11", "bullseye", "12", "bookworm", "13", "trixie")):
        return "supported", os_name
    if "ubuntu" in lower:
        return "ubuntu", os_name
    if any(kw in lower for kw in ("debian", "raspbian", "raspberry")):
        return "uncertain", os_name
    return "unsupported", os_name
