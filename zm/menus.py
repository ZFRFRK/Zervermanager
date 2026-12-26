from __future__ import annotations

from . import prefs

import shutil
import sys

from . import core
from . import metrics
from . import network
from . import system
from . import ui
from .constants import C


def show_loading_screen():
    """Show initialization screen, verify OS compatibility, and prompt for missing packages."""
    core.menu_header("System Initialization")

    core.step("Detecting operating system compatibility...")
    status, os_name = system.check_os_compatibility()

    if status == "supported":
        print(f"  {C.GREEN}[✔] Compatible OS: {os_name}{C.RESET}")
    elif status == "ubuntu" and system.is_ubuntu_lts(os_name):
        print(f"  {C.GREEN}[✔] Compatible OS: {os_name}{C.RESET}")
        if system.has_desktop():
            core.warn("A desktop environment is installed. This program is meant for Ubuntu Server.")
    elif status == "ubuntu":
        core.warn(f"{os_name} is not a supported server release. Use Ubuntu Server 22.04, 24.04 or 26.04 LTS.")
        if not core.prompt_confirm("Do you want to proceed anyway?", default="no"):
            _shutdown()
    elif status == "uncertain":
        print(f"  {C.YELLOW}[~] Supported (uncertain): {os_name}{C.RESET}")
        print(f"\n  {C.YELLOW}[!] This OS may work but has not been fully tested.{C.RESET}")
        print("      Some features may behave differently on this release.\n")
        if not core.prompt_confirm("Do you want to proceed anyway?", default="yes"):
            _shutdown()
    else:
        core.err(f"Unsupported OS: {os_name}")
        core.warn("This program supports Debian 11-13 and Ubuntu Server LTS.\n      Running it on this OS is likely to cause configuration failures.\n")
        if not core.prompt_confirm("Do you want to proceed anyway?", default="no"):
            _shutdown()

    print()
    core.step("Checking core package dependencies...")

    missing = system.ensure_dependencies(auto_install=False)

    dependencies = {
        "apache2": "Web Server (Apache2)",
        "bind9": "DNS Server (BIND9)",
        "ifupdown": "Network Manager (ifupdown)"
    }

    for pkg, label in dependencies.items():
        if pkg not in system.required_packages():
            continue
        if pkg not in missing:
            core.ok(f"{label}: Installed")
        else:
            core.warn(f"{label}: Not Found")

    if missing:
        print(f"\n  {C.YELLOW}[!] The following core dependencies are missing: {', '.join(missing)}{C.RESET}")
        if core.prompt_confirm("Would you like to install them now?", default="yes"):
            system.ensure_dependencies(auto_install=True)
        else:
            core.warn("Proceeding without installing missing packages. Note that some features will be unavailable.")

    print()
    input("  Initialization complete. Press Enter to launch the main menu...")

def ensure_ufw():
    """Ensure UFW is installed."""
    if not core.is_installed("ufw"):
        core.info("Installing UFW...")
        core.run_live(["apt-get", "install", "-y", "ufw"])

def manage_firewall_menu():
    ensure_ufw()
    while True:
        core.menu_header("Manage Firewall (UFW)")
        print("1. Enable Firewall")
        print("2. Disable Firewall")
        print("3. Allow a Port")
        print("4. Deny/Delete a Port")
        print("5. Firewall Status")
        print("0. Back")

        choice = input("  \nChoice: ").strip()

        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue

        if choice == "1":
            core.warn("Enabling UFW may drop your current SSH connection if port 22 is not allowed.")
            allow_ssh = core.prompt_confirm("Allow port 22 (SSH) first?", "yes")
            if allow_ssh:
                core.run(["ufw", "allow", "22/tcp"])
                core.ok("Port 22 (SSH) allowed.")
            else:
                verify = input(f"  {C.RED}You chose NOT to allow SSH. Type 'port22' to confirm you want to block SSH:{C.RESET} ").strip()
                if verify != "port22":
                    core.err("Verification failed. Aborting UFW enable.")
                    continue
            r = core.run_live(["ufw", "--force", "enable"])
            core.ok("Firewall enabled.") if r[0] == 0 else core.err("Failed to enable firewall.")
        elif choice == "2":
            r = core.run_live(["ufw", "disable"])
            core.ok("Firewall disabled.") if r[0] == 0 else core.err("Failed to disable firewall.")
        elif choice == "3":
            port = input("  Enter port to allow (e.g., 80, 443, 80/tcp): ").strip()
            if port:
                r = core.run_live(["ufw", "allow", port])
                core.ok(f"Allowed port {port}.") if r[0] == 0 else core.err(f"Failed to allow port {port}.")
        elif choice == "4":
            port = input("  Enter port to deny/delete (e.g., 80, 443, 80/tcp): ").strip()
            if port:
                if port.startswith("22") or port.lower() == "ssh":
                    verify = input(f"  {C.RED}You are attempting to block SSH. Type 'port22' to confirm:{C.RESET} ").strip()
                    if verify != "port22":
                        core.err("Verification failed. Aborting.")
                        continue
                r = core.run_live(["ufw", "delete", "allow", port])
                if r[0] != 0:
                    r = core.run_live(["ufw", "deny", port])
                core.ok(f"Denied/deleted port {port}.") if r[0] == 0 else core.err(f"Failed to deny port {port}.")
        elif choice == "5":
            print()
            core.run_live(["ufw", "status", "verbose"])
            print()
        elif choice == "0":
            break
        else:
            core.warn("Invalid choice.")
            continue

        if choice in ("1", "2", "3", "4"):
            if core.prompt_confirm("Reload UFW to apply changes?", "yes"):
                r_reload = core.run_live(["ufw", "reload"])
                core.ok("UFW reloaded.") if r_reload[0] == 0 else core.err("Failed to reload UFW.")

