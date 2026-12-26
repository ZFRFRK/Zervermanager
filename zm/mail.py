from __future__ import annotations

from . import dkim

import glob
import os
import re
import shutil
import subprocess

from . import apache
from . import apache_sites
from . import core
from . import dns
from . import nginx
from . import system
from .constants import C
import contextlib


#  Front door: nginx (:80) → Apache (:8080)   — used by webmail and phpMyAdmin
# configure_apache_ports() moves Apache to 8080 and nginx owns port 80. Anything Apache
# serves therefore needs (a) an Apache vhost on *:8080 and (b) an nginx server block that
# proxies to it. Installers that skip either one are unreachable on port 80.

FRONT_DOOR_MARK = "# zervermanager: front-door proxy"
PMA_SNIPPET     = "/etc/nginx/snippets/zm-phpmyadmin.conf"
PMA_INCLUDE     = "include snippets/zm-phpmyadmin.conf;  # zervermanager"


def apache_on_backend_port():
    """True once Apache has been moved to 8080 (so nginx owns port 80)."""
    try:
        with open("/etc/apache2/ports.conf") as f:
            return bool(re.search(r"^\s*Listen\s+(?:\S+:)?8080\b", f.read(), re.MULTILINE))
    except OSError:
        return False


def nginx_front_door_vhost(domain, tag=""):
    label = f" ({tag})" if tag else ""
    return f"""{FRONT_DOOR_MARK}{label}
server {{
    listen 80;
    server_name {domain};
    client_max_body_size 64m;

    location / {{
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }}
}}
"""


def _nginx_default_server_file():
    """Config file holding nginx's catch-all (default_server) block, or None."""
    listen_re = re.compile(r"^\s*listen\s+[^;\n]*\bdefault_server\b", re.MULTILINE)
    candidates = [os.path.realpath(f"{core.NGINX_SITES_ENABLED}/default")]
    r = core.run(["/usr/sbin/nginx", "-T"])                      # where else is default_server declared?
    if r.returncode == 0:
        current = None
        for line in r.stdout.splitlines():
            m = re.match(r"# configuration file (.+):$", line)
            if m:
                current = m.group(1)
            elif current and re.match(r"^\s*listen\s+[^;\n]*\bdefault_server\b", line):
                candidates.append(os.path.realpath(current))
    for path in candidates:
        if path.startswith("/etc/nginx/") and os.path.isfile(path):
            try:
                with open(path) as f:
                    if listen_re.search(f.read()):
                        return path
            except OSError:
                pass
    return None


def expose_phpmyadmin_via_nginx():
    """Make http://<ip>/phpmyadmin work when nginx owns :80 and Apache sits on :8080.
    Returns True if phpMyAdmin is reachable on port 80."""
    if not apache_on_backend_port():
        return True                         # Apache itself serves :80 — its own phpmyadmin.conf is enough
    if not os.path.isfile("/usr/sbin/nginx"):
        return False
    target = _nginx_default_server_file()
    if not target:
        core.warn("Could not find nginx's default server block, so /phpmyadmin is not routed on port 80.")
        return False
    if core.DRY_RUN:
        core.step(f"[dry-run] Would route /phpmyadmin through nginx ({target})")
        return True

    snippet = """# zervermanager: phpMyAdmin is served by Apache (127.0.0.1:8080); nginx hands /phpmyadmin over to it
location ^~ /phpmyadmin {
    proxy_pass http://127.0.0.1:8080;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    client_max_body_size 128m;
    proxy_read_timeout 300s;
}
"""
    os.makedirs(os.path.dirname(PMA_SNIPPET), exist_ok=True)
    with open(PMA_SNIPPET, "w") as f:
        f.write(snippet)

    with open(target) as f:
        original = f.read()
    if "zm-phpmyadmin.conf" not in original:
        updated, n = re.subn(
            r"^([ \t]*)server_name[ \t]+_[ \t]*;[^\n]*$",
            lambda m: m.group(0) + "\n" + m.group(1) + PMA_INCLUDE,
            original, count=1, flags=re.MULTILINE)
        if n == 0:
            updated, n = re.subn(
                r"^([ \t]*)(listen[ \t]+[^;\n]*\bdefault_server\b[^;\n]*;[^\n]*)$",
                lambda m: m.group(0) + "\n" + m.group(1) + PMA_INCLUDE,
                original, count=1, flags=re.MULTILINE)
        if n == 0:
            os.remove(PMA_SNIPPET)
            core.warn(f"Could not find where to add /phpmyadmin in {target}.")
            return False
        core.backup_config(target)
        with open(target, "w") as f:
            f.write(updated)

    ok_n, msg_n = nginx.validate_nginx()
    if not ok_n:                            # never leave nginx broken: roll back
        with open(target, "w") as f:
            f.write(original)
        with contextlib.suppress(OSError):
            os.remove(PMA_SNIPPET)
        core.err(f"nginx rejected the phpMyAdmin route, change rolled back:\n{msg_n.strip()}")
        return False
    core.mark_reload("nginx")
    core.ok("nginx now routes /phpmyadmin to Apache.")
    return True


def unexpose_phpmyadmin_nginx():
    """Undo expose_phpmyadmin_via_nginx() (include line first, then the snippet)."""
    changed = False
    paths = (glob.glob(f"{core.NGINX_SITES_AVAILABLE}/*") + glob.glob("/etc/nginx/conf.d/*.conf")
             + ["/etc/nginx/nginx.conf"])
    for p in paths:
        try:
            if not os.path.isfile(p):
                continue
            with open(p) as f:
                txt = f.read()
        except OSError:
            continue
        if "zm-phpmyadmin.conf" not in txt:
            continue
        with open(p, "w") as f:
            f.write("".join(l for l in txt.splitlines(True) if "zm-phpmyadmin.conf" not in l))
        changed = True
    if os.path.exists(PMA_SNIPPET):
        os.remove(PMA_SNIPPET)
        changed = True
    if changed:
        ok_n, msg_n = nginx.validate_nginx()
        if ok_n:
            core.mark_reload("nginx")
            core.ok("Removed the phpMyAdmin route from nginx.")
        else:
            core.err(f"nginx config problem after removing the phpMyAdmin route:\n{msg_n.strip()}")


