from __future__ import annotations

import os
import subprocess

from . import apache
from . import core
from . import mail
from .constants import C


#  FTP Server (vsftpd)

def setup_ftp_server():
    core.menu_header("FTP Server Setup (vsftpd)")
    core.info("Installing vsftpd...")
    rc, stderr = core.run_live(["apt-get", "install", "-y", "vsftpd"])
    if rc != 0:
        core.err(f"Failed to install vsftpd: {stderr.strip()}")
        return

    config = """\
listen=YES
listen_ipv6=NO
anonymous_enable=NO
local_enable=YES
write_enable=YES
local_umask=022
dirmessage_enable=YES
use_localtime=YES
xferlog_enable=YES
connect_from_port_20=YES
chroot_local_user=YES
allow_writeable_chroot=YES
secure_chroot_dir=/var/run/vsftpd/empty
pam_service_name=vsftpd
rsa_cert_file=/etc/ssl/certs/ssl-cert-snakeoil.pem
rsa_private_key_file=/etc/ssl/private/ssl-cert-snakeoil.key
ssl_enable=NO
"""
    if not core.safe_write("/etc/vsftpd.conf", config):
        return

    r = core.run(["systemctl", "restart", "vsftpd"])
    if r.returncode == 0:
        core.ok("vsftpd installed and started.")
    else:
        core.err("vsftpd failed to start.")

    r2 = core.run(["systemctl", "enable", "vsftpd"])
    core.ok("vsftpd enabled on boot.") if r2.returncode == 0 else core.err(r2.stderr.strip())

    print()
    print(f"  {C.BOLD}FTP is ready.{C.RESET}")
    print("  Use any system user to connect via FTP.")
    print("  Config: /etc/vsftpd.conf")
    input("\n  Press Enter to continue...")


def delete_ftp_server():
    core.menu_header("Remove FTP Server (vsftpd)")
    if not core.prompt_confirm("Remove vsftpd and its configuration?", "no"):
        return
    core.run_live(["systemctl", "stop", "vsftpd"])
    rc, _ = core.run_live(["apt-get", "purge", "-y", "vsftpd"])
    core.ok("vsftpd removed.") if rc == 0 else core.err("Failed to remove vsftpd.")
    core.run(["rm", "-f", "/etc/vsftpd.conf"])
    input("\n  Press Enter to continue...")


