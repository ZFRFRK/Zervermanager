from __future__ import annotations

from . import mail

import re

import glob
import os
import shutil

from . import apache
from . import apache_sites
from . import core
from . import sitemeta
from . import system
from .constants import C


#  Nginx helpers

def free_web_ports():
    """Move Apache off 80 and 443 so nginx can use them, keeping its sites reachable."""
    if not core.is_installed("apache2"):
        return
    apache.configure_apache_ports()
    for path in glob.glob("/etc/apache2/sites-enabled/*.conf"):
        with open(path) as f:
            text = f.read()
        moved = apache.move_vhost_ports(text)
        if moved == text:
            continue
        core.backup_config(os.path.realpath(path))
        core.write_file(os.path.realpath(path), moved)
        # A site that was on port 80 now needs nginx in front of it.
        names = re.findall(r"^\s*Server(?:Name|Alias)\s+(.+)$", text, re.M)
        names = " ".join(names).split()
        front = f"{core.NGINX_SITES_AVAILABLE}/{names[0]}.conf" if names else ""
        if names and ":80>" in text and not os.path.exists(front):
            write_nginx_vhost(names[0], mail.nginx_front_door_vhost(" ".join(names)))
            nginx_enable_site(names[0])
    core.run(["systemctl", "restart", "apache2"])


def start_nginx() -> bool:
    """Start or restart nginx now, and say why if it cannot."""
    valid, message = validate_nginx()
    if valid:
        core.run(["systemctl", "enable", "nginx"])
        result = core.run(["systemctl", "restart", "nginx"])
        if result.returncode == 0:
            return True
        message = result.stderr
    core.err(f"nginx did not start:\n{message.strip()[-600:]}")
    holders = [l for l in core.run(["ss", "-ltnp"]).stdout.splitlines()
               if (":80 " in l or ":443 " in l) and "nginx" not in l]
    if holders:
        print("  Something else is using port 80 or 443:\n  " + "\n  ".join(holders))
    else:
        core.info("Details: journalctl -xeu nginx")
    return False


def https_front_door(names: str, cert: str, key: str) -> str:
    """Redirect port 80 and serve 443, forwarding to Apache's HTTPS port."""
    return f"""server {{
    listen 80;
    server_name {names};
    return 301 https://$host$request_uri;
}}

server {{
    listen 443 ssl;
    server_name {names};
    ssl_certificate {cert};
    ssl_certificate_key {key};
    client_max_body_size 512m;
    location / {{
        proxy_pass https://127.0.0.1:8443;
        proxy_ssl_server_name on;
        proxy_ssl_name $host;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
    }}
}}
"""


def sync_https_front_doors():
    """Give every enabled Apache HTTPS site (on 8443) a matching nginx server on 443."""
    for path in glob.glob("/etc/apache2/sites-enabled/*.conf"):
        with open(path) as f:
            block = re.search(r"<VirtualHost[^>]*:8443>(.*?)</VirtualHost>", f.read(), re.S)
        if not block:
            continue
        values = dict(re.findall(r'^\s*(ServerName|SSLCertificateFile|SSLCertificateKeyFile)\s+"?([^"\n]+?)"?\s*$',
                                 block[1], re.M))
        if len(values) < 3:
            continue
        names = [values["ServerName"]] + " ".join(
            re.findall(r"^\s*ServerAlias\s+(.+)$", block[1], re.M)).split()
        domain = os.path.basename(path)[:-5]
        target = f"{core.NGINX_SITES_AVAILABLE}/{domain}.conf"
        wanted = https_front_door(
            " ".join(names), values["SSLCertificateFile"], values["SSLCertificateKeyFile"])
        if os.path.exists(target):
            with open(target) as f:
                current = f.read()
            # Only replace our own proxy; leave Certbot's and hand-written sites alone.
            if (current.strip() == wanted.strip() or "managed by Certbot" in current
                    or "127.0.0.1:8" not in current):
                continue
        write_nginx_vhost(domain, wanted)
        nginx_enable_site(domain)
        core.mark_reload("nginx")


def reload_nginx():
    core.mark_reload("nginx")


def validate_nginx():
    result = core.run(["/usr/sbin/nginx", "-t"])
    if result.returncode != 0:
        return False, result.stdout + result.stderr
    return True, "Syntax OK"


def nginx_site_enabled(domain):
    return os.path.islink(f"{core.NGINX_SITES_ENABLED}/{domain}.conf")