def _remove_webmail_vhosts():
    """Remove the nginx front door + Apache vhost that setup_mail_server() created."""
    removed = False
    for path in glob.glob(f"{core.NGINX_SITES_AVAILABLE}/*.conf"):
        try:
            with open(path) as f:
                first = (f.readline() or "")
        except OSError:
            continue
        if FRONT_DOOR_MARK in first and "(webmail)" in first:
            nginx.nginx_disable_site(os.path.basename(path)[:-5])
            os.remove(path)
            core.mark_reload("nginx")
            removed = True
    for path in glob.glob(f"{core.APACHE_SITES_AVAILABLE}/mail.*.conf"):
        try:
            with open(path) as f:
                first = (f.readline() or "")
        except OSError:
            continue
        if "zervermanager: webmail" in first:
            core.run(["/usr/sbin/a2dissite", os.path.basename(path)])
            os.remove(path)
            core.mark_reload("apache2")
            removed = True
    if removed:
        core.ok("Removed the webmail virtual hosts (nginx + Apache).")


def ensure_mail_dns(domain, ip, webmail_domain):
    """Make sure `domain` can receive mail: an A record for the mail host and an MX record
    pointing at it. Creates the forward/reverse zones when missing; if the zone already
    exists, edits the file named.conf.local actually points to and never duplicates a
    record. Returns (forward_zone_file, reverse_zone_file)."""
    mail_host = webmail_domain.rstrip(".") + "."
    rev_zone  = dns.reverse_zone_name(ip)
    rev_file  = dns.reverse_zone_file(ip)
    a_line    = f"mail    IN  A       {ip}\n"
    mx_line   = f"@       IN  MX  10  {mail_host}\n"

    fwd_file = None
    if dns.zone_exists(domain):
        # use the file the zone is really registered with (not a guessed name)
        for cand in (apache_sites.get_zone_file(domain), f"{core.BIND_DIR}/db.{domain}"):
            if cand and os.path.isfile(cand):
                fwd_file = cand
                break
        if not fwd_file:
            core.err(f"Zone {domain} is registered but its zone file was not found. "
                f"Add the MX record manually (DNS Zones → MX Records).")
        else:
            with open(fwd_file) as f:
                original = f.read()
            mx_targets = re.findall(
                r"^[ \t]*(?!;)\S+[ \t]+(?:\d+[ \t]+)?IN[ \t]+MX[ \t]+\d+[ \t]+(\S+)",
                original, re.MULTILINE | re.IGNORECASE)

            def _abs(t):
                t = t.lower()
                return t if t.endswith(".") else f"{t}.{domain.lower()}."

            has_mx_to_us = any(_abs(t) == mail_host.lower() for t in mx_targets)
            has_mail_a = re.search(
                rf"^[ \t]*mail(?:\.{re.escape(domain)}\.)?[ \t]+(?:\d+[ \t]+)?IN[ \t]+A\b",
                original, re.MULTILINE | re.IGNORECASE)
            additions = ""
            if not has_mail_a:
                additions += a_line
            if not mx_targets:
                additions += mx_line
            elif not has_mx_to_us:
                core.warn(f"{domain} already has an MX record pointing at {', '.join(mx_targets)} — "
                     f"left unchanged. Edit it under DNS Zones → MX Records if mail should come here.")
            if not additions:
                core.ok(f"{domain} already has an MX record for {mail_host.rstrip('.')}.")
            elif core.DRY_RUN:
                core.step(f"[dry-run] Would add to {fwd_file}:\n{additions}")
            else:
                updated = apache_sites.update_serial(original)
                if not updated.endswith("\n"):
                    updated += "\n"
                updated += "\n; Mail server records (zervermanager)\n" + additions
                core.backup_config(fwd_file)
                with open(fwd_file, "w") as f:
                    f.write(updated)
                ok_z, msg_z = dns.validate_zone(domain, fwd_file)
                if not ok_z:
                    with open(fwd_file, "w") as f:      # never leave a broken zone behind
                        f.write(original)
                    core.err(f"Zone error, change rolled back:\n{msg_z}")
                else:
                    core.ok(f"MX record added: {domain} → {mail_host.rstrip('.')} (priority 10)")
                    core.mark_reload("bind9")
    else:
        fwd_file = f"{core.BIND_DIR}/db.{domain}"
        core.step("Writing forward zone...")
        dns.write_forward_zone(domain, ip, fwd_file)
        if core.DRY_RUN:
            core.step(f"[dry-run] Would append mail records to {fwd_file}")
        else:
            with open(fwd_file, "a") as f:
                f.write("\n; Mail server records\n" + a_line + mx_line)
            ok_z, msg_z = dns.validate_zone(domain, fwd_file)
            if not ok_z:
                os.remove(fwd_file)
                core.err(f"Zone error:\n{msg_z}")
                fwd_file = None
            else:
                dns.add_zone_to_conf(domain, fwd_file)
                core.ok(f"Forward zone created with MX record ({domain} → {mail_host.rstrip('.')}).")

    # Reverse zone
    if dns.zone_exists(rev_zone):
        core.warn(f"Reverse zone {rev_zone} already exists, skipping.")
    else:
        core.step("Writing reverse zone...")
        dns.write_reverse_zone(domain, ip, rev_file)
        ok_r, msg_r = dns.validate_zone(rev_zone, rev_file)
        if not ok_r:
            os.remove(rev_file)
            core.err(f"Reverse zone error:\n{msg_r}")
        else:
            dns.add_zone_to_conf(rev_zone, rev_file)
            core.ok("Reverse zone created.")

    ok_b, msg_b = dns.validate_bind9()
    if ok_b:
        dns.reload_bind9()
    else:
        core.err(f"BIND9 error:\n{msg_b}")
    return fwd_file, rev_file


def setup_mail_server():
    """Installs and configures Postfix, Dovecot, Roundcube (+ nginx front door and DNS/MX)."""
    try:
        _setup_mail_server_impl()
    finally:
        core.apply_reloads()


