from __future__ import annotations

import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from . import apache
from . import core
from . import dns as dns_mod
from . import mariadb
from . import nginx
from . import sitemeta
from .constants import C


#  Pickers (numbered list selection)

def pick_sites(show_enabled=True, show_disabled=True, type_filter=None):
    """Show numbered list of Apache sites. Returns list of selected domains.
    type_filter: None = all, 'lamp' = LAMP only, 'static' = static only
    """
    sites = []

    for file in sorted(os.listdir(core.APACHE_SITES_AVAILABLE)):
        if not file.endswith(".conf"):
            continue

        enabled = os.path.exists(
            f"/etc/apache2/sites-enabled/{file}"
        )

        if enabled and not show_enabled:
            continue

        if not enabled and not show_disabled:
            continue

        domain = file[:-5]

        if type_filter:
            meta = sitemeta.get_site_meta(domain)
            site_type = meta.get("type") if meta else None
            if site_type != type_filter:
                continue

        sites.append((domain, enabled))

    if not sites:
        core.warn("No sites found.")
        return []

    print()

    for i, (domain, enabled) in enumerate(sites, 1):
        status = (
            f"{C.GREEN}enabled{C.RESET}"
            if enabled
            else f"{C.DIM}disabled{C.RESET}"
        )
        type_lbl = sitemeta.site_type_label(domain)
        print(f"  {C.BOLD}{i}.{C.RESET} {domain} [{status}] {type_lbl}")

    print()

    raw = input(
        "  Select (e.g. 1, 1-3, 1,2,3 or all): "
    ).strip().lower()

    if not raw:
        return []

    if raw == "all":
        return [d for d, _ in sites]

    selected = []

    for part in raw.split(","):
        try:
            idx = int(part.strip()) - 1

            if 0 <= idx < len(sites):
                selected.append(sites[idx][0])
            else:
                core.warn(f"No item {part.strip()}.")
        except ValueError:
            core.warn(f"Invalid input: {part.strip()}")

    return selected


def pick_zones():
    """Show numbered list of BIND9 zones. Returns list of selected zone names."""
    if not os.path.isfile(core.NAMED_CONF_LOCAL):
        core.err("named.conf.local not found.")
        return []

    with open(core.NAMED_CONF_LOCAL) as f:
        content = f.read()

    zones = re.findall(r'zone "([^"]+)"', content)

    if not zones:
        core.warn("No zones found.")
        return []

    print()

    for i, zone in enumerate(zones, 1):
        tag = (
            f" {C.DIM}(reverse){C.RESET}"
            if zone.endswith(".in-addr.arpa")
            else ""
        )
        print(f"  {C.BOLD}{i}.{C.RESET} {zone}{tag}")

    print()

    raw = input(
        "  Select (e.g. 1, 1-3, 1,2,3 or all): "
    ).strip().lower()

    if not raw:
        return []

    if raw == "all":
        return list(zones)

    selected = []

    for part in raw.split(","):
        try:
            idx = int(part.strip()) - 1

            if 0 <= idx < len(zones):
                selected.append(zones[idx])
            else:
                core.warn(f"No item {part.strip()}.")
        except ValueError:
            core.warn(f"Invalid input: {part.strip()}")

    return selected


#  MX / zone-file helpers

def pick_zones_forward():
    """Numbered picker — forward zones only (no in-addr.arpa)."""
    if not os.path.isfile(core.NAMED_CONF_LOCAL):
        core.err("named.conf.local not found.")
        return []

    with open(core.NAMED_CONF_LOCAL) as f:
        content = f.read()

    zones = [
        z for z in re.findall(r'zone "([^"]+)"', content)
        if not z.endswith(".in-addr.arpa")
    ]

    if not zones:
        core.warn("No forward zones found.")
        return []

    print()

    for i, zone in enumerate(zones, 1):
        print(f"  {C.BOLD}{i}.{C.RESET} {zone}")

    print()

    raw = input(
        "  Select (e.g. 1, 1-3, 1,2,3 or all): "
    ).strip().lower()

    if not raw:
        return []

    if raw == "all":
        return list(zones)

    selected = []

    for part in raw.split(","):
        try:
            idx = int(part.strip()) - 1
            if 0 <= idx < len(zones):
                selected.append(zones[idx])
            else:
                core.warn(f"No item {part.strip()}.")
        except ValueError:
            core.warn(f"Invalid input: {part.strip()}")

    return selected


def get_zone_file(domain):
    """Return the zone file path for a domain from named.conf.local."""
    with open(core.NAMED_CONF_LOCAL) as f:
        content = f.read()

    match = re.search(
        rf'zone "{re.escape(domain)}"\s*\{{[^}}]*file\s*"([^"]+)"',
        content,
        re.DOTALL
    )

    return match.group(1) if match else None


def update_serial(content):
    """Increment the serial number in a zone file content string."""
    today = datetime.now().strftime("%Y%m%d")

    def replacer(m):
        old = m.group(1)
        nn  = int(old[8:]) + 1 if old[:8] == today else 1
        return m.group(0).replace(old, f"{today}{nn:02d}")

    return re.sub(r"(\d{10})\s*;\s*Serial", replacer, content)


def add_mx_record():
    core.menu_header("Add MX Record")

    zones = pick_zones_forward()

    if not zones:
        return

    for domain in zones:
        zonefile = get_zone_file(domain)

        if not zonefile or not os.path.isfile(zonefile):
            core.err(f"Zone file not found for {domain}.")
            continue

        priority  = input(f"  [{domain}] MX priority [10]: ").strip() or "10"
        mail_host = input(
            f"  [{domain}] Mail server hostname [mail.{domain}]: "
        ).strip() or f"mail.{domain}"
        mail_ip   = input(
            f"  [{domain}] Mail server IP (blank = no A record): "
        ).strip()

        with open(zonefile) as f:
            content = f.read()

        content = update_serial(content)

        fqdn = mail_host if mail_host.endswith(".") else f"{mail_host}."
        content += f"\n@      IN  MX  {priority}  {fqdn}\n"

        if mail_ip:
            sub = mail_host.split(".")[0]
            content += f"{sub}    IN  A   {mail_ip}\n"

        core.backup_config(zonefile)
        core.write_file(zonefile, content)

        ok_z, msg_z = dns_mod.validate_zone(domain, zonefile)

        if not ok_z:
            core.err(msg_z)
            continue

        core.ok(f"MX record added to {domain}.")

    ok_b, msg_b = dns_mod.validate_bind9()

    if not ok_b:
        core.err(msg_b)
        return

    dns_mod.reload_bind9()
    core.apply_reloads()


def remove_mx_record():
    core.menu_header("Remove MX Record")

    zones = pick_zones_forward()

    if not zones:
        return

    for domain in zones:
        zonefile = get_zone_file(domain)

        if not zonefile or not os.path.isfile(zonefile):
            core.err(f"Zone file not found for {domain}.")
            continue

        with open(zonefile) as f:
            lines = f.readlines()

        mx_idx = [
            i for i, l in enumerate(lines)
            if "MX" in l.upper() and not l.strip().startswith(";")
        ]

        if not mx_idx:
            core.warn(f"No MX records in {domain}.")
            continue

        print(f"\n  MX records for {C.BOLD}{domain}{C.RESET}:")

        for n, i in enumerate(mx_idx, 1):
            print(f"  {C.BOLD}{n}.{C.RESET} {lines[i].strip()}")

        print()

        raw = input(
            "  Remove (e.g. 1, 1-3, 1,2,3 or all): "
        ).strip().lower()

        if not raw:
            continue

        if raw == "all":
            to_remove = set(mx_idx)
        else:
            to_remove = set()
            for part in raw.split(","):
                try:
                    idx = int(part.strip()) - 1
                    if 0 <= idx < len(mx_idx):
                        to_remove.add(mx_idx[idx])
                    else:
                        core.warn(f"No item {part.strip()}.")
                except ValueError:
                    core.warn(f"Invalid input: {part.strip()}")

        new_content = update_serial(
            "".join(l for i, l in enumerate(lines) if i not in to_remove)
        )

        core.backup_config(zonefile)
        core.write_file(zonefile, new_content)

        ok_z, msg_z = dns_mod.validate_zone(domain, zonefile)

        if not ok_z:
            core.err(msg_z)
            continue

        core.ok(f"MX record(s) removed from {domain}.")

    ok_b, msg_b = dns_mod.validate_bind9()

    if not ok_b:
        core.err(msg_b)
        return

    dns_mod.reload_bind9()
    core.apply_reloads()


