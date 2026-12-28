from __future__ import annotations

from . import dryrun

from . import storage

from . import minecraft

from . import dkim

from . import prefs

from . import apps
from . import care

from . import constants

from . import certs

from . import auth

import getpass

import os
import sys

from . import backups
from . import core
from . import docker
from . import mariadb
from . import menus
from . import netaccess
from . import safety
from . import services
from . import system
from . import terms
from . import ui
from . import wordpress
from .constants import C


#  Entry point

COMMANDS = ("snapshot", "audit", "doctor", "safe-mode", "passwd", "cert", "backup", "app", "security", "health", "status", "minecraft", "dkim", "storage", "share", "nfs")


def run_command(args: list) -> int:
    """passwd, cert and backup. Returns the exit status."""
    command, rest = args[0], [a for a in args[1:] if a != "--dry-run"]
    if command == "dkim" and len(rest) == 1:
        return 0 if dkim.setup_dkim(rest[0]) else 1
    if command == "minecraft":
        if rest in ([], ["list"]):
            print("\n".join(minecraft.servers()))
            return 0
        if len(rest) == 2 and rest[0] in ("start", "stop", "restart"):
            return 0 if minecraft.power(rest[1], rest[0]) else 1
        if len(rest) >= 3 and rest[0] == "command":
            return 0 if minecraft.command(rest[1], " ".join(rest[2:])) else 1
        if len(rest) >= 2 and rest[0] == "create":
            options = dict(a[2:].split("=", 1) for a in rest[2:] if a.startswith("--") and "=" in a)
            try:
                made = minecraft.create(
                    rest[1], "--accept-eula" in rest, int(options.get("port", 25565)),
                    int(options.get("memory", 2)), options.get("type", "PAPER"),
                    options.get("version", "LATEST"))
            except ValueError:
                print("Port and memory must be numbers.")
                return 2
            return 0 if made else 1
        print("Usage: minecraft list | create NAME --accept-eula | start|stop|restart NAME | command NAME TEXT")
        return 2
    if command == "dkim":
        print("Usage: dkim DOMAIN")
        return 2
    if command == "storage":
        return 0 if storage.show_disks() else 1
    if command == "share":
        if rest in ([], ["list"]):
            print("\n".join(storage.shares()))
            return 0
        if len(rest) == 2 and rest[0] == "remove":
            return 0 if storage.remove_share(rest[1]) else 1
        if len(rest) >= 3 and rest[0] == "add":
            password = getpass.getpass("  Password for the share user: ")
            return 0 if storage.add_share(rest[1], rest[2], password, "--timemachine" in rest) else 1
        print("Usage: share list | add NAME USER [--timemachine] | remove NAME")
        return 2
    if command == "nfs":
        if len(rest) == 3 and rest[0] == "add":
            return 0 if storage.add_export(rest[1], rest[2]) else 1
        if len(rest) == 2 and rest[0] == "remove":
            return 0 if storage.remove_export(rest[1]) else 1
        print("Usage: nfs add NAME NETWORK | remove NAME")
        return 2
    if command == "status":
        menus.show_dashboard()
        return 0
    if command == "security":
        findings = care.security_report()
        for passed, finding in findings:
            (core.ok if passed else core.warn)(finding)
        return 0 if all(passed for passed, _ in findings) else 1
    if command == "health":
        return care.check_health(alert="--alert" in rest)
    if command == "app":
        actions = {"install": apps.install_app, "update": apps.update_app,
                   "remove": apps.remove_app, "backup": apps.backup_app}
        if rest == ["list"]:
            for name, (about, _, _) in apps.APPS.items():
                print(f"{name:12} {about}{'  [installed]' if name in apps.installed_apps() else ''}")
            return 0
        if len(rest) == 2 and rest[0] in actions:
            return 0 if actions[rest[0]](rest[1]) else 1
        print("Usage: app list  |  app install|update|remove|backup NAME")
        return 2
    if command == "passwd":
        return set_password(remove=rest == ["--remove"])
    if command == "cert":
        if rest == ["renew"]:
            return 0 if certs.renew_certificates() else 1
        apache = "--apache" in rest
        rest = [a for a in rest if a != "--apache"]
        if len(rest) == 2:
            return 0 if certs.issue_certificate(*rest, "apache" if apache else "nginx") else 1
        print("Usage: cert DOMAIN EMAIL [--apache]  |  cert renew")
        return 2
    if not rest:
        return 0 if backups.run_backup() else 1
    if rest == ["list"]:
        for name in backups.list_backups():
            print(name)
        return 0
    if len(rest) == 2 and rest[0] == "restore":
        return 0 if backups.extract_backup(rest[1]) else 1
    print("Usage: backup  |  backup list  |  backup restore NAME")
    return 2


def set_password(remove: bool = False) -> int:
    if remove:
        config = auth._load_auth_config()
        config.pop("admin", None)
        if not core.DRY_RUN:
            auth._save_auth_config(config)
        core.ok("Web UI password removed.")
        return 0
    first = getpass.getpass("  New web UI password (user 'admin'): ")
    if len(first) < 8 or first != getpass.getpass("  Repeat it: "):
        core.err("Passwords must match and have at least 8 characters.")
        return 1
    if not core.DRY_RUN:
        auth.auth_reset(first)
    core.ok("Password set. Restart the web UI if it is running.")
    return 0