def _setup_mail_server_impl():
    print("-" * 35)

    domain = core.ask_domain("  Mail Domain (e.g., example.com): ")
    if not domain:
        core.warn("Domain is required.")
        return
        
    webmail_domain = f"mail.{domain}"
    print(f"Webmail will be available at: http://{webmail_domain}")

    # Auto‑detect server IP; allow user override
    ip = core.prompt_for_ip("Enter server IP")
    if not ip:
        core.err("Unable to determine server IP. Please provide one.")
        return
    create_dns = True   # DNS zones are always created

    print(f"\n  {C.CYAN}Installing dependencies (this may take a while)...{C.RESET}")
    system.ensure_dependencies()

    core.run_live(["apt-get", "update"])
    core.run_live(["apt-get", "install", "-y", "--no-install-recommends", "debconf-utils"])

    # Set up debconf selections for postfix and roundcube to prevent interactive prompts
    debconf_selections = f"""postfix postfix/main_mailer_type select Internet Site
postfix postfix/mailname string {domain}
roundcube-core roundcube/dbconfig-install boolean true
roundcube-core roundcube/reconfigure-webserver multiselect apache2
roundcube-core roundcube/database-type select sqlite3
"""
    process = subprocess.Popen(["debconf-set-selections"], stdin=subprocess.PIPE, text=True)
    process.communicate(debconf_selections)

    packages = [
        "postfix", "dovecot-core", "dovecot-imapd", "dovecot-pop3d",
        "roundcube", "roundcube-sqlite3", "roundcube-plugins"
    ]

    env = os.environ.copy()
    env["DEBIAN_FRONTEND"] = "noninteractive"
    os.environ["DEBIAN_FRONTEND"] = "noninteractive"

    rc, stderr = core.run_live(
        ["apt-get", "install", "-y", "--no-install-recommends"] + packages
    )

    if rc != 0:
        core.err(f"Install failed:\n{stderr.strip()}")
        return

    core.ok(f"Installed Mail Server packages for {domain}.")
    # Enable required Apache modules and Roundcube config
    core.step("Enabling Apache modules and Roundcube configuration...")
    core.run(["/usr/sbin/a2enmod", "rewrite"])
    core.run(["/usr/sbin/a2enconf", "roundcube"])
    core.run(["systemctl", "enable", "--now", "apache2"])  # start+enable if not yet active
    core.mark_reload("apache2")
    
    # Install PHP extensions needed by Roundcube
    # build_php_packages() emits versioned names on Ubuntu (e.g. php8.5-imap),
    # and passes through unchanged generic names on Debian 12/11/13.
    php_packages = nginx.build_php_packages([
        "php", "php-imap", "php-mbstring", "php-xml",
        "php-gd", "php-intl"
    ])
    rc, err_msg = core.run_live(["apt-get", "install", "-y", "--no-install-recommends"] + php_packages)
    if rc != 0:
        core.err(f"Failed to install PHP extensions for Roundcube:\n{err_msg}")
    else:
        core.ok("PHP extensions for Roundcube installed.")
    
    # Ubuntu 26.04 + PHP 8.4+ introduces native array_first which conflicts with Roundcube 1.6's bootstrap.php
    # We must patch it to prevent a 500 Internal Server Error
    core.step("Applying PHP 8.4+ compatibility patches to Roundcube...")
    bootstrap_file = "/usr/share/roundcube/program/lib/Roundcube/bootstrap.php"
    if not core.DRY_RUN and os.path.exists(bootstrap_file):
        with open(bootstrap_file) as f:
            lines = f.readlines()
        
        out = []
        in_func = False
        brace_count = 0
        patched = False
        for line in lines:
            if "function array_first(" in line and "function_exists" not in ''.join(out[-2:]):
                out.append("if (!function_exists('array_first')) {\n")
                out.append(line)
                in_func = True
                brace_count = line.count("{") - line.count("}")
                patched = True
                continue
            
            if in_func:
                out.append(line)
                brace_count += line.count("{") - line.count("}")
                if brace_count == 0 and "}" in line:
                    out.append("}\n")
                    in_func = False
            else:
                out.append(line)
                
        if patched:
            with open(bootstrap_file, "w") as f:
                f.writelines(out)
            core.ok("Roundcube patched for PHP 8.4+ compatibility.")
    
    # Debian's roundcube package automatically sets correct ownership for temp/logs directories.
    # Do NOT run chown -R on public_html, as it will break symlinks to /usr/share and cause 403 Forbidden errors!
    
    # Create Apache VirtualHost for Roundcube.
    # Apache lives on 8080 behind nginx (see configure_apache_ports): a *:80 vhost would never match.
    if not nginx.ensure_nginx():
        return
    apache.configure_apache_ports()
    docroot = "/var/lib/roundcube/public_html"
    vhost_content = f"""# zervermanager: webmail
<VirtualHost *:8080>
    ServerName {webmail_domain}
    DocumentRoot "{docroot}"

    <Directory "{docroot}">
        Options +Indexes +FollowSymLinks
        AllowOverride All
        Require all granted
    </Directory>
    
    <Directory "/usr/share/roundcube">
        Options +FollowSymLinks
        AllowOverride All
        Require all granted
    </Directory>
    
    # Roundcube directories protection
    <Directory "{docroot}/config">
        Require all denied
    </Directory>
    <Directory "{docroot}/temp">
        Require all denied
    </Directory>
    <Directory "{docroot}/logs">
        Require all denied
    </Directory>
</VirtualHost>
"""
    
    vhost_path = f"/etc/apache2/sites-available/{webmail_domain}.conf"
    core.backup_config(vhost_path)
    core.write_file(vhost_path, vhost_content)
        
    core.run(["/usr/sbin/a2ensite", f"{webmail_domain}.conf"])
    if not core.DRY_RUN:
        ok_a, msg_a = apache.validate_apache()
        if not ok_a:
            core.run(["/usr/sbin/a2dissite", f"{webmail_domain}.conf"])
            with contextlib.suppress(OSError):
                os.remove(vhost_path)
            core.err(f"Apache config error:\n{msg_a}")
            return
    core.mark_reload("apache2")  # deferred — applied by setup_mail_server()
    core.ok(f"Apache VirtualHost created for {webmail_domain}")

    # nginx front door: owns port 80 and hands webmail over to Apache (Host header preserved)
    core.step("Configuring Nginx front-door proxy for webmail...")
    nginx_path = nginx.write_nginx_vhost(webmail_domain, nginx_front_door_vhost(webmail_domain, tag="webmail"))
    nginx.nginx_enable_site(webmail_domain)
    if not core.DRY_RUN:
        ok_n, msg_n = nginx.validate_nginx()
        if not ok_n:
            nginx.nginx_disable_site(webmail_domain)
            with contextlib.suppress(OSError):
                os.remove(nginx_path)
            core.err(f"Nginx config error:\n{msg_n}")
            return
    nginx.reload_nginx()
    core.ok(f"Nginx proxy configured for {webmail_domain}")

    # DNS first (A + MX): it must not depend on the Postfix/Dovecot steps below succeeding
    fwd_file = rev_file = None
    if create_dns:
        core.step("Setting up DNS (A + MX records)...")
        fwd_file, rev_file = ensure_mail_dns(domain, ip, webmail_domain)

    # Configure Postfix and Dovecot for Maildir format
    core.step("Configuring Postfix and Dovecot for Maildir...")
    core.run(["/usr/sbin/postconf", "-e", "home_mailbox = Maildir/"])
    configure_postfix_domain(domain)
    os_status, _ = system.check_os_compatibility()
    write_dovecot_local_conf(os_status)

    # Roundcube is plain config text, so write it BEFORE restarting any service. It used to come
    # after the Dovecot restart, and a failed restart did a bare `return` that skipped it: webmail
    # kept the old SMTP port and the "tohi@127.0.0.1" sender, whatever else had been fixed.
    core.step("Configuring Roundcube specific settings...")
    write_roundcube_settings(domain)

    dovecot_ok = restart_mail_services(os_status)
    check_mail_services(domain)
    print()
    if not dovecot_ok:
        core.warn("Mail setup finished with errors. Fix the Dovecot problem above, then click \"Repair mail\".")
        return

    # Summary block similar to Apache site creation
    core.menu_separator()
    print(f"  {C.BOLD}Mail Domain:{C.RESET}  {domain}")
    print(f"  {C.BOLD}Webmail URL:{C.RESET}  http://{webmail_domain}")
    print(f"  {C.BOLD}Docroot:{C.RESET}      {docroot}")
    print(f"  {C.BOLD}Apache conf:{C.RESET}  {vhost_path}")
    print(f"  {C.BOLD}Nginx conf:{C.RESET}   {nginx_path}")
    if create_dns:
        print(f"  {C.BOLD}Forward zone:{C.RESET} {fwd_file}")
        print(f"  {C.BOLD}Reverse zone:{C.RESET} {rev_file}")
        print(f"  {C.BOLD}MX record:{C.RESET}    {domain} → {webmail_domain} (priority 10)")
    else:
        print(f"  {C.BOLD}DNS:{C.RESET}          {C.DIM}not created{C.RESET}")
        print(f"  {C.YELLOW}Note: Don't forget to create DNS A/CNAME records for {webmail_domain} and MX records for {domain}!{C.RESET}")
    core.menu_separator()
    print()

