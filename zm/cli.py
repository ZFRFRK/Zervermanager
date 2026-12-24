from __future__ import annotations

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

def main():

    # CLI flags (parsed before root check so --help-style works too)
    if "--dry-run" in sys.argv:
        core.DRY_RUN = True
        core.warn("DRY-RUN mode active — no commands will be executed.")

    is_root = hasattr(os, "geteuid") and os.geteuid() == 0

    # Started by the systemd timer: no prompts. It was set up by someone who had agreed.
    if "--scheduled-backup" in sys.argv:
        sys.exit(0 if is_root and terms._terms_record() and backups.run_backup() else 1)

    if is_root:                      # non-root users are turned away below
        if core.SHOW_SPLASH and len(sys.argv) == 1:
            ui.show_splash()
        terms.require_terms()

    elif any(a in ("snapshot", "audit", "doctor", "safe-mode") for a in sys.argv[1:2]):
        print("This script must be run as root on Linux. Use sudo.")
        sys.exit(1)

    # snapshot CLI
    if len(sys.argv) >= 2 and sys.argv[1] == "snapshot":
        sub = sys.argv[2] if len(sys.argv) > 2 else "list"
        if sub == "list": safety.cli_snapshot_list()
        elif sub == "create": safety.cli_snapshot_create(" ".join(sys.argv[3:]))
        elif sub == "diff" and len(sys.argv) > 3: safety.cli_snapshot_diff(sys.argv[3])
        elif sub == "restore" and len(sys.argv) > 3:
            dry = "--dry-run" in sys.argv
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
            core.warn("Please enter a number.")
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
    except Exception as e:
        import traceback
        core.err(f"An unexpected error occurred: {e}")
        traceback.print_exc()
        sys.exit(1)