def main():

    if sys.argv[1:2] == ["terms"]:          # reading them needs no agreement
        print(terms.TERMS_TEXT)
        return

    if sys.argv[1:2] in (["version"], ["--version"]):
        print(f"Zervermanager {constants.SCRIPT_VERSION}")
        return

    # CLI flags (parsed before root check so --help-style works too)
    if "--dry-run" in sys.argv:
        core.DRY_RUN = True
        core.warn("DRY-RUN mode active — no commands will be executed.")
        sys.argv = [a for a in sys.argv if a != "--dry-run"]
    if "--no-color" in sys.argv:
        os.environ["NO_COLOR"] = "1"
        sys.argv = [a for a in sys.argv if a != "--no-color"]
    if core.DRY_RUN:
        dryrun.install()
    prefs.load()

    is_root = hasattr(os, "geteuid") and os.geteuid() == 0

    # Started by the systemd timer: no prompts. It was set up by someone who had agreed.
    if "--scheduled-backup" in sys.argv:
        sys.exit(0 if is_root and terms._terms_record() and backups.run_backup() else 1)

    if is_root and sys.argv[1:] == ["health", "--alert"] and terms._terms_record():
        sys.exit(care.check_health(alert=True))

    if is_root:                      # non-root users are turned away below
        if core.SHOW_SPLASH and len(sys.argv) == 1:
            ui.show_splash()
        terms.require_terms()

    elif any(a in COMMANDS for a in sys.argv[1:2]):
        print("This script must be run as root on Linux. Use sudo.")
        sys.exit(1)

    if len(sys.argv) >= 2 and sys.argv[1] in ("passwd", "cert", "backup", "app", "security", "health", "status", "minecraft", "dkim", "storage", "share", "nfs"):
        sys.exit(run_command(sys.argv[1:]))

    # snapshot CLI
    if len(sys.argv) >= 2 and sys.argv[1] == "snapshot":
        sub = sys.argv[2] if len(sys.argv) > 2 else "list"
        if sub == "list": safety.cli_snapshot_list()
        elif sub == "create": safety.cli_snapshot_create(" ".join(sys.argv[3:]))
        elif sub == "diff" and len(sys.argv) > 3: safety.cli_snapshot_diff(sys.argv[3])
        elif sub == "restore" and len(sys.argv) > 3:
            dry = core.DRY_RUN
            safety.cli_snapshot_restore(sys.argv[3], dry_run=dry)
        sys.exit(0)

    # audit CLI
    if len(sys.argv) >= 2 and sys.argv[1] == "audit":
        n = int(sys.argv[3]) if len(sys.argv) > 3 else 50
        safety.cli_audit_tail(n)
        sys.exit(0)

    # doctor CLI
    if len(sys.argv) >= 2 and sys.argv[1] == "doctor":
        fix = "--fix" in sys.argv
        only_arg = [a for a in sys.argv[2:] if not a.startswith("-")]
        safety.cli_doctor(only_arg or None, fix=fix)
        sys.exit(0)

    # safe-mode CLI
    if len(sys.argv) >= 3 and sys.argv[1] == "safe-mode":
        if sys.argv[2] == "on": safety.safe_mode_on(); print("  Safe mode ON.")
        else: safety.safe_mode_off(); print("  Safe mode OFF.")
        sys.exit(0)

    if not hasattr(os, "geteuid") or os.geteuid() != 0:
        print("This script must be run as root on Linux. Use sudo.")
        sys.exit(1)

    # Ensure full system PATH so dpkg/apt/systemctl can find sbin tools
    sbin_paths = ["/usr/local/sbin", "/usr/local/bin", "/usr/sbin", "/usr/bin", "/sbin", "/bin"]
    current_path = os.environ.get("PATH", "")
    for p in sbin_paths:
        if p not in current_path.split(":"):
            current_path = p + ":" + current_path
    os.environ["PATH"] = current_path

    os.environ["DEBIAN_FRONTEND"] = "noninteractive"

    if core.SHOW_SPLASH and len(sys.argv) > 1:
        ui.show_splash()

    menus.show_loading_screen()

    ui_choice = {"web": "1", "cli": "2"}.get(prefs.current["start"])
    if not ui_choice:
        print("\n  " + C.BOLD + "How would you like to use Zervermanager?" + C.RESET)
        print("  1. Web Configuration UI (Recommended)")
        print("  2. Command Line Interface (CLI)")
        while True:
            ui_choice = input("  Choice [1]: ").strip() or "1"
            if ui_choice in ("1", "2"):
                break
            core.warn("Please enter 1 or 2.")

    if ui_choice == "1":
        netaccess.start_web_ui()
        return

    while True:
        choice = menus.display_main_menu()

        if core.EASTER_EGG_ENABLED and choice == "0831":
            ui.show_mai_easter_egg()
            continue

        if not choice.isdigit():
            if choice:                  # words search the menus; Enter just redraws
                prefs.run_search(choice)
            continue

        if choice == "1":
            wordpress.make_site_menu()
        elif choice == "2":
            mariadb.mariadb_menu()
        elif choice == "3":
            services.make_services_menu()
        elif choice == "4":
            menus.manage_server_menu()
        elif choice == "5":
            system.reload_all_services()
        elif choice == "6":
            menus.show_help()
        elif choice == "7":
            docker.docker_menu()
        elif choice == "8":
            backups.backup_menu()
        elif choice == "9":
            apps.apps_menu()
        elif choice == "10":
            care.care_menu()
        elif choice == "11":
            prefs.settings_menu()
        elif choice == "12":
            minecraft.minecraft_menu()
        elif choice == "13":
            storage.storage_menu()
        elif choice == "0":
            menus._shutdown()
        else:
            core.warn("Invalid choice.")


def entry():
    """Run main() with friendly handling of Ctrl+C and crashes."""
    try:
        main()
    except KeyboardInterrupt:
        print("\n  [!] Exiting gracefully...")
        sys.exit(0)
    except EOFError:                # input closed, for example a dropped SSH session
        print()
        sys.exit(0)
    except Exception as e:
        import traceback
        core.err(f"An unexpected error occurred: {e}")
        traceback.print_exc()
        sys.exit(1)