def add_mail_user():
    core.menu_header("Add Mail User")
    
    # Ensure mailuser group exists
    core.run(["/usr/sbin/groupadd", "-f", "mailuser"])

    username = input("  Enter new mail username (e.g., admin): ").strip()
    if not username:
        return

    # Check if user already exists
    res = core.run(["/usr/bin/id", username])
    if res.returncode == 0:
        core.err(f"User {username} already exists.")
        return

    core.step(f"Creating user {username}...")
    res = core.run(["/usr/sbin/useradd", "-m", "-s", "/usr/sbin/nologin", "-G", "mailuser", username])
    if res.returncode != 0:
        core.err(f"Failed to create user:\n{res.stderr.strip()}")
        return

    core.step("Set password for the new mail user:")
    # Run passwd interactively in terminal. Since run_live suppresses input, we use subprocess directly to allow TTY
    try:
        subprocess.run(["/usr/bin/passwd", username])
        core.ok(f"Mail user {username} created successfully.")
    except Exception as e:
        core.err(f"Error setting password: {e}")

#  Mail: domain handling, diagnostics, accounts
MAIL_GROUP   = "mailuser"
MAIL_USER_RE = re.compile(r"^[a-z_](?:[a-z0-9_.-]{0,30}[a-z0-9_])?$")
ROUNDCUBE_DB = "/var/lib/dbconfig-common/sqlite3/roundcube/roundcube"


def configure_postfix_domain(domain):
    """Tell Postfix that `domain` is a LOCAL domain."""
    if core.DRY_RUN:
        core.step(f"[dry-run] Would add {domain} to Postfix mydestination")
        return
    try:
        with open("/etc/mailname", "w") as f:
            f.write(domain + "\n")
    except OSError:
        pass
    current = core.run(["/usr/sbin/postconf", "-h", "mydestination"]).stdout.strip()
    items = [x for x in re.split(r"[,\s]+", current) if x]
    if not items:
        items = ["$myhostname", "localhost.localdomain", "localhost"]
    if domain.lower() not in (i.lower() for i in items):
        items.insert(1, domain)
        core.run(["/usr/sbin/postconf", "-e", "mydestination = " + ", ".join(items)])
        core.ok(f"Postfix now accepts mail for @{domain}.")
    core.run(["/usr/sbin/postconf", "-e", "inet_interfaces = all"])


def _roundcube_db():
    """Which database Roundcube uses, from Debian's dbconfig file (default: the sqlite file)."""
    info = {"type": "sqlite3", "path": ROUNDCUBE_DB}
    try:
        with open("/etc/roundcube/debian-db.php") as f:
            txt = f.read()
        def grab(name):
            m = re.search(r"\$" + name + r"\s*=\s*['\"]([^'\"]*)['\"]", txt)
            return m.group(1) if m else ""
        dbtype = grab("dbtype")
        if dbtype in ("mysql", "pgsql"):
            info = {"type": dbtype, "name": grab("dbname"), "user": grab("dbuser"),
                    "pass": grab("dbpass"), "server": grab("dbserver") or "localhost"}
        elif grab("basepath") and grab("dbname"):
            info["path"] = os.path.join(grab("basepath"), grab("dbname"))
    except OSError:
        pass
    return info