def nginx_enable_site(domain):
    src  = f"{core.NGINX_SITES_AVAILABLE}/{domain}.conf"
    dest = f"{core.NGINX_SITES_ENABLED}/{domain}.conf"
    if core.DRY_RUN:
        core.step(f"[dry-run] Would enable nginx site {domain}")
        return
    if not os.path.islink(dest):
        os.symlink(src, dest)


def nginx_disable_site(domain):
    dest = f"{core.NGINX_SITES_ENABLED}/{domain}.conf"
    if core.DRY_RUN:
        core.step(f"[dry-run] Would disable nginx site {domain}")
        return
    if os.path.islink(dest):
        os.unlink(dest)


def ensure_nginx():
    """Check Nginx is installed; auto-install if missing. Also ensures directories exist."""
    if not core.is_installed("nginx"):
        print(f"\n{C.YELLOW}  Nginx is not installed.{C.RESET}")
        print(f"  {C.CYAN}Auto-installing...{C.RESET}\n")

        rc, stderr = core.run_live(["apt-get", "install", "-y", "--no-install-recommends", "nginx"])

        if rc != 0:
            core.err(f"Install failed:\n{stderr.strip()}")
            return False

        r = core.run(["systemctl", "enable", "--now", "nginx"])
        core.ok("Nginx installed and enabled.") if r.returncode == 0 else core.err(r.stderr.strip())

    os.makedirs(core.NGINX_SITES_AVAILABLE, exist_ok=True)
    os.makedirs(core.NGINX_SITES_ENABLED, exist_ok=True)
    return True

def write_nginx_vhost(domain, content):
    os.makedirs(core.NGINX_SITES_AVAILABLE, exist_ok=True)
    path = f"{core.NGINX_SITES_AVAILABLE}/{domain}.conf"
    core.safe_write(path, content)
    return path


def nginx_http_vhost(domain, docroot):
    return f"""server {{
    listen 80;
    server_name {domain} www.{domain};

    root {docroot};
    index index.html index.php;

    location / {{
        try_files $uri $uri/ =404;
    }}
}}
"""


def nginx_https_vhost(domain, docroot, cert, key):
    return f"""server {{
    listen 80;
    server_name {domain} www.{domain};
    return 301 https://$host$request_uri;
}}

server {{
    listen 443 ssl;
    server_name {domain} www.{domain};

    root {docroot};
    index index.html index.php;

    ssl_certificate     {cert};
    ssl_certificate_key {key};

    ssl_protocols       TLSv1.2 TLSv1.3;
    ssl_ciphers         HIGH:!aNULL:!MD5;

    location / {{
        try_files $uri $uri/ =404;
    }}
}}
"""

def detect_webserver_php_socket():
    """Probe /run/php/ for active php-fpm sockets."""
    sockets = sorted(glob.glob("/run/php/php*-fpm.sock"), reverse=True)
    if sockets:
        return sockets[0]
    return "/run/php/php8.2-fpm.sock"

def find_php_fpm_socket():
    """Locate the PHP-FPM unix socket, falling back to TCP."""
    sockets = sorted(glob.glob("/var/run/php/php*-fpm.sock"), reverse=True)
    if sockets:
        return sockets[0]
    
    # Fallback using our new probe
    probe = detect_webserver_php_socket()
    if os.path.isfile(probe):
        return probe
    
    return "127.0.0.1:9000"


def get_php_version():
    """Return the installed PHP MAJOR.MINOR version string (e.g. '8.5'), or None.
    Used by build_php_packages() to construct versioned package names on Ubuntu.
    """
    result = core.run(["php", "-r", "echo PHP_MAJOR_VERSION.'.'.PHP_MINOR_VERSION;"])
    if result.returncode == 0:
        ver = result.stdout.strip()
        if ver and "." in ver:
            return ver
    return None


def build_php_packages(base_names):
    """Return a list of apt package names for PHP extensions."""
    status, _ = system.check_os_compatibility()
    if status != "ubuntu":
        # Debian (any codename) and all other OS — passthrough, no change.
        return base_names

    ver = get_php_version()
    if not ver:
        # Ubuntu but PHP not yet installed — let apt resolve the version.
        return base_names

    versioned = []
    try:
        ver_num = float(ver)
    except ValueError:
        ver_num = 0.0

    for pkg in base_names:
        if pkg == "php-imap" and ver_num >= 8.4:
            continue
        if pkg == "php":
            versioned.append(f"php{ver}")
        elif pkg.startswith("php-"):
            versioned.append(f"php{ver}-{pkg[4:]}")
        else:
            versioned.append(pkg)
    return versioned