def list_mx_records():
    core.menu_header("List MX Records")

    zones = pick_zones_forward()

    if not zones:
        return

    for domain in zones:
        zonefile = get_zone_file(domain)

        print(f"\n  {C.BOLD}{domain}{C.RESET}")

        if not zonefile or not os.path.isfile(zonefile):
            core.err("  Zone file not found.")
            continue

        with open(zonefile) as f:
            lines = f.readlines()

        mx_lines = [
            l.strip() for l in lines
            if "MX" in l.upper() and not l.strip().startswith(";")
        ]

        if mx_lines:
            for line in mx_lines:
                print(f"    {line}")
        else:
            print(f"    {C.DIM}No MX records{C.RESET}")

    print()


#  Custom site content helper

def copy_existing_site_files(source, destination, clear_dest=True):
    """Copy contents from source directory to destination.
    If clear_dest is True, deletes existing files in destination before copying.
    Returns True on success, False on failure.
    """
    if not os.path.isdir(source):
        core.err(f"Source directory does not exist: {source}")
        return False

    try:
        if os.path.realpath(source) == os.path.realpath(destination):
            core.err("Source and destination are the same. Cannot copy.")
            return False

        if clear_dest and os.path.isfile(destination):
            for item in os.listdir(destination):
                p = os.path.join(destination, item)
                if os.path.isdir(p):
                    shutil.rmtree(p)
                else:
                    os.remove(p)

        for item in os.listdir(source):
            s = os.path.join(source, item)
            d = os.path.join(destination, item)
            if os.path.isdir(s):
                shutil.copytree(s, d, dirs_exist_ok=True)
            else:
                shutil.copy2(s, d)
        return True
    except Exception as e:
        core.err(f"Failed to copy site files: {e}")
        return False


def ask_for_custom_site_files(docroot):
    """Ask user if they want to copy existing site files.
    Returns True if custom files were copied or if files already exist in docroot, False otherwise.
    """
    if os.path.isdir(docroot) and any(os.scandir(docroot)):
        core.ok(f"Existing site files detected in {docroot}.")
        return True

    print()
    if not core.prompt_confirm(f"{C.BOLD}Use existing site files?{C.RESET}"):
        return False

    src = input("  Path to existing site files: ").strip()

    if not src:
        core.warn("No path provided, using default page.")
        return False

    if not os.path.isdir(src):
        core.err(f"Path does not exist or is not a directory: {src}")
        return False

    core.step(f"Copying files from {src} to {docroot}...")
    if copy_existing_site_files(src, docroot):
        core.ok("Site files copied.")
        return True
    core.warn("Failed to copy custom files. Default page will be used.")
    return False


def prompt_db_import(db_name, db_user, db_pass, docroot):
    print()
    if not core.prompt_confirm(f"{C.BOLD}Import an existing SQL database dump?{C.RESET}"):
        return

    while True:
        sql_file = input(f"  SQL file path (or just filename if in {docroot}): ").strip()
        if not sql_file:
            core.warn("Database import cancelled.")
            return

        if not os.path.isabs(sql_file) and not sql_file.startswith("./"):
            sql_file = os.path.join(docroot, sql_file)

        if not os.path.isfile(sql_file):
            core.err(f"File does not exist: {sql_file}")
            continue

        core.step(f"Importing {sql_file} into {db_name}...")
        print(f"  {C.DIM}(this may take a moment){C.RESET}", end=" ", flush=True)

        result = core.run(["mysql", "-u", db_user, f"-p{db_pass}", db_name, "-e", f"SOURCE {sql_file};"])

        if result.returncode != 0:
            print(f"{C.RED}✗{C.RESET}")
            core.err(f"Import error:\n{result.stderr}")
            return

        print(f"{C.GREEN}✓{C.RESET}")
        core.ok("Database imported successfully.")
        return


#  Full site creation (Apache + optional DNS)

def create_full_site():
    core.menu_header("Create Full Site (Apache + optional DNS)")

    if not nginx.ensure_nginx():
        return

    domain = core.ask_domain()
    if not domain:
        return

    # MODIFICATION: ask for DNS first
    dns_choice = input("  Create DNS zones for this site? (y/N): ").strip().lower()
    create_dns = (dns_choice == "y")

    ip = None
    if create_dns:
        ip = core.prompt_for_ip("Server IP")
        if not ip:
            core.err("IP address required for DNS.")
            return

    print("\nSSL options:")
    print("  1. HTTP only")
    print("  2. HTTPS (self-signed cert)")
    print("  3. HTTPS (existing cert)")

    ssl_choice = input("  \nChoice: ").strip()

    docroot = core.ask_docroot("Document root", default=f"/var/www/{domain}")

    print()

    # SSL setup
    cert = key = None

    if ssl_choice == "2":
        apache.ensure_modules()
        core.step("Generating self-signed certificate...")
        cert, key, ssl_err = apache.make_self_signed(domain)

        if ssl_err:
            core.err(f"SSL error: {ssl_err}")
            return

        core.ok("Certificate generated.")

    elif ssl_choice == "3":
        apache.ensure_modules()
        cert = input("  Certificate path: ").strip()
        key  = input("  Key path: ").strip()

        if not os.path.isfile(cert):
            core.err("Certificate not found.")
            return

        if not os.path.isfile(key):
            core.err("Key not found.")
            return

    # Document root
    core.step("Creating document root...")
    Path(docroot).mkdir(parents=True, exist_ok=True)

    # Custom site files?
    custom = ask_for_custom_site_files(docroot)
    if not custom:
        # No custom files — write the default placeholder index.html
        index = Path(docroot) / "index.html"
        if not index.exists():
            index.write_text(f"<html><body><h1>{domain}</h1></body></html>")

    # Apache vhost
    core.step("Writing Apache vhost config...")

    if ssl_choice in ("2", "3"):
        config = apache.https_vhost(domain, docroot, cert, key)
    else:
        config = apache.http_vhost(domain, docroot)

    vhost_path = apache.write_vhost(domain, config)

    core.step("Validating Apache config...")
    ok_a, msg_a = apache.validate_apache()

    if not ok_a:
        os.remove(vhost_path)
        core.err(f"Apache config error:\n{msg_a}")
        return

    apache.enable_site(domain)
    sitemeta.save_site_meta(domain, "static", docroot, dns=create_dns)
    apache.configure_apache_ports()
    core.ok("Apache vhost created.")
    apache.reload_apache()

    # Nginx proxy
    core.step("Configuring Nginx front-door proxy...")
    nginx_vhost = f"""server {{
    listen 80;
    server_name {domain} www.{domain};
    location / {{
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }}
}}"""
    nginx.write_nginx_vhost(domain, nginx_vhost)
    nginx.nginx_enable_site(domain)
    nginx.reload_nginx()
    core.ok("Nginx proxy configured.")

    # BIND9 zones (only if requested)
    if create_dns:
        rev_zone = dns_mod.reverse_zone_name(ip)
        fwd_file = f"{core.BIND_DIR}/db.{domain}"
        rev_file = dns_mod.reverse_zone_file(ip)

        if dns_mod.zone_exists(domain):
            core.warn(f"Forward zone {domain} already exists, skipping.")
        else:
            core.step("Writing forward zone...")
            dns_mod.write_forward_zone(domain, ip, fwd_file)

            ok_z, msg_z = dns_mod.validate_zone(domain, fwd_file)

            if not ok_z:
                os.remove(fwd_file)
                core.err(f"Zone error:\n{msg_z}")
                return

            dns_mod.add_zone_to_conf(domain, fwd_file)
            core.ok("Forward zone created.")

        if dns_mod.zone_exists(rev_zone):
            core.warn(f"Reverse zone {rev_zone} already exists, skipping.")
        else:
            core.step("Writing reverse zone...")
            dns_mod.write_reverse_zone(domain, ip, rev_file)

            ok_r, msg_r = dns_mod.validate_zone(rev_zone, rev_file)

            if not ok_r:
                os.remove(rev_file)
                dns_mod.remove_zone_from_conf(domain)
                core.err(f"Reverse zone error:\n{msg_r}")
                return

            dns_mod.add_zone_to_conf(rev_zone, rev_file)
            core.ok("Reverse zone created.")

        ok_b, msg_b = dns_mod.validate_bind9()

        if not ok_b:
            core.err(f"BIND9 error:\n{msg_b}")
            return

        dns_mod.reload_bind9()

    # Auto-reload
    core.apply_reloads()

    # Summary
    proto = "https" if ssl_choice in ("2", "3") else "http"
    print(f"\n{C.BOLD}{'─' * 35}{C.RESET}")
    print(f"  {C.BOLD}Site:{C.RESET}         {C.GREEN}{domain}{C.RESET}")
    print(f"  Docroot:      {docroot}")
    print(f"  Apache conf:  {vhost_path}")
    if create_dns:
        print(f"  Forward zone: {fwd_file}")
        print(f"  Reverse zone: {rev_file}")
    else:
        print(f"  DNS:          {C.DIM}not created{C.RESET}")

    if cert:
        print(f"  Certificate:  {cert}")

    print(f"  {C.BOLD}URL:{C.RESET}          {C.CYAN}{proto}://{domain}{C.RESET}")
    print(f"{C.BOLD}{'─' * 35}{C.RESET}")