def manage_server_menu():
    while True:
        core.menu_header("Manage Server")
        print("1. Manage Server IP")
        print("2. Manage Server Services")
        print("3. Manage Firewall (UFW)")
        print("0. Back")

        choice = input("  \nChoice: ").strip()

        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue

        if choice == "1":
            network.manage_server_ip()
        elif choice == "2":
            system.service_control_menu()
        elif choice == "3":
            manage_firewall_menu()
        elif choice == "0":
            break
        else:
            core.warn("Invalid choice.")


#  Main menu helpers

def get_os_version():
    """Return the pretty OS name from /etc/os-release."""
    try:
        with open("/etc/os-release") as f:
            for line in f:
                if line.startswith("PRETTY_NAME="):
                    return line.split("=")[1].strip().strip('"')
    except Exception:
        pass
    return "Unknown OS"


def show_help():
    """Print a concise reference for every top-level menu item."""
    print()
    ui.ui_box(["1  Make Site: Apache/Nginx sites, LAMP, LEMP, WordPress",
            "2  Manage MariaDB: databases, users, backup, restore",
            "3  Make services: mail, FTP, phpMyAdmin, Samba",
            "4  Manage Server: IP address, services, firewall",
            "5  Reload all related services",
            "6  This help (h or ?)",
            "7  Docker containers",
            "8  Backups, manual and scheduled (b)",
            "9  App Store (a)",
            "10 Server care: security, alerts, swap (s)",
            "11 Settings (c)",
            "0  Exit (q)",
            "Type any word to search, or / to list everything",
            "",
            "Run with --dry-run to preview commands."], "Help")
    input("  Press Enter to return to the main menu...")


MENU_ALIASES = {"q": "0", "h": "6", "?": "6", "b": "8", "a": "9", "s": "10", "c": "11", "m": "12", "n": "13"}


def show_dashboard():
    """Usage bars and service states."""
    states = core.service_statuses(["apache2", "nginx", "bind9", "mariadb"])
    dots = "  ".join(f"{C.GREEN if st == 'running' else C.RED}●{C.RESET} {n}"
                     for n, st in states.items())
    disk = shutil.disk_usage("/")
    print()
    if core.DRY_RUN:
        core.warn("DRY-RUN MODE: no commands will be executed")
    ui.ui_box([f"CPU   {ui.usage_bar(metrics.get_cpu_usage()['percent'])}",
            f"RAM   {ui.usage_bar(metrics.get_ram_usage()['percent'])}",
            f"Disk  {ui.usage_bar(100 * disk.used / disk.total)}",
            dots,
            f"{C.DIM}{get_os_version()}  ·  up {metrics.get_system_uptime()['formatted']}{C.RESET}"],
           "Server Manager")


def display_main_menu() -> str:
    """Render the dashboard and menu; return the choice with shortcuts resolved."""
    if prefs.current["clear"]:
        print("\033[2J\033[H", end="")
    show_dashboard()
    ui.ui_box(["1  Make Site            5  Reload all services",
            "2  Manage MariaDB       6  Help             (h)",
            "3  Make services        7  Docker",
            "4  Manage Server        8  Backups          (b)",
            "9  App Store   (a)    10 Server care  (s)",
            "11 Settings    (c)    12 Minecraft   (m)",
            "13 Storage, NAS  (n)    0  Exit         (q)",
            "",
            f"{C.DIM}Type a word to search, such as ssl or backup{C.RESET}"], "Menu")
    choice = input("  Choice: ").strip().lower()
    return MENU_ALIASES.get(choice, choice)


def _shutdown():
    """Centralised graceful shutdown — add cleanup tasks here as needed."""
    print(f"\n  {C.CYAN}Goodbye!{C.RESET}")
    sys.exit(0)


#  Server Telemetry Helpers

_last_cpu_sample = None
