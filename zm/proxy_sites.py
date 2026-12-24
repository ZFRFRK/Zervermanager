from __future__ import annotations

import os

from . import apache
from . import apache_sites
from . import core
from . import dns
from . import nginx
from . import sitemeta


def bind9_menu():
    while True:
        core.menu_header("BIND9 Zone Manager")
        print("1.  Create forward zone")
        print("2.  Create reverse zone")
        print("3.  Create forward + reverse zones")
        print("4.  List zones")
        print("5.  Delete zone")
        print("6.  Test DNS (dig)")
        print("7.  Config test")
        print("8.  Reload BIND9")
        print("9.  Add MX record")
        print("10. Remove MX record")
        print("11. List MX records")
        print("0.  Back")

        choice = input("  \nChoice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue

        if choice == "1":
            apache_sites.create_forward_zone()
        elif choice == "2":
            apache_sites.create_reverse_zone()
        elif choice == "3":
            apache_sites.create_both_zones()
        elif choice == "4":
            apache_sites.list_zones()
        elif choice == "5":
            apache_sites.delete_zone()
        elif choice == "6":
            apache_sites.test_dns()
        elif choice == "7":
            ok_b, msg_b = dns.validate_bind9()
            core.ok(msg_b) if ok_b else core.err(msg_b)
        elif choice == "8":
            apache_sites.manual_reload_bind9()
        elif choice == "9":
            apache_sites.add_mx_record()
        elif choice == "10":
            apache_sites.remove_mx_record()
        elif choice == "11":
            apache_sites.list_mx_records()
        elif choice == "0":
            break
        else:
            core.warn("Invalid choice.")


#  Static Site (No DNS)

def create_apache_static_site():
    core.menu_header("Create Static Site (Apache, No DNS)")
    domain = core.ask_domain()
    if not domain: return
    docroot = f"/var/www/{domain}"
    apache.create_docroot(docroot, domain)
    content = apache.http_vhost(domain, docroot)
    apache.write_vhost(domain, content)
    apache.enable_site(domain)
    ok_a, msg_a = apache.validate_apache()
    if not ok_a:
        core.err(f"Apache config error: {msg_a}")
        apache.disable_site_cmd(domain)
        return
    apache.reload_apache()
    sitemeta.save_site_meta(domain, "static", docroot, web_server="apache", dns=False)
    core.ok(f"Static site created: http://{domain}")
    print(f"  Document root: {docroot}")
    input("\n  Press Enter to continue...")


def create_nginx_static_site():
    core.menu_header("Create Static Site (Nginx, No DNS)")
    domain = core.ask_domain()
    if not domain: return
    docroot = f"/var/www/{domain}"
    apache.create_docroot(docroot, domain)
    content = nginx.nginx_http_vhost(domain, docroot)
    nginx.write_nginx_vhost(domain, content)
    nginx.nginx_enable_site(domain)
    ok_n, msg_n = nginx.validate_nginx()
    if not ok_n:
        core.err(f"Nginx config error: {msg_n}")
        nginx.nginx_disable_site(domain)
        return
    nginx.reload_nginx()
    sitemeta.save_site_meta(domain, "static", docroot, web_server="nginx", dns=False)
    core.ok(f"Static site created: http://{domain}")
    print(f"  Document root: {docroot}")
    input("\n  Press Enter to continue...")


def static_apache_menu():
    while True:
        core.menu_header("Static Site (Apache, No DNS)")
        print("1. Create site")
        print("2. Delete site")
        print("3. Enable site")
        print("4. Disable site")
        print("5. List sites")
        print("0. Back")
        choice = input("  \nChoice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue
        if choice == "1":   create_apache_static_site()
        elif choice == "2": apache_sites.delete_apache_site()
        elif choice == "3": apache_sites.enable_existing_site()
        elif choice == "4": apache_sites.disable_site()
        elif choice == "5": apache_sites.list_apache_sites()
        elif choice == "0": break
        else: core.warn("Invalid choice.")


def static_nginx_menu():
    while True:
        core.menu_header("Static Site (Nginx, No DNS)")
        print("1. Create site")
        print("2. Delete site")
        print("3. Enable site")
        print("4. Disable site")
        print("5. List sites")
        print("0. Back")
        choice = input("  \nChoice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue
        if choice == "1":   create_nginx_static_site()
        elif choice == "2": nginx.delete_nginx_site()
        elif choice == "3": nginx.enable_nginx_existing_site()
        elif choice == "4": nginx.disable_nginx_existing_site()
        elif choice == "5": nginx.list_nginx_sites()
        elif choice == "0": break
        else: core.warn("Invalid choice.")


#  Reverse Proxy Site

def create_apache_reverse_proxy():
    core.menu_header("Create Reverse Proxy Site (Apache)")
    domain = core.ask_domain()
    if not domain: return
    
    dns_choice = input("  Create DNS zones for this site? (y/N): ").strip().lower()
    create_dns = (dns_choice == "y")

    ip = None
    if create_dns:
        ip = core.prompt_for_ip("Server IP")
        if not ip:
            create_dns = False

    target = input("  Proxy target [localhost:3000]: ").strip()
    if not target:
        target = "localhost:3000"
    if not target.startswith("http://") and not target.startswith("https://"):
        target = "http://" + target
    core.run(["/usr/sbin/a2enmod", "proxy"])
    core.run(["/usr/sbin/a2enmod", "proxy_http"])
    vhost = f"""<VirtualHost *:80>
    ServerName {domain}
    ServerAlias www.{domain}

    ProxyPreserveHost On
    ProxyPass / {target}/
    ProxyPassReverse / {target}/

    ErrorLog ${{APACHE_LOG_DIR}}/{domain}-error.log
    CustomLog ${{APACHE_LOG_DIR}}/{domain}-access.log combined
</VirtualHost>
"""
    apache.write_vhost(domain, vhost)
    apache.enable_site(domain)
    ok_a, msg_a = apache.validate_apache()
    if not ok_a:
        core.err(f"Apache config error: {msg_a}")
        apache.disable_site_cmd(domain)
        return
    apache.reload_apache()
    sitemeta.save_site_meta(domain, "proxy", target, web_server="apache", dns=create_dns)

    if create_dns:
        rev_zone = dns.reverse_zone_name(ip)
        fwd_file = f"{core.BIND_DIR}/db.{domain}"
        rev_file = dns.reverse_zone_file(ip)

        if dns.zone_exists(domain):
            core.warn(f"Forward zone {domain} already exists, skipping.")
        else:
            core.step("Writing forward zone...")
            dns.write_forward_zone(domain, ip, fwd_file)
            ok_z, msg_z = dns.validate_zone(domain, fwd_file)
            if not ok_z:
                os.remove(fwd_file)
                core.err(msg_z)
                return
            dns.add_zone_to_conf(domain, fwd_file)
            core.ok("Forward zone created.")

        if dns.zone_exists(rev_zone):
            core.warn(f"Reverse zone {rev_zone} already exists, skipping.")
        else:
            core.step("Writing reverse zone...")
            dns.write_reverse_zone(domain, ip, rev_file)
            ok_r, msg_r = dns.validate_zone(rev_zone, rev_file)
            if not ok_r:
                os.remove(rev_file)
                dns.remove_zone_from_conf(domain)
                core.err(msg_r)
                return
            dns.add_zone_to_conf(rev_zone, rev_file)
            core.ok("Reverse zone created.")

        ok_b, msg_b = dns.validate_bind9()
        if not ok_b:
            core.err(msg_b)
            return
        dns.reload_bind9()

    core.apply_reloads()

    core.ok(f"Reverse proxy created: http://{domain} -> {target}")
    input("\n  Press Enter to continue...")


def create_nginx_reverse_proxy():
    core.menu_header("Create Reverse Proxy Site (Nginx)")
    domain = core.ask_domain()
    if not domain: return

    dns_choice = input("  Create DNS zones for this site? (y/N): ").strip().lower()
    create_dns = (dns_choice == "y")

    ip = None
    if create_dns:
        ip = core.prompt_for_ip("Server IP")
        if not ip:
            create_dns = False
    target = input("  Proxy target [localhost:3000]: ").strip()
    if not target:
        target = "localhost:3000"
    if not target.startswith("http://") and not target.startswith("https://"):
        target = "http://" + target
    vhost = f"""server {{
    listen 80;
    server_name {domain} www.{domain};

    location / {{
        proxy_pass {target};
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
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
    sitemeta.save_site_meta(domain, "proxy", target, web_server="nginx", dns=create_dns)

    if create_dns:
        rev_zone = dns.reverse_zone_name(ip)
        fwd_file = f"{core.BIND_DIR}/db.{domain}"
        rev_file = dns.reverse_zone_file(ip)

        if dns.zone_exists(domain):
            core.warn(f"Forward zone {domain} already exists, skipping.")
        else:
            core.step("Writing forward zone...")
            dns.write_forward_zone(domain, ip, fwd_file)
            ok_z, msg_z = dns.validate_zone(domain, fwd_file)
            if not ok_z:
                os.remove(fwd_file)
                core.err(msg_z)
                return
            dns.add_zone_to_conf(domain, fwd_file)
            core.ok("Forward zone created.")

        if dns.zone_exists(rev_zone):
            core.warn(f"Reverse zone {rev_zone} already exists, skipping.")
        else:
            core.step("Writing reverse zone...")
            dns.write_reverse_zone(domain, ip, rev_file)
            ok_r, msg_r = dns.validate_zone(rev_zone, rev_file)
            if not ok_r:
                os.remove(rev_file)
                dns.remove_zone_from_conf(domain)
                core.err(msg_r)
                return
            dns.add_zone_to_conf(rev_zone, rev_file)
            core.ok("Reverse zone created.")

        ok_b, msg_b = dns.validate_bind9()
        if not ok_b:
            core.err(msg_b)
            return
        dns.reload_bind9()

    core.apply_reloads()

    core.ok(f"Reverse proxy created: http://{domain} -> {target}")
    if create_dns:
        print("  DNS:       created")
    input("\n  Press Enter to continue...")


def reverse_proxy_apache_menu():
    while True:
        core.menu_header("Reverse Proxy (Apache)")
        print("1. Create reverse proxy")
        print("2. Delete site")
        print("3. List sites")
        print("0. Back")
        choice = input("  \nChoice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue
        if choice == "1":   create_apache_reverse_proxy()
        elif choice == "2": apache_sites.delete_apache_site()
        elif choice == "3": apache_sites.list_apache_sites()
        elif choice == "0": break
        else: core.warn("Invalid choice.")


def reverse_proxy_nginx_menu():
    while True:
        core.menu_header("Reverse Proxy (Nginx)")
        print("1. Create reverse proxy")
        print("2. Delete site")
        print("3. List sites")
        print("0. Back")
        choice = input("  \nChoice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue
        if choice == "1":   create_nginx_reverse_proxy()
        elif choice == "2": nginx.delete_nginx_site()
        elif choice == "3": nginx.list_nginx_sites()
        elif choice == "0": break
        else: core.warn("Invalid choice.")