def ftp_server_menu():
    while True:
        core.menu_header("FTP Server Manager (vsftpd)")
        status = core.service_status("vsftpd")
        print(f"  vsftpd: {status}")
        core.menu_separator()
        print("1. Install / Setup FTP Server")
        print("2. Remove FTP Server")
        print("0. Back")

        choice = input("  \nChoice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue

        if choice == "1":
            setup_ftp_server()
        elif choice == "2":
            delete_ftp_server()
        elif choice == "0":
            break
        else:
            core.warn("Invalid choice.")


#  phpMyAdmin

def setup_phpmyadmin():
    core.menu_header("phpMyAdmin Setup")

    # Pre-seed debconf so it doesn't prompt
    debconf = (
        "phpmyadmin phpmyadmin/dbconfig-install boolean true\n"
        "phpmyadmin phpmyadmin/app-password-confirm password \n"
        "phpmyadmin phpmyadmin/mysql/admin-pass password \n"
        "phpmyadmin phpmyadmin/mysql/app-pass password \n"
        "phpmyadmin phpmyadmin/reconfigure-webserver multiselect apache2\n"
    )
    try:
        proc = subprocess.Popen(
            ["debconf-set-selections"],
            stdin=subprocess.PIPE, text=True
        )
        proc.communicate(input=debconf)
    except Exception as e:
        core.warn(f"debconf pre-seed failed (non-fatal): {e}")

    core.info("Installing phpMyAdmin...")
    rc, stderr = core.run_live(["apt-get", "install", "-y", "--no-install-recommends",
                           "phpmyadmin", "php-mbstring", "php-zip",
                           "php-gd", "php-json", "php-curl"])
    if rc != 0:
        core.err(f"Failed to install phpMyAdmin: {stderr.strip()}")
        return

    # Enable mbstring for apache if present
    core.run(["/usr/sbin/phpenmod", "mbstring"])
    core.run(["/usr/sbin/a2enconf", "phpmyadmin"])
    if os.path.isfile("/usr/sbin/nginx"):
        apache.configure_apache_ports()            # nginx owns :80 — keep Apache off it
    core.mark_reload("apache2")

    core.ok("phpMyAdmin installed successfully.")

    # Apache serves phpMyAdmin on :8080; without a route, nginx on :80 answers /phpmyadmin with 404
    on_port_80 = mail.expose_phpmyadmin_via_nginx()
    core.apply_reloads()

    ip = core.detect_server_ip() or "<your-server-ip>"
    print()
    if on_port_80:
        print(f"  {C.BOLD}Access via:{C.RESET}  http://{ip}/phpmyadmin")
        if mail.apache_on_backend_port():
            print(f"  {C.DIM}Direct (Apache): http://{ip}:8080/phpmyadmin{C.RESET}")
    else:
        port = 8080 if mail.apache_on_backend_port() else 80
        print(f"  {C.BOLD}Access via:{C.RESET}  http://{ip}:{port}/phpmyadmin")
    print("  Login with your MariaDB root or site database credentials.")
    input("\n  Press Enter to continue...")


def delete_phpmyadmin():
    core.menu_header("Remove phpMyAdmin")
    if not core.prompt_confirm("Remove phpMyAdmin completely?", "no"):
        return
    rc, _ = core.run_live(["apt-get", "purge", "-y", "phpmyadmin"])
    core.ok("phpMyAdmin removed.") if rc == 0 else core.err("Failed to remove phpMyAdmin.")
    mail.unexpose_phpmyadmin_nginx()
    core.mark_reload("apache2")
    core.apply_reloads()
    input("\n  Press Enter to continue...")


def phpmyadmin_menu():
    while True:
        core.menu_header("phpMyAdmin Manager")
        # quick check
        installed = core.is_installed("phpmyadmin")
        status_str = f"{C.GREEN}installed{C.RESET}" if installed else f"{C.RED}not installed{C.RESET}"
        print(f"  phpMyAdmin: {status_str}")
        core.menu_separator()
        print("1. Install / Setup phpMyAdmin")
        print("2. Remove phpMyAdmin")
        print("0. Back")

        choice = input("  \nChoice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue

        if choice == "1":
            setup_phpmyadmin()
        elif choice == "2":
            delete_phpmyadmin()
        elif choice == "0":
            break
        else:
            core.warn("Invalid choice.")


#  Samba Server

def setup_samba():
    core.menu_header("Samba Share Setup")

    core.info("Installing Samba...")
    rc, stderr = core.run_live(["apt-get", "install", "-y", "samba"])
    if rc != 0:
        core.err(f"Failed to install Samba: {stderr.strip()}")
        return

    share_name = input("  Share name (e.g. shared): ").strip() or "shared"
    share_path = input("  Path to share (e.g. /srv/samba/shared): ").strip() or f"/srv/samba/{share_name}"
    public     = core.prompt_confirm("Allow guest/public access (no password)?", "no")

    core.run(["mkdir", "-p", share_path])
    core.run(["chmod", "0775", share_path])

    guest_ok  = "yes" if public else "no"
    browsable = "yes"

    smb_block = f"""
[{share_name}]
   path = {share_path}
   browsable = {browsable}
   read only = no
   guest ok = {guest_ok}
   create mask = 0775
   directory mask = 0775
"""
    try:
        core.backup_config("/etc/samba/smb.conf")
        if core.DRY_RUN:
            core.step("[dry-run] Would append to /etc/samba/smb.conf")
        else:
            with open("/etc/samba/smb.conf", "a") as f:
                f.write(smb_block)
        core.ok(f"Share '{share_name}' added to /etc/samba/smb.conf")
    except Exception as e:
        core.err(f"Could not write to smb.conf: {e}")
        return

    r = core.run(["systemctl", "restart", "smbd"])
    core.ok("Samba started.") if r.returncode == 0 else core.err("Samba failed to start.")
    core.run(["systemctl", "enable", "smbd"])

    print()
    print(f"  {C.BOLD}Samba share ready:{C.RESET}  \\\\<server-ip>\\{share_name}")
    if not public:
        print("  Add Samba users with:  smbpasswd -a <username>")
    input("\n  Press Enter to continue...")


def delete_samba():
    core.menu_header("Remove Samba")
    if not core.prompt_confirm("Remove Samba and its configuration?", "no"):
        return
    core.run_live(["systemctl", "stop", "smbd"])
    rc, _ = core.run_live(["apt-get", "purge", "-y", "samba", "samba-common"])
    core.ok("Samba removed.") if rc == 0 else core.err("Failed to remove Samba.")
    input("\n  Press Enter to continue...")


def samba_menu():
    while True:
        core.menu_header("Samba Server Manager")
        status = core.service_status("smbd")
        print(f"  smbd: {status}")
        core.menu_separator()
        print("1. Add a Samba Share")
        print("2. Remove Samba")
        print("0. Back")

        choice = input("  \nChoice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue

        if choice == "1":
            setup_samba()
        elif choice == "2":
            delete_samba()
        elif choice == "0":
            break
        else:
            core.warn("Invalid choice.")


#  Make Services menu

def make_services_menu():
    while True:
        core.menu_header("Make Services")
        print("1. Mail Server")
        print("2. FTP Server (vsftpd)")
        print("3. phpMyAdmin")
        print("4. Samba Share")
        print("0. Back")

        choice = input("  \nChoice: ").strip()

        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue

        if choice == "1":
            mail.mail_server_menu()
        elif choice == "2":
            ftp_server_menu()
        elif choice == "3":
            phpmyadmin_menu()
        elif choice == "4":
            samba_menu()
        elif choice == "0":
            break
        else:
            core.warn("Invalid choice.")