#  Apache menu functions

def create_http_site():
    domain = core.ask_domain()
    docroot = core.ask_docroot("Document root", default=f"/var/www/{domain}")

    core.step("Creating document root...")
    apache.create_docroot(docroot, domain)

    # Custom site files?
    ask_for_custom_site_files(docroot)

    core.step("Writing vhost config...")
    path = apache.write_vhost(domain, apache.http_vhost(domain, docroot))

    ok_a, msg_a = apache.validate_apache()

    if not ok_a:
        os.remove(path)
        core.err(msg_a)
        return

    apache.enable_site(domain)
    apache.reload_apache()
    core.apply_reloads()

    core.ok(f"Site created: {domain}")
    core.info(f"Config: {path}")


def create_https_existing():
    apache.ensure_modules()

    domain = core.ask_domain()
    cert   = input("  Certificate path: ").strip()
    key    = input("  Key path: ").strip()

    if not os.path.isfile(cert):
        core.err("Certificate not found.")
        return

    if not os.path.isfile(key):
        core.err("Key not found.")
        return

    docroot = core.ask_docroot("Document root", default=f"/var/www/{domain}")

    apache.create_docroot(docroot, domain)
    ask_for_custom_site_files(docroot)

    path = apache.write_vhost(domain, apache.https_vhost(domain, docroot, cert, key))

    ok_a, msg_a = apache.validate_apache()

    if not ok_a:
        os.remove(path)
        core.err(msg_a)
        return

    apache.enable_site(domain)
    apache.reload_apache()
    core.apply_reloads()

    core.ok(f"HTTPS site created: {domain}")
    core.info(f"Config: {path}")


def create_self_signed_site():
    apache.ensure_modules()

    domain = core.ask_domain()

    core.step("Generating self-signed certificate...")
    cert, key, ssl_err = apache.make_self_signed(domain)

    if ssl_err:
        core.err(ssl_err)
        return

    core.ok("Certificate generated.")

    docroot = f"/var/www/{domain}"
    apache.create_docroot(docroot, domain)
    ask_for_custom_site_files(docroot)

    path = apache.write_vhost(domain, apache.https_vhost(domain, docroot, cert, key))

    ok_a, msg_a = apache.validate_apache()

    if not ok_a:
        os.remove(path)
        core.err(msg_a)
        return

    apache.enable_site(domain)
    apache.reload_apache()
    core.apply_reloads()

    core.ok(f"HTTPS site created: {domain}")
    core.info(f"Certificate: {cert}")
    core.info(f"Config: {path}")


def list_apache_sites():
    print()
    print(f"  Filter:  {C.BOLD}1{C.RESET}) All  "
          f"{C.BOLD}2{C.RESET}) LAMP only  "
          f"{C.BOLD}3{C.RESET}) Static only")
    filt = input("  Choice [1]: ").strip() or "1"
    print()

    found = False

    for file in sorted(os.listdir(core.APACHE_SITES_AVAILABLE)):
        if not file.endswith(".conf"):
            continue

        domain = file[:-5]
        meta   = sitemeta.get_site_meta(domain)
        stype  = meta.get("type") if meta else None

        if filt == "2" and stype != "lamp":
            continue
        if filt == "3" and stype != "static":
            continue

        found   = True
        enabled = os.path.isfile(f"/etc/apache2/sites-enabled/{file}")
        status  = (
            f"{C.GREEN}enabled{C.RESET}"
            if enabled
            else f"{C.DIM}disabled{C.RESET}"
        )
        type_lbl = sitemeta.site_type_label(domain)

        print(f"  {C.BOLD}{domain}{C.RESET} [{status}] {type_lbl}")

        if meta:
            docroot = meta.get("docroot", "")
            created = meta.get("created", "")
            dns     = "DNS" if meta.get("dns") else "no DNS"
            print(f"    {C.DIM}Docroot: {docroot}   Created: {created}   {dns}{C.RESET}")

            if meta.get("db_name"):
                print(f"    {C.DIM}DB: {meta['db_name']}  "
                      f"User: {meta['db_user']}{C.RESET}")

        print()

    if not found:
        core.warn("No sites found.")

    print()


def enable_existing_site():
    domains = pick_sites(show_enabled=False, show_disabled=True)

    if not domains:
        return

    for domain in domains:
        apache.enable_site(domain)

    ok_a, msg_a = apache.validate_apache()

    if not ok_a:
        core.err(msg_a)
        return

    apache.reload_apache()
    core.apply_reloads()

    for domain in domains:
        core.ok(f"{domain} enabled.")


def disable_site():
    domains = pick_sites(show_enabled=True, show_disabled=False)

    if not domains:
        return

    for domain in domains:
        apache.disable_site_cmd(domain)

    ok_a, msg_a = apache.validate_apache()

    if not ok_a:
        core.err(msg_a)
        return

    apache.reload_apache()
    core.apply_reloads()

    for domain in domains:
        core.ok(f"{domain} disabled.")


