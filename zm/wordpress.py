from __future__ import annotations

import os
import re
from pathlib import Path

from . import apache as apache_mod
from . import apache_sites
from . import core
from . import dns
from . import mariadb as mariadb_mod
from . import network
from . import nginx
from . import nginx_sites
from . import proxy_sites
from . import sitemeta
from . import system
from .constants import C
import contextlib


#  WordPress Site

def _install_wordpress(domain, docroot, db_name, db_user, db_pass, web_server="apache"):
    """Download and configure WordPress into docroot."""
    import urllib.request, tarfile, shutil

    wp_tar = "/tmp/wordpress.tar.gz"
    core.step("Downloading WordPress...")
    try:
        urllib.request.urlretrieve("https://wordpress.org/latest.tar.gz", wp_tar)
    except Exception as e:
        core.err(f"Download failed: {e}")
        return False

    core.step("Extracting WordPress...")
    try:
        with tarfile.open(wp_tar, "r:gz") as tar:
            tar.extractall("/tmp/")
        Path(docroot).mkdir(parents=True, exist_ok=True)
        for item in Path("/tmp/wordpress").iterdir():
            dest = Path(docroot) / item.name
            if dest.exists():
                if dest.is_dir(): shutil.rmtree(dest)
                else: dest.unlink()
            shutil.move(str(item), str(dest))
    except Exception as e:
        core.err(f"Extract failed: {e}")
        return False
    finally:
        with contextlib.suppress(BaseException): os.remove(wp_tar)
        with contextlib.suppress(BaseException): shutil.rmtree("/tmp/wordpress", ignore_errors=True)

    # Write wp-config.php
    wp_config_src = Path(docroot) / "wp-config-sample.php"
    wp_config_dst = Path(docroot) / "wp-config.php"
    if wp_config_src.exists():
        cfg = wp_config_src.read_text()
        cfg = cfg.replace("database_name_here", db_name)
        cfg = cfg.replace("username_here", db_user)
        cfg = cfg.replace("password_here", db_pass)
        cfg = cfg.replace("localhost", "localhost")
        wp_config_dst.write_text(cfg)
        core.ok("wp-config.php configured.")
    else:
        core.warn("wp-config-sample.php not found; configure wp-config.php manually.")

    core.run(["chown", "-R", "www-data:www-data", docroot])
    core.run(["chmod", "-R", "755", docroot])
    core.ok("WordPress files extracted and configured.")
    return True