def nginx_lemp_http_vhost(domain, docroot, fpm_socket):
    fpm = f"unix:{fpm_socket}" if fpm_socket.startswith("/") else fpm_socket
    return f"""server {{
    listen 80;
    server_name {domain} www.{domain};

    root {docroot};
    index index.php index.html;

    location / {{
        try_files $uri $uri/ =404;
    }}

    location ~ \\.php$ {{
        include snippets/fastcgi-php.conf;
        fastcgi_pass {fpm};
    }}

    location ~ /\\.ht {{
        deny all;
    }}
}}
"""


def nginx_lemp_https_vhost(domain, docroot, cert, key, fpm_socket):
    fpm = f"unix:{fpm_socket}" if fpm_socket.startswith("/") else fpm_socket
    return f"""server {{
    listen 80;
    server_name {domain} www.{domain};
    return 301 https://$host$request_uri;
}}

server {{
    listen 443 ssl;
    server_name {domain} www.{domain};

    root {docroot};
    index index.php index.html;

    ssl_certificate     {cert};
    ssl_certificate_key {key};
    ssl_protocols       TLSv1.2 TLSv1.3;
    ssl_ciphers         HIGH:!aNULL:!MD5;

    location / {{
        try_files $uri $uri/ =404;
    }}

    location ~ \\.php$ {{
        include snippets/fastcgi-php.conf;
        fastcgi_pass {fpm};
    }}

    location ~ /\\.ht {{
        deny all;
    }}
}}
"""

def pick_nginx_sites(show_enabled=True, show_disabled=True):
    """Numbered picker for Nginx sites. Returns list of selected domains."""
    if not os.path.exists(core.NGINX_SITES_AVAILABLE):
        core.warn("Nginx sites-available directory not found.")
        return []

    sites = []

    for file in sorted(os.listdir(core.NGINX_SITES_AVAILABLE)):
        if not file.endswith(".conf"):
            continue

        domain  = file[:-5]
        enabled = nginx_site_enabled(domain)

        if enabled and not show_enabled:
            continue
        if not enabled and not show_disabled:
            continue

        sites.append((domain, enabled))

    if not sites:
        core.warn("No Nginx sites found.")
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

    raw = input("  Select (e.g. 1, 1-3, 1,2,3 or all): ").strip().lower()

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

def create_nginx_http_site():
    core.menu_header("Create Nginx HTTP Site")

    if not ensure_nginx():
        return

    domain = core.ask_domain()
    if not domain:
        return

    docroot = core.ask_docroot("Document root", default=f"/var/www/{domain}")

    core.step("Creating document root...")
    apache.create_docroot(docroot, domain)
    apache_sites.ask_for_custom_site_files(docroot)

    core.step("Writing Nginx vhost config...")
    path = write_nginx_vhost(domain, nginx_http_vhost(domain, docroot))

    core.step("Validating Nginx config...")
    ok_n, msg_n = validate_nginx()

    if not ok_n:
        os.remove(path)
        core.err(f"Nginx config error:\n{msg_n}")
        return

    nginx_enable_site(domain)
    sitemeta.save_site_meta(domain, "static", docroot, web_server="nginx")
    reload_nginx()
    core.apply_reloads()

    core.ok(f"Nginx HTTP site created: {domain}")
    core.info(f"Config: {path}")


def create_nginx_https_self_signed():
    core.menu_header("Create Nginx HTTPS Site (Self-Signed)")

    if not ensure_nginx():
        return

    domain = core.ask_domain()
    if not domain:
        return

    core.step("Generating self-signed certificate...")
    cert, key, ssl_err = apache.make_self_signed(domain)

    if ssl_err:
        core.err(f"SSL error: {ssl_err}")
        return

    core.ok("Certificate generated.")

    docroot = core.ask_docroot("Document root", default=f"/var/www/{domain}")

    core.step("Creating document root...")
    apache.create_docroot(docroot, domain)
    apache_sites.ask_for_custom_site_files(docroot)

    core.step("Writing Nginx vhost config...")
    path = write_nginx_vhost(domain, nginx_https_vhost(domain, docroot, cert, key))

    core.step("Validating Nginx config...")
    ok_n, msg_n = validate_nginx()

    if not ok_n:
        os.remove(path)
        core.err(f"Nginx config error:\n{msg_n}")
        return

    nginx_enable_site(domain)
    sitemeta.save_site_meta(domain, "static", docroot, web_server="nginx")
    reload_nginx()
    core.apply_reloads()

    core.ok(f"Nginx HTTPS site created: {domain}")
    core.info(f"Certificate: {cert}")
    core.info(f"Config: {path}")