def delete_apache_site():
    domains = pick_sites()

    if not domains:
        return

    print(f"\n{C.YELLOW}  WARNING — will delete:{C.RESET}")

    for d in domains:
        type_lbl = sitemeta.site_type_label(d)
        print(f"    - {d} {type_lbl}")

    confirm = input(
        f"\n  {C.YELLOW}Delete these sites?{C.RESET} (yes/no): "
    ).strip().lower()

    if confirm != "yes":
        core.warn("Cancelled.")
        return

    remove_files = "yes" if core.prompt_confirm("Delete document roots too?") else "no"

    for domain in domains:
        meta    = sitemeta.get_site_meta(domain)
        conf    = f"{core.APACHE_SITES_AVAILABLE}/{domain}.conf"
        docroot = meta.get("docroot", f"/var/www/{domain}") if meta else f"/var/www/{domain}"

        # LAMP: drop DB
        if meta and meta.get("type") == "lamp":
            db_name = meta.get("db_name")
            db_user = meta.get("db_user")

            if db_name and db_user:
                sql = (
                    f"DROP DATABASE IF EXISTS `{db_name}`;"
                    f"DROP USER IF EXISTS '{db_user}'@'localhost';"
                    f"FLUSH PRIVILEGES;"
                )
                result = core.run(["mysql", "-e", sql])

                if result.returncode == 0:
                    core.ok(f"Database '{db_name}' and user '{db_user}' dropped.")
                else:
                    core.err(f"DB deletion failed:\n{result.stderr}")

        # Remove vhost
        apache.disable_site_cmd(domain)

        enabled_link = f"/etc/apache2/sites-enabled/{domain}.conf"

        if os.path.islink(enabled_link):
            os.unlink(enabled_link)

        if os.path.isfile(conf):
            os.remove(conf)

        if remove_files == "yes" and os.path.exists(docroot):
            shutil.rmtree(docroot)

        # Remove Nginx proxy if it exists
        nginx_conf = f"{core.NGINX_SITES_AVAILABLE}/{domain}.conf"
        nginx_enabled = f"{core.NGINX_SITES_ENABLED}/{domain}.conf"
        if os.path.islink(nginx_enabled):
            os.unlink(nginx_enabled)
        if os.path.isfile(nginx_conf):
            os.remove(nginx_conf)

        # Remove metadata
        sitemeta.delete_site_meta(domain)

        core.ok(f"{domain} deleted.")

    ok_a, msg_a = apache.validate_apache()

    if not ok_a:
        core.err(msg_a)
        return

    apache.reload_apache()
    if os.path.exists("/usr/sbin/nginx"):
        nginx.reload_nginx()
    core.apply_reloads()


def disable_default_site():
    core.step("Disabling default Apache sites...")

    for site in ("000-default.conf", "default-ssl.conf"):
        core.run(["/usr/sbin/a2dissite", site])

    ok_a, msg_a = apache.validate_apache()

    if not ok_a:
        core.err(msg_a)
        return

    apache.reload_apache()
    core.apply_reloads()

    core.ok("Default sites disabled.")


def manual_reload_apache():
    core.step("Running config test...")

    ok_a, msg_a = apache.validate_apache()

    if not ok_a:
        core.err(msg_a)
        return

    apache.reload_apache()
    core.apply_reloads()


#  BIND9 menu functions

def create_forward_zone():
    domain = core.ask_domain()

    if not domain:
        return

    if dns_mod.zone_exists(domain):
        core.warn(f"Zone {domain} already exists.")
        return

    ip = core.prompt_for_ip("Server IP")

    if not ip:
        return

    zonefile = f"{core.BIND_DIR}/db.{domain}"

    core.step("Writing forward zone...")
    dns_mod.write_forward_zone(domain, ip, zonefile)

    ok_z, msg_z = dns_mod.validate_zone(domain, zonefile)

    if not ok_z:
        os.remove(zonefile)
        core.err(msg_z)
        return

    dns_mod.add_zone_to_conf(domain, zonefile)

    ok_b, msg_b = dns_mod.validate_bind9()

    if not ok_b:
        os.remove(zonefile)
        dns_mod.remove_zone_from_conf(domain)
        core.err(msg_b)
        return

    dns_mod.reload_bind9()
    core.apply_reloads()

    core.ok(f"Forward zone created: {domain}")
    core.info(f"Zone file: {zonefile}")


def create_reverse_zone():
    domain = input("  Domain (for SOA record): ").strip()

    if not domain:
        return

    ip = core.prompt_for_ip("Server IP")

    if not ip:
        return

    rev_zone = dns_mod.reverse_zone_name(ip)

    if dns_mod.zone_exists(rev_zone):
        core.warn(f"Reverse zone {rev_zone} already exists.")
        return

    zonefile = dns_mod.reverse_zone_file(ip)

    core.step("Writing reverse zone...")
    dns_mod.write_reverse_zone(domain, ip, zonefile)

    ok_z, msg_z = dns_mod.validate_zone(rev_zone, zonefile)

    if not ok_z:
        os.remove(zonefile)
        core.err(msg_z)
        return

    dns_mod.add_zone_to_conf(rev_zone, zonefile)

    ok_b, msg_b = dns_mod.validate_bind9()

    if not ok_b:
        os.remove(zonefile)
        dns_mod.remove_zone_from_conf(rev_zone)
        core.err(msg_b)
        return

    dns_mod.reload_bind9()
    core.apply_reloads()

    core.ok(f"Reverse zone created: {rev_zone}")
    core.info(f"Zone file: {zonefile}")


def create_both_zones():
    domain = core.ask_domain()

    if not domain:
        return

    ip = core.prompt_for_ip("Server IP")

    if not ip:
        return

    rev_zone = dns_mod.reverse_zone_name(ip)

    if dns_mod.zone_exists(domain):
        core.warn(f"Forward zone {domain} already exists.")
        return

    if dns_mod.zone_exists(rev_zone):
        core.warn(f"Reverse zone {rev_zone} already exists.")
        return

    fwd_file = f"{core.BIND_DIR}/db.{domain}"
    rev_file = dns_mod.reverse_zone_file(ip)

    core.step("Writing forward zone...")
    dns_mod.write_forward_zone(domain, ip, fwd_file)

    ok_z, msg_z = dns_mod.validate_zone(domain, fwd_file)

    if not ok_z:
        os.remove(fwd_file)
        core.err(msg_z)
        return

    core.ok("Forward zone OK.")

    core.step("Writing reverse zone...")
    dns_mod.write_reverse_zone(domain, ip, rev_file)

    ok_r, msg_r = dns_mod.validate_zone(rev_zone, rev_file)

    if not ok_r:
        os.remove(fwd_file)
        os.remove(rev_file)
        core.err(msg_r)
        return

    core.ok("Reverse zone OK.")

    dns_mod.add_zone_to_conf(domain, fwd_file)
    dns_mod.add_zone_to_conf(rev_zone, rev_file)

    ok_b, msg_b = dns_mod.validate_bind9()

    if not ok_b:
        os.remove(fwd_file)
        os.remove(rev_file)
        dns_mod.remove_zone_from_conf(domain)
        dns_mod.remove_zone_from_conf(rev_zone)
        core.err(msg_b)
        return

    dns_mod.reload_bind9()
    core.apply_reloads()

    core.ok(f"Forward zone: {domain}")
    core.ok(f"Reverse zone: {rev_zone}")
    core.info(f"Forward file: {fwd_file}")
    core.info(f"Reverse file: {rev_file}")