def _rc_identities(domain, fix=False):
    """Count (fix=False) or repair (fix=True) Roundcube identities that carry the IMAP host
    (127.0.0.1 / localhost) instead of the mail domain. Returns the number of rows."""
    if not re.fullmatch(r"[a-z0-9.-]+", domain or ""):
        raise RuntimeError("unexpected characters in the mail domain")
    db, total = _roundcube_db(), 0
    for bad in ("127.0.0.1", "localhost"):
        if db["type"] in ("sqlite3", "sqlite"):
            import sqlite3
            if not os.path.isfile(db["path"]):
                raise RuntimeError("Roundcube database not found")
            con = sqlite3.connect(db["path"], timeout=10)
            try:
                if fix:
                    cur = con.execute(
                        "UPDATE identities SET email = substr(email, 1, length(email) - ?) || ? WHERE email LIKE ?",
                        (len(bad) + 1, "@" + domain, "%@" + bad))
                    con.commit()
                    total += cur.rowcount
                else:
                    total += con.execute("SELECT COUNT(*) FROM identities WHERE email LIKE ?", ("%@" + bad,)).fetchone()[0]
            finally:
                con.close()
        elif db["type"] == "mysql":
            binary = shutil.which("mysql") or shutil.which("mariadb")
            if not binary:
                raise RuntimeError("the mysql client is not installed")
            like = f"%@{bad}"
            sql = (f"UPDATE identities SET email = CONCAT(SUBSTRING(email, 1, CHAR_LENGTH(email) - {len(bad) + 1}), '@{domain}') "
                   f"WHERE email LIKE '{like}'; SELECT ROW_COUNT();") if fix else \
                  f"SELECT COUNT(*) FROM identities WHERE email LIKE '{like}';"
            r = subprocess.run([binary, "-h", db["server"], "-u", db["user"], "-N", db["name"], "-e", sql],
                               capture_output=True, text=True, timeout=20,
                               env={**os.environ, "MYSQL_PWD": db["pass"]})
            if r.returncode != 0:
                raise RuntimeError((r.stderr or "mysql failed").strip())
            nums = re.findall(r"^\d+$", r.stdout, re.MULTILINE)
            total += int(nums[-1]) if nums else 0
        else:
            raise RuntimeError(f"unsupported Roundcube database type '{db['type']}'")
    return total


def fix_roundcube_identities(domain):
    """Roundcube stores each user's From address the first time they log in. Anything created
    while mail_domain was unset is stored as user@127.0.0.1 — repair those."""
    if core.DRY_RUN:
        return 0
    try:
        changed = _rc_identities(domain, fix=True)
        if changed:
            core.ok(f"Fixed {changed} Roundcube sender address(es) → @{domain}.")
        return changed
    except Exception as e:
        core.warn(f"Could not update existing Roundcube sender addresses ({e}). "
             f"Fix them under Roundcube → Settings → Identities.")
        return 0


def check_mail_services(domain):
    """Quick sanity checks so a broken mail setup is reported at install time, not at first send."""
    if core.DRY_RUN:
        return
    dest = core.run(["/usr/sbin/postconf", "-h", "mydestination"]).stdout
    if domain.lower() in dest.lower():
        core.ok(f"Postfix delivers @{domain} locally.")
    else:
        core.warn(f"@{domain} is not in Postfix mydestination — mail to it will not be delivered locally.")
    try:
        import smtplib
        with smtplib.SMTP("127.0.0.1", 25, timeout=5) as smtp:
            smtp.ehlo()
        core.ok("SMTP is accepting connections on 127.0.0.1:25 (what webmail uses to send).")
    except Exception as e:
        core.warn(f"Could not connect to SMTP on 127.0.0.1:25: {e}")


ROUNDCUBE_CONF = "/etc/roundcube/config.inc.php"
RC_MARKER      = "// Custom settings added by zervermanager"
DOVECOT_LOCAL  = "/etc/dovecot/conf.d/99-local-mail.conf"


def dovecot_is_24() -> bool:
    """2.4 changed the config syntax. Debian 13 and Ubuntu 26.04 ship it; older releases ship 2.3."""
    version = core.run(["dpkg-query", "-W", "-f=${Version}", "dovecot-core"]).stdout
    version = version.split(":")[-1]        # drop the Debian epoch, as in 1:2.3.21
    return bool(version) and not version.startswith("2.3")


def write_dovecot_local_conf(os_status, full_address_login=True):
    core.backup_config(DOVECOT_LOCAL)
    if core.DRY_RUN:
        core.step(f"[dry-run] Would write to {DOVECOT_LOCAL}")
        return
    with open(DOVECOT_LOCAL, "w") as f:
        if dovecot_is_24():
            f.write("mail_driver = maildir\n")
            f.write("mail_path = ~/Maildir\n")
            f.write("mailbox_list_layout = fs\n")
            f.write("auth_allow_cleartext = yes\n")
        else:
            f.write("mail_location = maildir:~/Maildir\n")
            if full_address_login:
                # sign in with tohi@example.com as well as plain "tohi"
                f.write("auth_username_format = %Ln\n")
            f.write("disable_plaintext_auth = no\n")
        f.write("ssl = no\n")