def create_apache_wordpress_site():
    core.menu_header("Create WordPress Site (Apache)")
    if not mariadb_mod.ensure_mariadb():
        return
    if not nginx.ensure_nginx():
        return
    domain = core.ask_domain()
    if not domain: return
    docroot = f"/var/www/{domain}"

    dns_choice = input("  Create DNS zones for this site? (y/N): ").strip().lower()
    create_dns = (dns_choice == "y")
    ip = None
    if create_dns:
        ip = core.prompt_for_ip("Server IP")
        if not ip:
            core.err("IP address required for DNS.")
            return
    else:
        ip = core.detect_server_ip()

    default_db = re.sub(r"[^a-zA-Z0-9_]", "_", domain.split(".")[0])
    db_name = core.ask_db_name("Database name", default_db)
    db_user = core.ask_db_user("Database user", f"{default_db}_user")
    db_pass = input("  Database password: ").strip()
    if not db_pass:
        core.err("Password is required.")
        return

    # Create DB
    r = core.run(["mysql", "-uroot", "-e",
             f"CREATE DATABASE IF NOT EXISTS `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"])
    if r.returncode != 0: core.err(f"DB creation failed: {r.stderr.strip()}")
    else: core.ok(f"Database '{db_name}' ready.")
    core.run(["mysql", "-uroot", "-e",
         f"CREATE USER IF NOT EXISTS '{db_user}'@'localhost' IDENTIFIED BY '{db_pass}';"])
    core.run(["mysql", "-uroot", "-e",
         f"GRANT ALL PRIVILEGES ON `{db_name}`.* TO '{db_user}'@'localhost'; FLUSH PRIVILEGES;"])
    core.ok(f"DB user '{db_user}' created.")

    # Ensure PHP
    core.step("Installing PHP and Apache module...")
    r = core.run(["apt-get", "install", "-y", "--no-install-recommends",
         "php", "php-mysql", "php-curl", "php-gd", "php-mbstring",
         "php-xml", "php-zip", "libapache2-mod-php"])
    if r.returncode != 0:
        core.err(f"Failed to install PHP packages:\n{r.stderr}")
        return
    apache_mod.configure_apache_ports()

    # Download WordPress
    if not _install_wordpress(domain, docroot, db_name, db_user, db_pass, "apache"):
        return

    # VHost
    vhost = f"""<VirtualHost *:8080>
    ServerName {domain}
    ServerAlias www.{domain}
    DocumentRoot {docroot}

    <Directory {docroot}>
        AllowOverride All
        Require all granted
    </Directory>

    ErrorLog ${{APACHE_LOG_DIR}}/{domain}-error.log
    CustomLog ${{APACHE_LOG_DIR}}/{domain}-access.log combined
</VirtualHost>
"""
    apache_mod.write_vhost(domain, vhost)
    core.run(["/usr/sbin/a2enmod", "rewrite"])
    apache_mod.enable_site(domain)
    ok_a, msg_a = apache_mod.validate_apache()
    if not ok_a:
        core.err(f"Apache config error: {msg_a}")
        return
    apache_mod.reload_apache()

    # Optional DNS
    fwd_file = rev_file = None
    if create_dns and ip:
        fwd_file = f"/etc/bind/db.{domain}"
        rev_file  = dns.reverse_zone_file(ip)
        if not dns.zone_exists(domain):
            dns.write_forward_zone(domain, ip, fwd_file)
            dns.add_zone_to_conf(domain, fwd_file)
            core.ok(f"Forward zone created: {fwd_file}")
        if not dns.zone_exists(dns.reverse_zone_name(ip)):
            dns.write_reverse_zone(domain, ip, rev_file)
            dns.add_zone_to_conf(dns.reverse_zone_name(ip), rev_file)
            core.ok(f"Reverse zone created: {rev_file}")
        dns.reload_bind9()

    sitemeta.save_site_meta(domain, "wordpress", docroot, db_name=db_name, db_user=db_user, web_server="apache", dns=create_dns)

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

    # Restart related services
    core.step("Restarting related services...")
    core.run(["systemctl", "restart", "mariadb"])
    core.ok("MariaDB restarted.")
    core.run(["systemctl", "restart", "apache2"])
    core.ok("Apache2 restarted.")
    if create_dns:
        core.run(["systemctl", "restart", network.get_bind9_service_name()])
        core.ok("BIND9 restarted.")
    print(f"\n{C.BOLD}{'─' * 35}{C.RESET}")
    print(f"  {C.BOLD}Site:{C.RESET}         {C.GREEN}{domain}{C.RESET}")
    print(f"  Docroot:      {docroot}")
    print(f"  Apache conf:  /etc/apache2/sites-available/{domain}.conf")
    print(f"  Database:     {db_name}")
    print(f"  DB User:      {db_user}")
    if create_dns and fwd_file:
        print(f"  Forward zone: {fwd_file}")
        print(f"  Reverse zone: {rev_file}")
        print(f"  {C.BOLD}URL:{C.RESET}          {C.CYAN}http://{domain}{C.RESET}")
    else:
        print(f"  DNS:          {C.DIM}not created{C.RESET}")
        print(f"  {C.BOLD}URL (IP):{C.RESET}     {C.CYAN}http://{ip}{C.RESET}")
        print(f"  {C.DIM}To use the domain, add to your PC hosts file:{C.RESET}")
        print(f"  {C.YELLOW}  {ip}  {domain}{C.RESET}")
    print(f"  {C.DIM}Open in browser to complete WordPress setup wizard.{C.RESET}")
    print(f"{C.BOLD}{'─' * 35}{C.RESET}")
    input("\n  Press Enter to continue...")