def create_nginx_https_existing():
    core.menu_header("Create Nginx HTTPS Site (Existing Cert)")

    if not ensure_nginx():
        return

    domain = core.ask_domain()
    if not domain:
        return

    cert = input("  Certificate path: ").strip()
    key  = input("  Key path: ").strip()

    if not os.path.isfile(cert):
        core.err("Certificate not found.")
        return

    if not os.path.isfile(key):
        core.err("Key not found.")
        return

    docroot = core.ask_docroot("Document root", default=f"/var/www/{domain}")

    core.step("Creating document root...")
    apache.create_docroot(docroot, domain)
    apache_sites.ask_for_custom_site_files(docroot)

    core.step("Writing Nginx vhost config...")
    path = write_nginx_vhost(domain, nginx_https_vhost(domain, docroot, cert, key))

    core.step("Validating Nginx config...")
    ok_n, msg_n = validate_nginx()

    if not ok_n:
        os.remove(path)
        core.err(f"Nginx config error:\n{msg_n}")
        return

    nginx_enable_site(domain)
    sitemeta.save_site_meta(domain, "static", docroot, web_server="nginx")
    reload_nginx()
    core.apply_reloads()

    core.ok(f"Nginx HTTPS site created: {domain}")
    core.info(f"Config: {path}")


def list_nginx_sites():
    core.menu_header("Nginx Sites")

    if not os.path.exists(core.NGINX_SITES_AVAILABLE):
        core.warn("Nginx sites-available not found.")
        return

    found = False

    for file in sorted(os.listdir(core.NGINX_SITES_AVAILABLE)):
        if not file.endswith(".conf"):
            continue

        domain  = file[:-5]
        enabled = nginx_site_enabled(domain)
        found   = True
        status  = (
            f"{C.GREEN}enabled{C.RESET}"
            if enabled
            else f"{C.DIM}disabled{C.RESET}"
        )
        meta     = sitemeta.get_site_meta(domain)
        type_lbl = sitemeta.site_type_label(domain)

        print(f"  {C.BOLD}{domain}{C.RESET} [{status}] {type_lbl}")

        if meta:
            docroot = meta.get("docroot", "")
            created = meta.get("created", "")
            dns     = "DNS" if meta.get("dns") else "no DNS"
            print(f"    {C.DIM}Docroot: {docroot}   Created: {created}   {dns}{C.RESET}")

        print()

    if not found:
        core.warn("No Nginx sites found.")

    print()


def enable_nginx_existing_site():
    domains = pick_nginx_sites(show_enabled=False, show_disabled=True)
    if not domains:
        return

    for domain in domains:
        nginx_enable_site(domain)

    ok_n, msg_n = validate_nginx()
    if not ok_n:
        core.err(msg_n)
        return

    reload_nginx()
    core.apply_reloads()

    for domain in domains:
        core.ok(f"{domain} enabled.")


def disable_nginx_existing_site():
    domains = pick_nginx_sites(show_enabled=True, show_disabled=False)
    if not domains:
        return

    for domain in domains:
        nginx_disable_site(domain)

    ok_n, msg_n = validate_nginx()
    if not ok_n:
        core.err(msg_n)
        return

    reload_nginx()
    core.apply_reloads()

    for domain in domains:
        core.ok(f"{domain} disabled.")


def delete_nginx_site():
    domains = pick_nginx_sites()
    if not domains:
        return

    print(f"\n{C.YELLOW}  WARNING — will delete:{C.RESET}")
    for d in domains:
        print(f"    - {d}")

    if not core.prompt_confirm(f"{C.YELLOW}Delete these Nginx sites?{C.RESET}"):
        core.warn("Cancelled.")
        return

    remove_files = "yes" if core.prompt_confirm("Delete document roots too?") else "no"

    for domain in domains:
        meta    = sitemeta.get_site_meta(domain)
        conf    = f"{core.NGINX_SITES_AVAILABLE}/{domain}.conf"
        docroot = meta.get("docroot", f"/var/www/{domain}") if meta else f"/var/www/{domain}"

        # LEMP: drop DB
        if meta and meta.get("type") == "lemp":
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

        nginx_disable_site(domain)

        if os.path.isfile(conf):
            os.remove(conf)

        if remove_files == "yes" and os.path.exists(docroot):
            shutil.rmtree(docroot)

        sitemeta.delete_site_meta(domain)
        core.ok(f"{domain} deleted.")

    ok_n, msg_n = validate_nginx()
    if not ok_n:
        core.err(msg_n)
        return

    reload_nginx()
    core.apply_reloads()