def delete_zone():
    zones = pick_zones()

    if not zones:
        return

    print(f"\n{C.YELLOW}  WARNING — will delete:{C.RESET}")

    for z in zones:
        print(f"    - {z}")

    confirm = input(
        f"\n  {C.YELLOW}Delete these zones?{C.RESET} (yes/no): "
    ).strip().lower()

    if confirm != "yes":
        core.warn("Cancelled.")
        return

    delete_files = input(
        "  Delete zone files too? (yes/no): "
    ).strip().lower()

    for domain in zones:
        dns_mod.remove_zone_from_conf(domain)

        zonefile = f"{core.BIND_DIR}/db.{domain}"

        if delete_files == "yes" and os.path.isfile(zonefile):
            os.remove(zonefile)

        core.ok(f"{domain} removed.")

    ok_b, msg_b = dns_mod.validate_bind9()

    if not ok_b:
        core.err(msg_b)
        return

    dns_mod.reload_bind9()
    core.apply_reloads()


def list_zones():
    print()

    if not os.path.isfile(core.NAMED_CONF_LOCAL):
        core.err("named.conf.local not found.")
        return

    with open(core.NAMED_CONF_LOCAL) as f:
        content = f.read()

    zones = re.findall(r'zone "([^"]+)"', content)

    if not zones:
        core.warn("No zones found.")
    else:
        for zone in zones:
            print(f"  {zone}")

    print()


def test_dns():
    domain = input("  Domain to test: ").strip()

    if not domain:
        return

    server = input("  DNS server [127.0.0.1]: ").strip()

    if not server:
        server = "127.0.0.1"

    core.step(f"Forward lookup: {domain}")
    result = core.run(["dig", domain, f"@{server}"])
    print(result.stdout)

    ip = input(
        "IP for reverse lookup (leave blank to skip): "
    ).strip()

    if ip:
        core.step(f"Reverse lookup: {ip}")
        result = core.run(["dig", "-x", ip, f"@{server}"])
        print(result.stdout)


def manual_reload_bind9():
    core.step("Running config test...")

    ok_b, msg_b = dns_mod.validate_bind9()

    if not ok_b:
        core.err(msg_b)
        return

    dns_mod.reload_bind9()
    core.apply_reloads()


#  LAMP site creation (Apache + PHP + MariaDB + optional DNS)