def create_nginx_wordpress_site():
    core.menu_header("Create WordPress Site (Nginx)")
    if not nginx.ensure_nginx():
        return
    if not mariadb_mod.ensure_mariadb():
        return
    domain = core.ask_domain()
    if not domain: return
    docroot = f"/var/www/{domain}"

    dns_choice = input("  Create DNS zones for this site? (y/N): ").strip().lower()
    create_dns = (dns_choice == "y")
    ip = None
    if create_dns:
        ip = core.prompt_for_ip("Server IP")
        if not ip:
            core.err("IP address required for DNS.")
            return
    else:
        ip = core.detect_server_ip()

    default_db = re.sub(r"[^a-zA-Z0-9_]", "_", domain.split(".")[0])
    db_name = core.ask_db_name("Database name", default_db)
    db_user = core.ask_db_user("Database user", f"{default_db}_user")
    db_pass = input("  Database password: ").strip()
    if not db_pass:
        core.err("Password is required.")
        return

    r = core.run(["mysql", "-uroot", "-e",
             f"CREATE DATABASE IF NOT EXISTS `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"])
    if r.returncode != 0: core.err(f"DB creation failed: {r.stderr.strip()}")
    else: core.ok(f"Database '{db_name}' ready.")
    core.run(["mysql", "-uroot", "-e",
         f"CREATE USER IF NOT EXISTS '{db_user}'@'localhost' IDENTIFIED BY '{db_pass}';"])
    core.run(["mysql", "-uroot", "-e",
         f"GRANT ALL PRIVILEGES ON `{db_name}`.* TO '{db_user}'@'localhost'; FLUSH PRIVILEGES;"])
    core.ok(f"DB user '{db_user}' created.")

    fpm_socket = nginx.find_php_fpm_socket()
    if fpm_socket == "127.0.0.1:9000":  # Means unix socket not found
        rc, stderr = core.run_live(["apt-get", "install", "-y", "--no-install-recommends",
                  "php-fpm", "php-mysql", "php-curl", "php-gd",
                  "php-mbstring", "php-xml", "php-zip"])
        if rc != 0:
            core.err(f"Failed to install PHP-FPM packages:\n{stderr}")
            return
                  
        core.step("Starting PHP-FPM...")
        import glob as _glob
        fpm_services = _glob.glob("/lib/systemd/system/php*-fpm.service")
        if fpm_services:
            fpm_svc = os.path.basename(fpm_services[0])[:-8]
            core.run(["systemctl", "enable", "--now", fpm_svc])
            core.ok(f"PHP-FPM ({fpm_svc}): {core.service_status(fpm_svc)}")
        else:
            core.run(["systemctl", "enable", "--now", "php-fpm"])
            core.ok("PHP-FPM started.")
            
        fpm_socket = nginx.find_php_fpm_socket()
        if fpm_socket == "127.0.0.1:9000":
            codename = system.detect_codename()
            if codename == "bullseye":
                fpm_socket = "/run/php/php7.4-fpm.sock"
            elif codename == "trixie":
                fpm_socket = "/run/php/php8.3-fpm.sock"
            else:
                # bookworm (default/reference)
                fpm_socket = "/run/php/php8.2-fpm.sock"
    if not _install_wordpress(domain, docroot, db_name, db_user, db_pass, "nginx"):
        return

    fpm_ref = f"unix:{fpm_socket}" if fpm_socket.startswith("/") else fpm_socket
    vhost = f"""server {{
    listen 80;
    server_name {domain} www.{domain};
    root {docroot};
    index index.php index.html;

    location / {{
        try_files $uri $uri/ /index.php?$args;
    }}

    location ~ \\.php$ {{
        include snippets/fastcgi-php.conf;
        fastcgi_pass {fpm_ref};
    }}

    location ~ /\\.ht {{
        deny all;
    }}

    access_log /var/log/nginx/{domain}-access.log;
    error_log  /var/log/nginx/{domain}-error.log;
}}
"""
    nginx.write_nginx_vhost(domain, vhost)
    nginx.nginx_enable_site(domain)
    ok_n, msg_n = nginx.validate_nginx()
    if not ok_n:
        core.err(f"Nginx config error: {msg_n}")
        nginx.nginx_disable_site(domain)
        return
    nginx.reload_nginx()

    # Optional DNS
    fwd_file = rev_file = None
    if create_dns and ip:
        fwd_file = f"/etc/bind/db.{domain}"
        rev_file  = dns.reverse_zone_file(ip)
        if not dns.zone_exists(domain):
            dns.write_forward_zone(domain, ip, fwd_file)
            dns.add_zone_to_conf(domain, fwd_file)
            core.ok(f"Forward zone created: {fwd_file}")
        if not dns.zone_exists(dns.reverse_zone_name(ip)):
            dns.write_reverse_zone(domain, ip, rev_file)
            dns.add_zone_to_conf(dns.reverse_zone_name(ip), rev_file)
            core.ok(f"Reverse zone created: {rev_file}")
        dns.reload_bind9()

    sitemeta.save_site_meta(domain, "wordpress", docroot, db_name=db_name, db_user=db_user, web_server="nginx", dns=create_dns)

    # Restart related services
    core.step("Restarting related services...")
    core.run(["systemctl", "restart", "mariadb"])
    core.ok("MariaDB restarted.")
    core.run(["systemctl", "restart", "nginx"])
    core.ok("Nginx restarted.")
    if create_dns:
        core.run(["systemctl", "restart", network.get_bind9_service_name()])
        core.ok("BIND9 restarted.")
    print(f"\n{C.BOLD}{'─' * 35}{C.RESET}")
    print(f"  {C.BOLD}Site:{C.RESET}         {C.GREEN}{domain}{C.RESET}")
    print(f"  Docroot:      {docroot}")
    print(f"  Nginx conf:   /etc/nginx/sites-available/{domain}.conf")
    print(f"  Database:     {db_name}")
    print(f"  DB User:      {db_user}")
    if create_dns and fwd_file:
        print(f"  Forward zone: {fwd_file}")
        print(f"  Reverse zone: {rev_file}")
        print(f"  {C.BOLD}URL:{C.RESET}          {C.CYAN}http://{domain}{C.RESET}")
    else:
        print(f"  DNS:          {C.DIM}not created{C.RESET}")
        print(f"  {C.BOLD}URL (IP):{C.RESET}     {C.CYAN}http://{ip}{C.RESET}")
        print(f"  {C.DIM}To use the domain, add to your PC hosts file:{C.RESET}")
        print(f"  {C.YELLOW}  {ip}  {domain}{C.RESET}")
    print(f"  {C.DIM}Open in browser to complete WordPress setup wizard.{C.RESET}")
    print(f"{C.BOLD}{'─' * 35}{C.RESET}")
    input("\n  Press Enter to continue...")