def write_roundcube_settings(domain):
    """Point Roundcube at the local Postfix/Dovecot and give it the mail domain."""
    if not os.path.isfile(ROUNDCUBE_CONF):
        core.warn(f"{ROUNDCUBE_CONF} not found — Roundcube settings were not written.")
        return False
    core.backup_config(ROUNDCUBE_CONF)
    if core.DRY_RUN:
        core.step(f"[dry-run] Would write custom block to {ROUNDCUBE_CONF}")
        return True
    with open(ROUNDCUBE_CONF) as f:
        existing = f.read()
    if RC_MARKER in existing:                       # idempotent: replace our previous block
        existing = existing[:existing.index(RC_MARKER)]
    with open(ROUNDCUBE_CONF, "w") as f:
        f.write(existing.rstrip() + "\n\n")
        f.write(f"{RC_MARKER}\n")
        # imap_host without a port = plain IMAP on 143. Do NOT also set default_host (conflicts in RC 1.6).
        f.write("$config['imap_host'] = '127.0.0.1';\n")
        # Roundcube 1.6 IGNORES smtp_port: the port must be part of smtp_host, and a bare host
        # defaults to 587 (which Postfix doesn't serve → "SMTP Error: Connection to server failed").
        # smtp_server is the legacy name of the same option; Debian's stock config may still define
        # it, and Roundcube lets the legacy name win — so set both.
        f.write("$config['smtp_host'] = '127.0.0.1:25';\n")
        f.write("$config['smtp_server'] = '127.0.0.1:25';\n")
        f.write("$config['smtp_user'] = '';\n")
        f.write("$config['smtp_pass'] = '';\n")
        # Without mail_domain Roundcube builds addresses from the IMAP host: "tohi@127.0.0.1"
        f.write(f"$config['mail_domain'] = '{domain}';\n")
        f.write("$config['create_default_folders'] = true;\n")
    core.ok("Roundcube configured for local SMTP and IMAP.")
    fix_roundcube_identities(domain)
    return True


def restart_mail_services(os_status):
    """Restart Postfix + Dovecot. If Dovecot rejects the optional full-address-login line,
    retry without it, so that line can never leave Dovecot (and therefore webmail) down."""
    core.run(["systemctl", "restart", "postfix"])
    res = core.run(["systemctl", "restart", "dovecot"])
    if res.returncode != 0 and not dovecot_is_24() and not core.DRY_RUN:
        core.warn("Dovecot rejected the new configuration — retrying without full-address login...")
        write_dovecot_local_conf(os_status, full_address_login=False)
        res = core.run(["systemctl", "restart", "dovecot"])
        if res.returncode == 0:
            core.warn("Dovecot is running, but webmail login needs the plain username (e.g. 'tohi').")
    if res.returncode != 0:
        journal = core.run(["journalctl", "-xeu", "dovecot.service", "--no-pager", "-n", "40"])
        core.err(f"Dovecot failed to restart. Journal output:\n{journal.stdout.strip()}")
        return False
    if ":143" not in core.run(["ss", "-tlnp"]).stdout:
        core.warn("Dovecot does not appear to be listening on port 143. "
             "Check 'systemctl status dovecot' and /var/log/mail.log for errors.")
    else:
        core.ok("Postfix and Dovecot services restarted and verified (port 143 active).")
    return True


def _rc_last(txt, key):
    vals = re.findall(r"\$config\[\s*['\"]" + key + r"['\"]\s*\]\s*=\s*['\"]([^'\"]*)['\"]", txt)
    return vals[-1] if vals else None


def diagnose_mail():
    """Check every link of the chain  webmail → SMTP → Postfix → mailbox  and say what is wrong.
    Read-only: it opens an SMTP conversation but never sends a message. Returns #problems."""
    problems = 0

    def bad(msg, fix=""):
        nonlocal problems
        problems += 1
        core.err(msg)
        if fix:
            print(f"      → {fix}")

    print(f"\n  {C.BOLD}Mail check{C.RESET}\n")
    if not mail_server_installed():
        bad("The mail server is not installed.", "Install it first (Install Mail Server).")
        return problems
    domain = get_mail_domain()
    webmail = f"mail.{domain}"
    if domain and "." in domain:
        core.ok(f"Mail domain: {domain}")
    else:
        bad(f"No usable mail domain (/etc/mailname says '{domain}').", "Run Install Mail Server once with your domain.")

    # Postfix: running? listening? (Debian's postfix.service can say "active" while the real instance is down)
    if core.run(["/usr/sbin/postfix", "status"]).returncode == 0:
        core.ok("Postfix is running.")
    else:
        bad("Postfix is NOT running.", "Run 'postfix check' and 'systemctl status postfix@-' on the server to see why.")
    listen = core.run(["ss", "-H", "-ltn", "sport = :25"]).stdout
    addrs = re.findall(r"(\S+):25\b", listen)
    if addrs:
        core.ok(f"Something is listening on port 25 ({', '.join(sorted(set(addrs)))}).")
    else:
        bad("Nothing is listening on port 25 — webmail shows \"SMTP Error: Connection to server failed\".",
            "Click Repair mail, or check 'postfix check' for configuration errors.")

    # A real SMTP conversation up to RCPT TO — exactly what webmail does, minus the message
    try:
        import smtplib
        users = get_mail_users()
        rcpt = f"{users[0]}@{domain}" if users else f"postmaster@{domain}"
        with smtplib.SMTP("127.0.0.1", 25, timeout=8) as smtp:
            smtp.ehlo()
            smtp.mail(f"check@{domain}")
            code, msg = smtp.rcpt(rcpt)
            smtp.rset()
        if code in (250, 251):
            core.ok(f"Postfix accepts mail for {rcpt}.")
        else:
            text = msg.decode("utf-8", "replace") if isinstance(msg, bytes) else str(msg)
            hint = ("The domain is not in Postfix's local domains — click Repair mail." if code == 554
                    else "That mailbox does not exist." if code == 550 else "")
            bad(f"Postfix refused {rcpt}: {code} {text}", hint)
    except Exception as e:
        bad(f"Cannot talk to SMTP on 127.0.0.1:25 ({e}).", "This is what webmail hits when sending fails.")

    dest = core.run(["/usr/sbin/postconf", "-h", "mydestination"]).stdout
    if domain and domain.lower() in dest.lower():
        core.ok(f"Postfix treats @{domain} as a local domain.")
    else:
        bad(f"@{domain} is not in Postfix's local domains (mydestination: {dest.strip() or 'empty'}).", "Click Repair mail.")

    # Dovecot
    if core.run(["systemctl", "is-active", "dovecot"]).returncode == 0 and ":143" in core.run(["ss", "-tlnp"]).stdout:
        core.ok("Dovecot is running (IMAP port 143).")
    else:
        bad("Dovecot is not running or not listening on IMAP port 143.", "Check 'systemctl status dovecot'.")

    # Roundcube settings as Roundcube will actually read them (last assignment wins; legacy name wins)
    try:
        with open(ROUNDCUBE_CONF) as f:
            rc = f.read()
        legacy, new = _rc_last(rc, "smtp_server"), _rc_last(rc, "smtp_host")
        eff = legacy if legacy is not None else new
        m = re.search(r":(\d+)$", eff or "")
        if eff and m and m.group(1) == "25":
            core.ok(f"Roundcube sends through {eff}.")
        elif eff and not m:
            bad(f"Roundcube's SMTP host is '{eff}' with no port, so it tries port 587 (nothing listens there).", "Click Repair mail.")
        else:
            bad(f"Roundcube's SMTP host is '{eff or 'empty'}', expected 127.0.0.1:25.", "Click Repair mail.")
        md = _rc_last(rc, "mail_domain")
        if md and md.lower() == (domain or "").lower():
            core.ok(f"Roundcube builds addresses as user@{md}.")
        else:
            bad(f"Roundcube mail_domain is '{md or 'not set'}' — addresses come out as user@127.0.0.1.", "Click Repair mail.")
    except OSError:
        bad(f"Cannot read {ROUNDCUBE_CONF}.", "Is Roundcube installed?")
    try:
        n = _rc_identities(domain, fix=False)
        if n:
            bad(f"{n} Roundcube sender address(es) still show 127.0.0.1/localhost.", "Click Repair mail.")
        else:
            core.ok("No Roundcube sender addresses show the loopback address.")
    except Exception as e:
        core.warn(f"Could not inspect Roundcube sender addresses: {e}")

    # Is webmail reachable the way a browser reaches it (nginx on :80 → Apache)?
    try:
        import urllib.request
        req = urllib.request.Request("http://127.0.0.1/", headers={"Host": webmail})
        body = urllib.request.urlopen(req, timeout=6).read(4000).decode("utf-8", "replace")
        if "Apache2 Debian Default Page" in body:
            bad(f"http://{webmail} answers with Apache's default page — the webmail virtual host isn't matched.",
                "Run Install Mail Server again.")
        elif "roundcube" in body.lower():
            core.ok(f"Webmail answers at http://{webmail}.")
        else:
            core.warn(f"http://{webmail} answered, but it doesn't look like Roundcube.")
    except Exception as e:
        bad(f"Webmail did not answer at http://{webmail} ({e}).", "Run Install Mail Server again.")

    # recent evidence
    log = core.run(["journalctl", "-u", "postfix*", "-n", "60", "--no-pager"]).stdout
    lines = [l for l in log.splitlines() if re.search(r"error|warning|fatal|reject|refused|deferred|bounced", l, re.I)][-5:]
    if lines:
        print(f"\n  {C.DIM}Recent Postfix problems:{C.RESET}")
        for l in lines:
            print(f"    {l.strip()[:200]}")
    try:
        with open("/var/log/roundcube/errors.log", errors="replace") as f:
            tail = [l.strip() for l in f.readlines()[-4:] if l.strip()]
        if tail:
            print(f"\n  {C.DIM}Recent Roundcube errors:{C.RESET}")
            for l in tail:
                print(f"    {l[:200]}")
    except OSError:
        pass

    print()
    if problems:
        core.warn(f"{problems} problem(s) found. Click \"Repair mail\" to fix the settings automatically.")
    else:
        core.ok("Everything checks out. If sending still fails, the lines above show what to look at.")
    return problems