def create_lamp_site():
    core.menu_header("Create LAMP Site (Apache + PHP + MariaDB + optional DNS)")

    if not mariadb.ensure_mariadb():
        return

    if not nginx.ensure_nginx():
        return

    domain = core.ask_domain()
    if not domain:
        return

    # MODIFICATION: ask for DNS first
    dns_choice = input("  Create DNS zones for this site? (y/N): ").strip().lower()
    create_dns = (dns_choice == "y")

    ip = None
    if create_dns:
        ip = core.prompt_for_ip("Server IP")
        if not ip:
            core.err("IP address required for DNS.")
            return

    # Database settings
    default_db = re.sub(r"[^a-zA-Z0-9_]", "_", domain.split(".")[0])

    db_name = core.ask_db_name("Database name", default_db)

    db_user = core.ask_db_user("Database user", f"{default_db}_user")

    db_pass = input("  Database password: ").strip()

    if not db_pass:
        core.err("Password cannot be empty.")
        return

    # SSL
    print("\nSSL options:")
    print("  1. HTTP only")
    print("  2. HTTPS (self-signed cert)")

    ssl_choice = input("  \nChoice [1]: ").strip() or "1"

    docroot = core.ask_docroot("Document root", default=f"/var/www/{domain}")

    print()

    # Install packages (live output)
    core.step("Installing MariaDB and PHP packages...")
    print(f"  {C.DIM}(this may take a minute){C.RESET}\n")

    rc, stderr = core.run_live([
        "apt-get", "install", "-y",
        "mariadb-server",
        "php",
        "libapache2-mod-php",
        "php-mysql"
    ])

    if rc != 0:
        core.err(f"Package install failed:\n{stderr}")
        return

    core.ok("All packages installed.")
    apache.configure_apache_ports()

    # Start MariaDB
    core.step("Starting MariaDB...")
    core.run(["systemctl", "start",  "mariadb"])
    core.run(["systemctl", "enable", "mariadb"])
    core.ok(f"MariaDB: {core.service_status('mariadb')}")

    # Create database and user
    core.step("Setting up database...")

    sql_steps = [
        (f"CREATE DATABASE IF NOT EXISTS `{db_name}`",
         f"Creating database '{db_name}'"),
        (f"CREATE USER IF NOT EXISTS '{db_user}'@'localhost' IDENTIFIED BY '{db_pass}'",
         f"Creating user '{db_user}'"),
        (f"GRANT ALL PRIVILEGES ON `{db_name}`.* TO '{db_user}'@'localhost'",
         f"Granting privileges on '{db_name}'.*"),
        ("FLUSH PRIVILEGES",
         "Flushing privileges"),
    ]

    for sql, label in sql_steps:
        print(f"    {C.DIM}{label}...{C.RESET}", end=" ", flush=True)
        result = core.run(["mysql", "-e", f"{sql};"])

        if result.returncode != 0:
            print(f"{C.RED}✗{C.RESET}")
            core.err(f"MariaDB error:\n{result.stderr}")
            return

        print(f"{C.GREEN}✓{C.RESET}")

    core.ok("Database and user ready.")

    # SSL cert
    cert = key = None
    apache.ensure_modules()

    if ssl_choice == "2":
        core.step("Generating self-signed certificate...")
        cert, key, ssl_err = apache.make_self_signed(domain)

        if ssl_err:
            core.err(f"SSL error: {ssl_err}")
            return

        core.ok("Certificate generated.")

    # Document root + index.php
    core.step("Creating document root and test page...")
    Path(docroot).mkdir(parents=True, exist_ok=True)

    # Custom site files?
    custom = ask_for_custom_site_files(docroot)

    if not custom:
        # Generate default index.php only if no custom files were copied
        index = Path(docroot) / "index.php"

        index.write_text(f"""<?php
$host = 'localhost';
$db   = '{db_name}';
$user = '{db_user}';
$pass = '{db_pass}';

$error   = null;
$pdo     = null;
$entries = [];
$inserted = false;

try {{
    $pdo = new PDO("mysql:host=$host;dbname=$db", $user, $pass);
    $pdo->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);

    $pdo->exec("CREATE TABLE IF NOT EXISTS test_entries (
        id         INT AUTO_INCREMENT PRIMARY KEY,
        name       VARCHAR(100) NOT NULL,
        message    VARCHAR(255) NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )");

    if ($_SERVER['REQUEST_METHOD'] === 'POST'
        && !empty($_POST['name'])
        && !empty($_POST['message'])) {{
        $stmt = $pdo->prepare(
            "INSERT INTO test_entries (name, message) VALUES (?, ?)"
        );
        $stmt->execute([
            htmlspecialchars($_POST['name']),
            htmlspecialchars($_POST['message'])
        ]);
        $inserted = true;
    }}

    $entries = $pdo->query(
        "SELECT * FROM test_entries ORDER BY created_at DESC LIMIT 20"
    )->fetchAll(PDO::FETCH_ASSOC);

}} catch (PDOException $e) {{
    $error = $e->getMessage();
}}
?><!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>{domain}</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{ font-family: sans-serif; padding: 2rem; max-width: 750px; margin: auto; color: #212529; }}
    h1 {{ margin-bottom: .25rem; }}
    h3 {{ margin-top: 2rem; border-bottom: 1px solid #dee2e6; padding-bottom: .4rem; }}
    .badge {{ display:inline-block; padding:2px 10px; border-radius:4px; font-size:.8rem; font-weight:600; }}
    .green {{ background:#d1e7dd; color:#0a3622; }}
    .red   {{ background:#f8d7da; color:#58151c; }}
    .form-row {{ display:flex; gap:.5rem; align-items:center; flex-wrap:wrap; margin-top:.75rem; }}
    input[type=text] {{ padding:6px 10px; border:1px solid #ced4da; border-radius:4px; width:200px; }}
    button {{ padding:6px 16px; background:#0d6efd; color:#fff; border:none; border-radius:4px; cursor:pointer; }}
    button:hover {{ background:#0b5ed7; }}
    table {{ width:100%; border-collapse:collapse; margin-top:.75rem; font-size:.9rem; }}
    th,td {{ padding:8px 12px; border:1px solid #dee2e6; text-align:left; }}
    th {{ background:#f8f9fa; font-weight:600; }}
    tr:hover td {{ background:#f8f9fa; }}
    pre {{ background:#1a1a2e; color:#a8d8ea; padding:1rem; border-radius:6px;
           font-size:.82rem; overflow-x:auto; line-height:1.6; }}
    .notice {{ background:#fff3cd; border:1px solid #ffc107; border-radius:4px;
               padding:.5rem 1rem; margin-top:.5rem; font-size:.85rem; }}
    code {{ background:#e9ecef; padding:1px 5px; border-radius:3px; font-size:.9em; }}
    .empty {{ color:#6c757d; font-style:italic; }}
  </style>
</head>
<body>
  <h1>{domain}</h1>

<?php if ($error): ?>
  <p><span class="badge red">✗ DB Error</span> <code><?= htmlspecialchars($error) ?></code></p>
<?php else: ?>
  <p>
    <span class="badge green">✓ Connected</span>
    &nbsp; database <code>{db_name}</code> &nbsp;·&nbsp; user <code>{db_user}</code>
  </p>

  <?php if ($inserted): ?>
  <div class="notice">✓ Entry inserted successfully.</div>
  <?php endif; ?>

  <h3>Insert test data</h3>
  <form method="POST">
    <div class="form-row">
      <input type="text" name="name"    placeholder="Your name"    required maxlength="100">
      <input type="text" name="message" placeholder="Test message"  required maxlength="255">
      <button type="submit">Insert row</button>
    </div>
  </form>

  <h3>Rows in <code>test_entries</code></h3>
  <?php if ($entries): ?>
  <tr>
    <tr><th>ID</th><th>Name</th><th>Message</th><th>Created At</th></tr>
    <?php foreach ($entries as $row): ?>
    <tr>
      <td><?= $row['id'] ?></td>
      <td><?= $row['name'] ?></td>
      <td><?= $row['message'] ?></td>
      <td><?= $row['created_at'] ?></td>
    </tr>
    <?php endforeach; ?>
  </table>
  <?php else: ?>
  <p class="empty">No rows yet — submit the form above.</p>
  <?php endif; ?>

  <h3>Verify from your Linux server</h3>
  <pre># Connect to MariaDB
mysql

# Connect as the site DB user
mysql -u {db_user} -p'{db_pass}' {db_name}

# Show all test entries
mysql {db_name} -e "SELECT * FROM test_entries;"

# Count rows
mysql {db_name} -e "SELECT COUNT(*) AS total FROM test_entries;"

# Show tables in the database
mysql {db_name} -e "SHOW TABLES;"

# Show the table structure
mysql {db_name} -e "DESCRIBE test_entries;"

# Show all databases
mysql -e "SHOW DATABASES;"

# Delete all test entries (reset)
mysql {db_name} -e "DELETE FROM test_entries;"</pre>

<?php endif; ?>
</body>
</html>
""")
        core.ok("Test page created at index.php.")

    prompt_db_import(db_name, db_user, db_pass, docroot)

    # Apache vhost
    core.step("Writing Apache vhost config...")

    if ssl_choice == "2":
        config = apache.https_vhost(domain, docroot, cert, key)
    else:
        config = apache.http_vhost(domain, docroot)

    vhost_path = apache.write_vhost(domain, config)

    ok_a, msg_a = apache.validate_apache()

    if not ok_a:
        os.remove(vhost_path)
        core.err(f"Apache error:\n{msg_a}")
        return

    apache.enable_site(domain)
    sitemeta.save_site_meta(domain, "lamp", docroot, db_name=db_name, db_user=db_user, dns=create_dns)
    apache.reload_apache()
    core.ok("Apache vhost created.")

    # Nginx proxy
    core.step("Configuring Nginx front-door proxy...")
    vhost = f"""server {{
    listen 80;
    server_name {domain} www.{domain};
    location / {{
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }}
}}"""
    nginx.write_nginx_vhost(domain, vhost)
    nginx.nginx_enable_site(domain)
    nginx.reload_nginx()
    core.ok("Nginx proxy configured.")

    # BIND9 zones (only if requested)
    if create_dns:
        rev_zone = dns_mod.reverse_zone_name(ip)
        fwd_file = f"{core.BIND_DIR}/db.{domain}"
        rev_file = dns_mod.reverse_zone_file(ip)

        if dns_mod.zone_exists(domain):
            core.warn(f"Forward zone {domain} already exists, skipping.")
        else:
            core.step("Writing forward zone...")
            dns_mod.write_forward_zone(domain, ip, fwd_file)

            ok_z, msg_z = dns_mod.validate_zone(domain, fwd_file)

            if not ok_z:
                os.remove(fwd_file)
                core.err(msg_z)
                return

            dns_mod.add_zone_to_conf(domain, fwd_file)
            core.ok("Forward zone created.")

        if dns_mod.zone_exists(rev_zone):
            core.warn(f"Reverse zone {rev_zone} already exists, skipping.")
        else:
            core.step("Writing reverse zone...")
            dns_mod.write_reverse_zone(domain, ip, rev_file)

            ok_r, msg_r = dns_mod.validate_zone(rev_zone, rev_file)

            if not ok_r:
                os.remove(rev_file)
                dns_mod.remove_zone_from_conf(domain)
                core.err(msg_r)
                return

            dns_mod.add_zone_to_conf(rev_zone, rev_file)
            core.ok("Reverse zone created.")

        ok_b, msg_b = dns_mod.validate_bind9()

        if not ok_b:
            core.err(msg_b)
            return

        dns_mod.reload_bind9()

    core.apply_reloads()

    # Summary
    proto     = "https" if ssl_choice == "2" else "http"
    db_status = core.service_status("mariadb")

    print(f"\n{C.BOLD}{'─' * 35}{C.RESET}")
    print(f"  {C.BOLD}Site:{C.RESET}      {C.GREEN}{domain}{C.RESET}")
    print(f"  Docroot:   {docroot}")
    print(f"  {C.BOLD}Database:{C.RESET}  {db_name}")
    print(f"  DB User:   {db_user}")
    print(f"  DB Pass:   {db_pass}")
    print(f"  MariaDB:   {db_status}")

    if cert:
        print(f"  Cert:      {cert}")

    if create_dns:
        print("  DNS:       created")
    else:
        print("  DNS:       not created")

    print(f"  {C.BOLD}URL:{C.RESET}       {C.CYAN}{proto}://{domain}{C.RESET}")
    print(f"{C.BOLD}{'─' * 35}{C.RESET}")


#  Full Site sub-menu helpers