def wordpress_apache_menu():
    while True:
        core.menu_header("WordPress Site (Apache)")
        print("1. Create WordPress site")
        print("2. Delete site")
        print("3. List sites")
        print("0. Back")
        choice = input("  \nChoice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue
        if choice == "1":   create_apache_wordpress_site()
        elif choice == "2": apache_sites.delete_apache_site()
        elif choice == "3": apache_sites.list_apache_sites()
        elif choice == "0": break
        else: core.warn("Invalid choice.")


def wordpress_nginx_menu():
    while True:
        core.menu_header("WordPress Site (Nginx)")
        print("1. Create WordPress site")
        print("2. Delete site")
        print("3. List sites")
        print("0. Back")
        choice = input("  \nChoice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue
        if choice == "1":   create_nginx_wordpress_site()
        elif choice == "2": nginx.delete_nginx_site()
        elif choice == "3": nginx.list_nginx_sites()
        elif choice == "0": break
        else: core.warn("Invalid choice.")


#  Let's Encrypt SSL Site

def _ensure_certbot(web_server="apache"):
    plugin = "python3-certbot-apache" if web_server == "apache" else "python3-certbot-nginx"
    if not (core.is_installed("certbot") and core.is_installed(plugin)):
        core.info("Installing Certbot...")
        core.run_live(["apt-get", "install", "-y", "certbot", plugin])


def create_apache_letsencrypt_site():
    core.menu_header("Create Let's Encrypt SSL Site (Apache)")
    domain = core.ask_domain()
    if not domain: return
    email = input("  Admin email for Let's Encrypt: ").strip()
    if not email:
        core.err("Email is required for Let's Encrypt.")
        return
    docroot = f"/var/www/{domain}"
    apache_mod.create_docroot(docroot, domain)
    content = apache_mod.http_vhost(domain, docroot)
    apache_mod.write_vhost(domain, content)
    apache_mod.enable_site(domain)
    apache_mod.reload_apache()
    _ensure_certbot("apache")
    core.step("Running Certbot...")
    r = core.run(["certbot", "--apache", "-d", domain, "-d", f"www.{domain}",
             "--non-interactive", "--agree-tos", "-m", email, "--redirect"])
    if r.returncode == 0:
        core.ok(f"SSL certificate issued for {domain}.")
        core.ok(f"Site: https://{domain}")
        core.run(["systemctl", "enable", "certbot.timer"])
        core.ok("Auto-renewal enabled via certbot.timer.")
    else:
        core.warn("Certbot failed. Make sure the domain points to this server's public IP.")
        core.warn("The HTTP site is still active at http://" + domain)
        if r.stderr: print(f"  {C.DIM}{r.stderr.strip()}{C.RESET}")
    sitemeta.save_site_meta(domain, "letsencrypt", docroot, web_server="apache", dns=False)
    input("\n  Press Enter to continue...")


def create_nginx_letsencrypt_site():
    core.menu_header("Create Let's Encrypt SSL Site (Nginx)")
    domain = core.ask_domain()
    if not domain: return
    email = input("  Admin email for Let's Encrypt: ").strip()
    if not email:
        core.err("Email is required for Let's Encrypt.")
        return
    docroot = f"/var/www/{domain}"
    apache_mod.create_docroot(docroot, domain)
    content = nginx.nginx_http_vhost(domain, docroot)
    nginx.write_nginx_vhost(domain, content)
    nginx.nginx_enable_site(domain)
    nginx.reload_nginx()
    _ensure_certbot("nginx")
    core.step("Running Certbot...")
    r = core.run(["certbot", "--nginx", "-d", domain, "-d", f"www.{domain}",
             "--non-interactive", "--agree-tos", "-m", email, "--redirect"])
    if r.returncode == 0:
        core.ok(f"SSL certificate issued for {domain}.")
        core.ok(f"Site: https://{domain}")
        core.run(["systemctl", "enable", "certbot.timer"])
        core.ok("Auto-renewal enabled via certbot.timer.")
    else:
        core.warn("Certbot failed. Make sure the domain points to this server's public IP.")
        core.warn("The HTTP site is still active at http://" + domain)
        if r.stderr: print(f"  {C.DIM}{r.stderr.strip()}{C.RESET}")
    sitemeta.save_site_meta(domain, "letsencrypt", docroot, web_server="nginx", dns=False)
    input("\n  Press Enter to continue...")


def letsencrypt_apache_menu():
    while True:
        core.menu_header("Let's Encrypt SSL Site (Apache)")
        print("1. Create SSL site")
        print("2. Renew all certificates")
        print("3. Delete site")
        print("4. List sites")
        print("0. Back")
        choice = input("  \nChoice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue
        if choice == "1":   create_apache_letsencrypt_site()
        elif choice == "2":
            core.step("Renewing all certificates...")
            r = core.run(["certbot", "renew"])
            core.ok("Renewal complete.") if r.returncode == 0 else core.err("Renewal failed.")
            input("\n  Press Enter to continue...")
        elif choice == "3": apache_sites.delete_apache_site()
        elif choice == "4": apache_sites.list_apache_sites()
        elif choice == "0": break
        else: core.warn("Invalid choice.")


def letsencrypt_nginx_menu():
    while True:
        core.menu_header("Let's Encrypt SSL Site (Nginx)")
        print("1. Create SSL site")
        print("2. Renew all certificates")
        print("3. Delete site")
        print("4. List sites")
        print("0. Back")
        choice = input("  \nChoice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue
        if choice == "1":   create_nginx_letsencrypt_site()
        elif choice == "2":
            core.step("Renewing all certificates...")
            r = core.run(["certbot", "renew"])
            core.ok("Renewal complete.") if r.returncode == 0 else core.err("Renewal failed.")
            input("\n  Press Enter to continue...")
        elif choice == "3": nginx.delete_nginx_site()
        elif choice == "4": nginx.list_nginx_sites()
        elif choice == "0": break
        else: core.warn("Invalid choice.")


#  Make Site sub-menu (formerly main menu)

def apache_site_menu():
    while True:
        apache  = core.service_status("apache2")
        mariadb = core.service_status("mariadb")

        core.menu_header("Apache")
        print(f"  Apache2: {apache}   MariaDB: {mariadb}")
        core.menu_separator()
        print("1. Full Site (Apache + DNS)")
        print("2. LAMP Site (Apache + PHP + MariaDB + DNS)")
        print("3. WordPress Site")
        print("4. Reverse Proxy Site")
        print("5. Static Site (No DNS)")
        print("6. Let's Encrypt SSL Site {WIP}")
        print("0. Back")

        choice = input("  \nChoice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue

        if choice == "1":   apache_sites.full_site_menu()
        elif choice == "2": apache_sites.lamp_site_menu()
        elif choice == "3": wordpress_apache_menu()
        elif choice == "4": proxy_sites.reverse_proxy_apache_menu()
        elif choice == "5": proxy_sites.static_apache_menu()
        elif choice == "6": letsencrypt_apache_menu()
        elif choice == "0": break
        else: core.warn("Invalid choice.")


def make_site_menu():
    while True:
        core.menu_header("Make Site")
        print("1. Apache")
        print("2. Nginx")
        print("3. BIND9 Zone Manager")
        print("0. Back")

        choice = input("  \nChoice: ").strip()

        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue

        if choice == "1":
            apache_site_menu()
        elif choice == "2":
            nginx_sites.nginx_site_menu()
        elif choice == "3":
            proxy_sites.bind9_menu()
        elif choice == "0":
            break
        else:
            core.warn("Invalid choice.")