def repair_mail():
    """Re-apply every mail setting WITHOUT reinstalling packages: Postfix local domain, Dovecot,
    Roundcube SMTP/mail_domain and stored sender addresses — then run the check."""
    if not mail_server_installed():
        core.err("The mail server is not installed. Install it first.")
        return False
    domain = get_mail_domain()
    if not domain or "." not in domain:
        core.err(f"Cannot tell which domain to use (/etc/mailname says '{domain}'). Run Install Mail Server once.")
        return False
    core.step(f"Repairing mail settings for {domain}...")
    configure_postfix_domain(domain)
    os_status, _ = system.check_os_compatibility()
    write_dovecot_local_conf(os_status)
    write_roundcube_settings(domain)
    services_ok = restart_mail_services(os_status)
    problems = diagnose_mail()
    return services_ok and problems == 0


def get_mail_domain():
    """The primary mail domain written by the installer (/etc/mailname), or '' if none."""
    try:
        with open("/etc/mailname") as f:
            return f.readline().strip().lower()
    except OSError:
        return ""


def mail_server_installed():
    return os.path.exists("/usr/sbin/postfix") and os.path.exists("/usr/sbin/dovecot")


def get_mail_users():
    res = core.run(["/usr/bin/getent", "group", MAIL_GROUP])
    if res.returncode == 0 and res.stdout.strip():
        parts = res.stdout.strip().split(":")
        if len(parts) >= 4 and parts[3]:
            return sorted(u for u in parts[3].split(",") if u)
    return []


def _ensure_maildir(username):
    try:
        import pwd
        pw = pwd.getpwnam(username)
        base = os.path.join(pw.pw_dir, "Maildir")
        for sub in ("", "cur", "new", "tmp"):
            d = os.path.join(base, sub)
            os.makedirs(d, exist_ok=True)
            os.chmod(d, 0o700)
            os.chown(d, pw.pw_uid, pw.pw_gid)
    except Exception:
        pass            # Postfix / Dovecot create it on first delivery / login anyway