def modify_full_site():
    """Edit an existing full-site Apache vhost interactively, including domain rename."""
    core.menu_header("Modify Full Site")

    domains = pick_sites()

    if not domains:
        return

    for domain in domains:
        conf = f"{core.APACHE_SITES_AVAILABLE}/{domain}.conf"

        if not os.path.isfile(conf):
            core.err(f"Config not found: {conf}")
            continue

        with open(conf) as f:
            current = f.read()

        print(f"\n  Current config for {C.BOLD}{domain}{C.RESET}:")
        print(f"{C.DIM}{current}{C.RESET}")

        # Extract old docroot for later use
        old_docroot_match = re.search(r'DocumentRoot\s+"([^"]+)"', current)
        old_docroot = old_docroot_match.group(1) if old_docroot_match else f"/var/www/{domain}"

        print("\n  What would you like to change?")
        print("  1. Change DocumentRoot")
        print("  2. Replace entire vhost config (paste new)")
        print("  3. Change domain name (and optionally copy site)")
        print("  4. Replace website files (copy from path)")
        print("  0. Skip")

        sub = input("  \n  Choice: ").strip()

        if sub == "1":
            new_docroot = core.ask_docroot("New DocumentRoot")

            if not new_docroot:
                core.warn("Skipped.")
                continue

            updated = re.sub(
                r'DocumentRoot\s+"[^"]+"',
                f'DocumentRoot "{new_docroot}"',
                current
            )
            updated = re.sub(
                r'<Directory\s+"[^"]+"',
                f'<Directory "{new_docroot}"',
                updated
            )

            core.backup_config(conf)
            core.write_file(conf, updated)

            ok_a, msg_a = apache.validate_apache()

            if not ok_a:
                core.write_file(conf, current)
                core.err(f"Apache error (reverted):\n{msg_a}")
                continue

            # Update metadata docroot
            meta = sitemeta.get_site_meta(domain)
            if meta:
                meta["docroot"] = new_docroot
                core.write_json(f"{core.META_DIR}/{domain}.json", meta)

            apache.reload_apache()
            core.apply_reloads()
            core.ok(f"DocumentRoot updated for {domain}.")

        elif sub == "2":
            print(
                f"\n  {C.YELLOW}Paste new vhost config below."
                f" End with a line containing only END{C.RESET}"
            )
            lines = []

            while True:
                line = input()

                if line.strip() == "END":
                    break

                lines.append(line)

            new_config = "\n".join(lines) + "\n"

            core.backup_config(conf)
            core.write_file(conf, new_config)

            ok_a, msg_a = apache.validate_apache()

            if not ok_a:
                core.write_file(conf, current)
                core.err(f"Apache error (reverted):\n{msg_a}")
                continue

            apache.reload_apache()
            core.apply_reloads()
            core.ok(f"Config updated for {domain}.")

        elif sub == "3":
            new_domain = input("  New domain name: ").strip()
            if not new_domain:
                core.warn("No domain entered, skipping.")
                continue

            # Optional new docroot
            new_docroot = core.ask_docroot("New DocumentRoot", default=f"/var/www/{new_domain}")

            copy_files = input("  Copy existing site files from old docroot to new docroot? (y/N): ").strip().lower() == "y"

            # MODIFICATION: Check if site has DNS
            meta = sitemeta.get_site_meta(domain)
            has_dns = meta.get("dns", False) if meta else False

            ip = None
            if has_dns:
                ip = core.prompt_for_ip("  Server IP (for DNS zones)")
                if not ip:
                    core.err("IP address required for DNS updates.")
                    continue

            # 1. Update Apache vhost
            new_vhost = current
            # Replace ServerName and ServerAlias
            new_vhost = re.sub(r'ServerName\s+\S+', f'ServerName {new_domain}', new_vhost)
            new_vhost = re.sub(r'ServerAlias\s+\S+', f'ServerAlias www.{new_domain}', new_vhost)
            # Replace DocumentRoot and Directory if changed
            if new_docroot != old_docroot:
                new_vhost = re.sub(r'DocumentRoot\s+"[^"]+"', f'DocumentRoot "{new_docroot}"', new_vhost)
                new_vhost = re.sub(r'<Directory\s+"[^"]+"', f'<Directory "{new_docroot}"', new_vhost)

            # Write new vhost under NEW name (we will rename the file)
            new_conf_path = f"{core.APACHE_SITES_AVAILABLE}/{new_domain}.conf"
            core.backup_config(new_conf_path)
            core.write_file(new_conf_path, new_vhost)

            # Validate Apache with new config
            ok_a, msg_a = apache.validate_apache()
            if not ok_a:
                os.remove(new_conf_path)
                core.err(f"Apache error with new config:\n{msg_a}")
                continue

            # Disable old site, enable new one
            apache.disable_site_cmd(domain)
            apache.enable_site(new_domain)

            # Remove old config file
            os.remove(conf)

            # 2. Update DNS zones (if the site has DNS)
            if has_dns:
                # Determine old forward zone file (if exists)
                old_fwd_file = None

                if dns_mod.zone_exists(domain):
                    old_fwd_file = get_zone_file(domain)
                    # Remove old forward zone entirely and create new.
                    dns_mod.remove_zone_from_conf(domain)
                    if old_fwd_file and os.path.isfile(old_fwd_file):
                        # Optionally delete old zone file later
                        pass

                # Check for reverse zone using the IP provided (new IP)
                rev_zone_name = dns_mod.reverse_zone_name(ip)
                if dns_mod.zone_exists(rev_zone_name):
                    core.warn(f"Reverse zone {rev_zone_name} already exists, will be replaced.")
                    dns_mod.remove_zone_from_conf(rev_zone_name)

                # Create new forward zone
                new_fwd_file = f"{core.BIND_DIR}/db.{new_domain}"
                dns_mod.write_forward_zone(new_domain, ip, new_fwd_file)
                ok_z, msg_z = dns_mod.validate_zone(new_domain, new_fwd_file)
                if not ok_z:
                    os.remove(new_fwd_file)
                    core.err(f"Forward zone error:\n{msg_z}")
                    # Rollback Apache changes
                    os.rename(new_conf_path, conf)  # restore old conf
                    apache.enable_site(domain)
                    apache.disable_site_cmd(new_domain)
                    continue
                dns_mod.add_zone_to_conf(new_domain, new_fwd_file)

                # Create new reverse zone
                new_rev_file = dns_mod.reverse_zone_file(ip)
                dns_mod.write_reverse_zone(new_domain, ip, new_rev_file)
                ok_r, msg_r = dns_mod.validate_zone(rev_zone_name, new_rev_file)
                if not ok_r:
                    os.remove(new_rev_file)
                    dns_mod.remove_zone_from_conf(new_domain)
                    os.remove(new_fwd_file)
                    core.err(f"Reverse zone error:\n{msg_r}")
                    # Rollback Apache
                    os.rename(new_conf_path, conf)
                    apache.enable_site(domain)
                    apache.disable_site_cmd(new_domain)
                    continue
                dns_mod.add_zone_to_conf(rev_zone_name, new_rev_file)

                # Validate BIND9 overall
                ok_b, msg_b = dns_mod.validate_bind9()
                if not ok_b:
                    core.err(f"BIND9 error:\n{msg_b}")
                    # Rollback all DNS changes
                    dns_mod.remove_zone_from_conf(new_domain)
                    dns_mod.remove_zone_from_conf(rev_zone_name)
                    os.remove(new_fwd_file)
                    os.remove(new_rev_file)
                    # Restore old zones if they existed
                    if old_fwd_file and dns_mod.zone_exists(domain):
                        dns_mod.add_zone_to_conf(domain, old_fwd_file)
                    # Rollback Apache
                    os.rename(new_conf_path, conf)
                    apache.enable_site(domain)
                    apache.disable_site_cmd(new_domain)
                    continue

                # Optionally delete old zone files
                if old_fwd_file and os.path.isfile(old_fwd_file):
                    os.remove(old_fwd_file)
                # Old reverse zone file path can't be determined easily; skip.

                dns_mod.reload_bind9()
            else:
                core.warn(f"Site {domain} has no DNS zones, skipping DNS update.")

            # 3. Update metadata
            old_meta = sitemeta.get_site_meta(domain)
            if old_meta:
                sitemeta.save_site_meta(
                    new_domain,
                    old_meta.get("type", "static"),
                    new_docroot,
                    db_name=old_meta.get("db_name"),
                    db_user=old_meta.get("db_user"),
                    dns=has_dns
                )
                sitemeta.delete_site_meta(domain)

            # 4. Copy site files if requested
            if copy_files and new_docroot != old_docroot:
                Path(new_docroot).mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copytree(old_docroot, new_docroot, dirs_exist_ok=True)
                    core.ok(f"Site files copied from {old_docroot} to {new_docroot}")
                except Exception as e:
                    core.err(f"Failed to copy site files: {e}")

            # 4.5. Optionally delete old document root
            if old_docroot != new_docroot and os.path.exists(old_docroot):
                del_old = input(f"  Delete old document root '{old_docroot}'? (y/N): ").strip().lower()
                if del_old == "y":
                    try:
                        shutil.rmtree(old_docroot)
                        core.ok(f"Deleted old document root: {old_docroot}")
                    except Exception as e:
                        core.err(f"Failed to delete old docroot: {e}")

            # 5. Reload services
            apache.reload_apache()
            core.apply_reloads()
            core.ok(f"Domain changed from {domain} to {new_domain}.")

        elif sub == "4":
            src = input("  Path to new website files: ").strip()
            if not src:
                core.warn("No path provided, skipping.")
                continue
            if not os.path.isfile(src):
                core.err(f"Directory not found: {src}")
                continue
            core.step(f"Copying files from {src} to {old_docroot}...")
            if copy_existing_site_files(src, old_docroot):
                core.ok(f"Website files replaced for {domain}.")
            else:
                core.err("Failed to copy website files.")


def list_full_sites():
    core.menu_header("Full Sites (Apache + DNS)")
    list_apache_sites()


def full_site_menu():
    while True:
        core.menu_header("Full Site Manager (Apache + optional DNS)")
        print("1. Create site")
        print("2. Modify site")
        print("3. Delete site")
        print("4. Enable site")
        print("5. Disable site")
        print("6. List all sites")
        print("0. Back")

        choice = input("  \nChoice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue

        if choice == "1":
            create_full_site()
        elif choice == "2":
            modify_full_site()
        elif choice == "3":
            delete_apache_site()
        elif choice == "4":
            enable_existing_site()
        elif choice == "5":
            disable_site()
        elif choice == "6":
            list_full_sites()
        elif choice == "0":
            break
        else:
            core.warn("Invalid choice.")


#  LAMP Site sub-menu helpers

def modify_lamp_site():
    """Edit an existing LAMP site's vhost and optionally DB credentials."""
    core.menu_header("Modify LAMP Site")

    domains = pick_sites()

    if not domains:
        return

    for domain in domains:
        conf = f"{core.APACHE_SITES_AVAILABLE}/{domain}.conf"

        if not os.path.isfile(conf):
            core.err(f"Config not found: {conf}")
            continue

        with open(conf) as f:
            current = f.read()

        print(f"\n  {C.BOLD}{domain}{C.RESET} — what would you like to change?")
        print("  1. Change DocumentRoot")
        print("  2. Update DB password in index.php")
        print("  3. Replace entire vhost config (paste new)")
        print("  4. Replace website files (copy from path)")
        print("  0. Skip")

        sub = input("  \n  Choice: ").strip()

        if sub == "1":
            new_docroot = core.ask_docroot("New DocumentRoot")

            if not new_docroot:
                core.warn("Skipped.")
                continue

            updated = re.sub(
                r'DocumentRoot\s+"[^"]+"',
                f'DocumentRoot "{new_docroot}"',
                current
            )
            updated = re.sub(
                r'<Directory\s+"[^"]+"',
                f'<Directory "{new_docroot}"',
                updated
            )

            core.backup_config(conf)
            core.write_file(conf, updated)

            ok_a, msg_a = apache.validate_apache()

            if not ok_a:
                core.write_file(conf, current)
                core.err(f"Apache error (reverted):\n{msg_a}")
                continue

            apache.reload_apache()
            core.apply_reloads()
            core.ok(f"DocumentRoot updated for {domain}.")

        elif sub == "2":
            docroot = core.ask_docroot("Document root", default=f"/var/www/{domain}")

            index_path = os.path.join(docroot, "index.php")

            if not os.path.isfile(index_path):
                core.err(f"index.php not found at {index_path}")
                continue

            new_pass = input("  New DB password: ").strip()

            if not new_pass:
                core.warn("Skipped.")
                continue

            with open(index_path) as f:
                php = f.read()

            php_updated = re.sub(
                r"\$pass\s*=\s*'[^']*'",
                f"$pass = '{new_pass}'",
                php
            )

            core.write_file(index_path, php_updated)

            core.ok(f"DB password updated in index.php for {domain}.")
            core.warn("Remember to also update the MariaDB user password manually.")

        elif sub == "3":
            print(
                f"\n  {C.YELLOW}Paste new vhost config below."
                f" End with a line containing only END{C.RESET}"
            )
            lines = []

            while True:
                line = input()

                if line.strip() == "END":
                    break

                lines.append(line)

            new_config = "\n".join(lines) + "\n"

            core.backup_config(conf)
            core.write_file(conf, new_config)

            ok_a, msg_a = apache.validate_apache()

            if not ok_a:
                core.write_file(conf, current)
                core.err(f"Apache error (reverted):\n{msg_a}")
                continue

            apache.reload_apache()
            core.apply_reloads()
            core.ok(f"Config updated for {domain}.")

        else:
            core.warn("Skipped.")

        if sub == "4":
            src = input("  Path to new website files: ").strip()
            if not src:
                core.warn("No path provided, skipping.")
                continue
            if not os.path.isfile(src):
                core.err(f"Directory not found: {src}")
                continue
            meta = sitemeta.get_site_meta(domain)
            docroot = meta.get("docroot", f"/var/www/{domain}") if meta else f"/var/www/{domain}"
            core.step(f"Copying files from {src} to {docroot}...")
            if copy_existing_site_files(src, docroot):
                core.ok(f"Website files replaced for {domain}.")
            else:
                core.err("Failed to copy website files.")


def list_lamp_sites():
    core.menu_header("LAMP Sites (Apache + PHP + MariaDB + optional DNS)")
    list_apache_sites()


def lamp_site_menu():
    while True:
        core.menu_header("LAMP Site Manager (Apache + PHP + MariaDB + optional DNS)")
        print("1. Create site")
        print("2. Modify site")
        print("3. Delete site")
        print("4. Enable site")
        print("5. Disable site")
        print("6. List all sites")
        print("0. Back")

        choice = input("  \nChoice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue

        if choice == "1":
            create_lamp_site()
        elif choice == "2":
            modify_lamp_site()
        elif choice == "3":
            delete_apache_site()
        elif choice == "4":
            enable_existing_site()
        elif choice == "5":
            disable_site()
        elif choice == "6":
            list_lamp_sites()
        elif choice == "0":
            break
        else:
            core.warn("Invalid choice.")


#  Sub-menus