def create_mail_user(username, password):
    """Create a mail account: a system user in the 'mailuser' group, with a Maildir."""
    domain = get_mail_domain()
    username = (username or "").strip().lower()
    password = password or ""
    if "@" in username:
        local, _, dom = username.partition("@")
        if domain and dom != domain:
            core.err(f"This server's mail domain is {domain} — enter just the part before the @.")
            return False
        username = local
    if not mail_server_installed():
        core.err("The mail server is not installed yet. Install it first (Install Services → Mail Server).")
        return False
    if not username:
        core.err("Enter a username.")
        return False
    if not MAIL_USER_RE.match(username):
        core.err("Usernames can use lowercase letters, digits, '.', '-' and '_', and must start with a letter.")
        return False
    if len(password) < 6:
        core.err("Password must be at least 6 characters.")
        return False
    if "\n" in password or "\r" in password:
        core.err("Password cannot contain line breaks.")
        return False

    core.run(["/usr/sbin/groupadd", "-f", MAIL_GROUP])
    if core.run(["/usr/bin/id", username]).returncode == 0:
        if username in get_mail_users():
            core.err(f"The mail account {username}@{domain or 'this-server'} already exists.")
        else:
            core.err(f"'{username}' is already used by a system account — pick another name.")
        return False

    core.step(f"Creating mail account {username}...")
    res = core.run(["/usr/sbin/useradd", "-m", "-s", "/usr/sbin/nologin", "-G", MAIL_GROUP, username])
    if res.returncode != 0:
        core.err(f"Failed to create the account:\n{(res.stderr or res.stdout).strip()}")
        return False
    pw = subprocess.run(["/usr/sbin/chpasswd"], input=f"{username}:{password}\n",
                        text=True, capture_output=True)
    if pw.returncode != 0:
        core.run(["/usr/sbin/userdel", "-r", username])          # don't leave an account without a password
        core.err(f"Could not set the password:\n{(pw.stderr or pw.stdout).strip()}")
        return False
    _ensure_maildir(username)
    core.ok(f"Mail account {username}@{domain} created." if domain else f"Mail account {username} created.")
    print(f"  Webmail login: {username}" + (f"  (or {username}@{domain})" if domain else ""))
    return True


def delete_mail_user_account(username):
    """Delete a mail account. Only members of the 'mailuser' group can be removed this way, so the
    web API can never be used to delete a real system account (root, your admin user, ...)."""
    username = (username or "").strip().lower().split("@")[0]
    if not username:
        core.err("No account given.")
        return False
    if username not in get_mail_users():
        core.err(f"'{username}' is not a mail account — refusing to delete it.")
        return False
    core.step(f"Deleting mail account {username} and its mailbox...")
    res = core.run(["/usr/sbin/userdel", "-r", username])
    if res.returncode == 8:                                  # an IMAP session is still open
        res = core.run(["/usr/sbin/userdel", "-r", "-f", username])
    if res.returncode in (0, 6):                             # 6 = mail spool already gone
        core.ok(f"Mail account {username} deleted.")
        return True
    core.err(f"Failed to delete the account:\n{(res.stderr or res.stdout).strip()}")
    return False


def delete_mail_user():
    core.menu_header("Delete Mail User")

    username = input("  Enter mail username to delete: ").strip()
    if not username:
        return
    delete_mail_user_account(username)

def list_mail_users():
    core.menu_header("List Mail Users")

    res = core.run(["/usr/bin/getent", "group", "mailuser"])
    if res.returncode != 0 or not res.stdout.strip():
        core.warn("No mail users found or 'mailuser' group does not exist.")
        return

    parts = res.stdout.strip().split(":")
    if len(parts) >= 4 and parts[3]:
        users = parts[3].split(",")
        print(f"  {C.CYAN}Mail Users:{C.RESET}")
        for u in users:
            print(f"    - {u}")
    else:
        core.warn("No mail users found in the 'mailuser' group.")
    print()

def delete_mail_services():
    core.menu_header("Delete Mail Services")

    if not core.prompt_confirm(f"{C.RED}WARNING: This will purge Postfix, Dovecot, and Roundcube.{C.RESET}\nProceed?"):
        core.warn("Cancelled.")
        return

    delete_users = input("  Delete all mail users and their inboxes as well? (yes/no): ").strip().lower()

    if delete_users == "yes":
        res = core.run(["/usr/bin/getent", "group", "mailuser"])
        if res.returncode == 0 and res.stdout.strip():
            parts = res.stdout.strip().split(":")
            if len(parts) >= 4 and parts[3]:
                for u in parts[3].split(","):
                    core.step(f"Deleting user {u}...")
                    core.run(["/usr/sbin/userdel", "-r", u])
        core.run(["/usr/sbin/groupdel", "mailuser"])
        core.ok("Mail users deleted.")

    print(f"\n  {C.CYAN}Purging mail server packages...{C.RESET}")
    packages = [
        "postfix", "dovecot-core", "dovecot-imapd", "dovecot-pop3d",
        "roundcube", "roundcube-core", "roundcube-mysql", "roundcube-sqlite3", "roundcube-plugins"
    ]
    
    # Restore correct ownership to directories that may have been broken by previous script runs
    core.run(["chown", "-R", "root:root", "/usr/share/roundcube"])
    core.run(["chown", "-R", "root:root", "/usr/share/javascript"])
    
    os.environ["DEBIAN_FRONTEND"] = "noninteractive"
    rc, stderr = core.run_live(
        ["apt-get", "purge", "-y"] + packages
    )

    if rc == 0:
        core.ok("Mail Server packages purged.")
    else:
        core.err("Errors occurred during purge.")

    core.step("Cleaning up residuals...")
    core.run(["apt-get", "autoremove", "-y"])
    
    if os.path.isfile("/etc/apache2/conf-available/roundcube.conf"):
        core.run(["/usr/sbin/a2disconf", "roundcube"])
        core.run(["systemctl", "reload", "apache2"])
    _remove_webmail_vhosts()
    core.apply_reloads()
    
    # Optional manual cleanup
    for d in ["/etc/postfix", "/etc/dovecot"]:
        if os.path.exists(d):
            shutil.rmtree(d, ignore_errors=True)

    core.ok("Mail Services completely removed.")

def mail_server_menu():
    while True:
        core.menu_header("Mail Server Manager")
        print("1. Install Mail Server (Postfix, Dovecot, Roundcube)")
        print("2. Add Mail User")
        print("3. Delete Mail User")
        print("4. List Mail Users")
        print("5. Delete Mail Services")
        print("6. Sign mail with DKIM (OpenDKIM)")
        print("0. Back")

        choice = input("  \nChoice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue

        if choice == "6":
            dkim.setup_dkim(input("  Mail domain: ").strip())
        elif choice == "1":
            setup_mail_server()
        elif choice == "2":
            add_mail_user()
        elif choice == "3":
            delete_mail_user()
        elif choice == "4":
            list_mail_users()
        elif choice == "5":
            delete_mail_services()
        elif choice == "0":
            break
        else:
            core.warn("Invalid choice.")
