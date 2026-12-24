from __future__ import annotations

import os
import re
from pathlib import Path

from . import apache
from . import apache_sites
from . import core
from . import dns
from . import mariadb as mariadb_mod
from . import nginx as nginx_mod
from . import proxy_sites
from . import sitemeta
from . import wordpress
from .constants import C


def create_nginx_full_site():
    core.menu_header("Create Full Nginx Site (Nginx + optional DNS)")

    if not nginx_mod.ensure_nginx():
        return

    domain = core.ask_domain()
    if not domain:
        return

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

    cert = key = None

    if ssl_choice == "2":
        core.step("Generating self-signed certificate...")
        cert, key, ssl_err = apache.make_self_signed(domain)
        if ssl_err:
            core.err(f"SSL error: {ssl_err}")
            return
        core.ok("Certificate generated.")

    elif ssl_choice == "3":
        cert = input("  Certificate path: ").strip()
        key  = input("  Key path: ").strip()
        if not os.path.isfile(cert):
            core.err("Certificate not found.")
            return
        if not os.path.isfile(key):
            core.err("Key not found.")
            return

    core.step("Creating document root...")
    Path(docroot).mkdir(parents=True, exist_ok=True)

    # Custom site files?
    custom = apache_sites.ask_for_custom_site_files(docroot)
    if not custom:
        # No custom files — write the default placeholder index.html
        index = Path(docroot) / "index.html"
        if not index.exists():
            index.write_text(f"<html><body><h1>{domain}</h1></body></html>")

    core.step("Writing Nginx vhost config...")
    if ssl_choice in ("2", "3"):
        config = nginx_mod.nginx_https_vhost(domain, docroot, cert, key)
    else:
        config = nginx_mod.nginx_http_vhost(domain, docroot)

    vhost_path = nginx_mod.write_nginx_vhost(domain, config)

    core.step("Validating Nginx config...")
    ok_n, msg_n = nginx_mod.validate_nginx()

    if not ok_n:
        os.remove(vhost_path)
        core.err(f"Nginx config error:\n{msg_n}")
        return

    nginx_mod.nginx_enable_site(domain)
    sitemeta.save_site_meta(domain, "static", docroot, web_server="nginx", dns=create_dns)
    core.ok("Nginx vhost created.")
    nginx_mod.reload_nginx()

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
                core.err(f"Zone error:\n{msg_z}")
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
                core.err(f"Reverse zone error:\n{msg_r}")
                return
            dns.add_zone_to_conf(rev_zone, rev_file)
            core.ok("Reverse zone created.")

        ok_b, msg_b = dns.validate_bind9()
        if not ok_b:
            core.err(f"BIND9 error:\n{msg_b}")
            return
        dns.reload_bind9()

    core.apply_reloads()

    proto = "https" if ssl_choice in ("2", "3") else "http"
    print(f"\n{C.BOLD}{'─' * 35}{C.RESET}")
    print(f"  {C.BOLD}Site:{C.RESET}    {C.GREEN}{domain}{C.RESET}")
    print(f"  Docroot: {docroot}")
    print(f"  Config:  {vhost_path}")
    if create_dns:
        print(f"  Fwd zone: {fwd_file}")
        print(f"  Rev zone: {rev_file}")
    else:
        print(f"  DNS:     {C.DIM}not created{C.RESET}")
    if cert:
        print(f"  Cert:    {cert}")
    print(f"  {C.BOLD}URL:{C.RESET}     {C.CYAN}{proto}://{domain}{C.RESET}")
    print(f"{C.BOLD}{'─' * 35}{C.RESET}")


def modify_nginx_full_site():
    core.menu_header("Modify Nginx Site")

    domains = nginx_mod.pick_nginx_sites()
    if not domains:
        return

    for domain in domains:
        conf = f"{core.NGINX_SITES_AVAILABLE}/{domain}.conf"

        if not os.path.isfile(conf):
            core.err(f"Config not found: {conf}")
            continue

        with open(conf) as f:
            current = f.read()

        print(f"\n  {C.BOLD}{domain}{C.RESET} — what would you like to change?")
        print("  1. Change document root")
        print("  2. Replace entire vhost config (paste new)")
        print("  3. Replace website files (copy from path)")
        print("  0. Skip")

        sub = input("  \n  Choice: ").strip()

        if sub == "1":
            new_docroot = core.ask_docroot("New DocumentRoot")
            if not new_docroot:
                core.warn("Skipped.")
                continue

            updated = re.sub(r"root\s+\S+;", f"root {new_docroot};", current)

            core.backup_config(conf)
            core.write_file(conf, updated)

            ok_n, msg_n = nginx_mod.validate_nginx()
            if not ok_n:
                core.write_file(conf, current)
                core.err(f"Nginx error (reverted):\n{msg_n}")
                continue

            nginx_mod.reload_nginx()
            core.apply_reloads()
            core.ok(f"Document root updated for {domain}.")

        elif sub == "2":
            print(f"\n  {C.YELLOW}Paste new vhost config. End with a line containing only END{C.RESET}")
            lines = []
            while True:
                line = input()
                if line.strip() == "END":
                    break
                lines.append(line)

            new_config = "\n".join(lines) + "\n"

            core.backup_config(conf)
            core.write_file(conf, new_config)

            ok_n, msg_n = nginx_mod.validate_nginx()
            if not ok_n:
                core.write_file(conf, current)
                core.err(f"Nginx error (reverted):\n{msg_n}")
                continue

            nginx_mod.reload_nginx()
            core.apply_reloads()
            core.ok(f"Config updated for {domain}.")

        elif sub == "3":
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
            if apache_sites.copy_existing_site_files(src, docroot):
                core.ok(f"Website files replaced for {domain}.")
            else:
                core.err("Failed to copy website files.")

        else:
            core.warn("Skipped.")


def full_nginx_site_menu():
    while True:
        core.menu_header("Full Nginx Site Manager (Nginx + optional DNS)")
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
            create_nginx_full_site()
        elif choice == "2":
            modify_nginx_full_site()
        elif choice == "3":
            nginx_mod.delete_nginx_site()
        elif choice == "4":
            nginx_mod.enable_nginx_existing_site()
        elif choice == "5":
            nginx_mod.disable_nginx_existing_site()
        elif choice == "6":
            nginx_mod.list_nginx_sites()
        elif choice == "0":
            break
        else:
            core.warn("Invalid choice.")

def create_lemp_site():
    core.menu_header("Create LEMP Site (Nginx + PHP + MariaDB + optional DNS)")

    if not nginx_mod.ensure_nginx():
        return

    if not mariadb_mod.ensure_mariadb():
        return

    domain = core.ask_domain()
    if not domain:
        return

    dns_choice = input("  Create DNS zones for this site? (y/N): ").strip().lower()
    create_dns = (dns_choice == "y")

    ip = None
    if create_dns:
        ip = core.prompt_for_ip("Server IP")
        if not ip:
            core.err("IP address required for DNS.")
            return

    default_db = re.sub(r"[^a-zA-Z0-9_]", "_", domain.split(".")[0])
    db_name = core.ask_db_name("Database name", default_db)
    db_user = core.ask_db_user("Database user", f"{default_db}_user")
    db_pass = input("  Database password: ").strip()

    if not db_pass:
        core.err("Password cannot be empty.")
        return

    print("\nSSL options:")
    print("  1. HTTP only")
    print("  2. HTTPS (self-signed cert)")
    ssl_choice = input("  \nChoice [1]: ").strip() or "1"

    docroot = core.ask_docroot("Document root", default=f"/var/www/{domain}")

    print()

    core.step("Installing PHP-FPM and MariaDB packages...")
    print(f"  {C.DIM}(this may take a minute){C.RESET}\n")

    rc, stderr = core.run_live([
        "apt-get", "install", "-y",
        "mariadb-server",
        "php-fpm",
        "php-mysql",
        "php-curl",
        "php-mbstring",
        "php-xml",
    ])

    if rc != 0:
        core.err(f"Package install failed:\n{stderr}")
        return

    core.ok("All packages installed.")

    core.step("Starting MariaDB...")
    core.run(["systemctl", "start",  "mariadb"])
    core.run(["systemctl", "enable", "mariadb"])
    core.ok(f"MariaDB: {core.service_status('mariadb')}")

    core.step("Setting up database...")
    sql_steps = [
        (f"CREATE DATABASE IF NOT EXISTS `{db_name}`",
         f"Creating database '{db_name}'"),
        (f"CREATE USER IF NOT EXISTS '{db_user}'@'localhost' IDENTIFIED BY '{db_pass}'",
         f"Creating user '{db_user}'"),
        (f"GRANT ALL PRIVILEGES ON `{db_name}`.* TO '{db_user}'@'localhost'",
         f"Granting privileges on '{db_name}'.*"),
        ("FLUSH PRIVILEGES", "Flushing privileges"),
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

    cert = key = None
    if ssl_choice == "2":
        core.step("Generating self-signed certificate...")
        cert, key, ssl_err = apache.make_self_signed(domain)
        if ssl_err:
            core.err(f"SSL error: {ssl_err}")
            return
        core.ok("Certificate generated.")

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

    fpm_socket = nginx_mod.find_php_fpm_socket()

    core.step("Creating document root and test page...")
    Path(docroot).mkdir(parents=True, exist_ok=True)
    custom = apache_sites.ask_for_custom_site_files(docroot)

    if not custom:
        index = Path(docroot) / "index.php"
        index.write_text(f"""<?php
$host = 'localhost';
$db   = '{db_name}';
$user = '{db_user}';
$pass = '{db_pass}';
$error = null; $pdo = null; $entries = []; $inserted = false;
try {{
    $pdo = new PDO("mysql:host=$host;dbname=$db", $user, $pass);
    $pdo->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
    $pdo->exec("CREATE TABLE IF NOT EXISTS test_entries (
        id INT AUTO_INCREMENT PRIMARY KEY,
        name VARCHAR(100) NOT NULL,
        message VARCHAR(255) NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )");
    if ($_SERVER['REQUEST_METHOD'] === 'POST' && !empty($_POST['name']) && !empty($_POST['message'])) {{
        $stmt = $pdo->prepare("INSERT INTO test_entries (name, message) VALUES (?, ?)");
        $stmt->execute([htmlspecialchars($_POST['name']), htmlspecialchars($_POST['message'])]);
        $inserted = true;
    }}
    $entries = $pdo->query("SELECT * FROM test_entries ORDER BY created_at DESC LIMIT 20")->fetchAll(PDO::FETCH_ASSOC);
}} catch (PDOException $e) {{ $error = $e->getMessage(); }}
?><!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><title>{domain} — LEMP</title>
<style>
  body{{font-family:sans-serif;padding:2rem;max-width:750px;margin:auto;color:#212529}}
  .badge{{display:inline-block;padding:2px 10px;border-radius:4px;font-size:.8rem;font-weight:600}}
  .green{{background:#d1e7dd;color:#0a3622}}.red{{background:#f8d7da;color:#58151c}}
  table{{width:100%;border-collapse:collapse;margin-top:.75rem;font-size:.9rem}}
  th,td{{padding:8px 12px;border:1px solid #dee2e6;text-align:left}}th{{background:#f8f9fa}}
  input[type=text]{{padding:6px 10px;border:1px solid #ced4da;border-radius:4px;width:200px}}
  button{{padding:6px 16px;background:#0d6efd;color:#fff;border:none;border-radius:4px;cursor:pointer}}
  code{{background:#e9ecef;padding:1px 5px;border-radius:3px}}
</style></head><body>
<h1>{domain}</h1>
<?php if ($error): ?>
  <p><span class="badge red">✗ DB Error</span> <code><?= htmlspecialchars($error) ?></code></p>
<?php else: ?>
  <p><span class="badge green">✓ Connected</span> &nbsp; db <code>{db_name}</code> · user <code>{db_user}</code></p>
  <p>PHP <?= phpversion() ?> · Nginx · MariaDB</p>
  <?php if ($inserted): ?><p style="color:green">✓ Entry inserted.</p><?php endif; ?>
  <h3>Insert test entry</h3>
  <form method="POST">
    <input type="text" name="name" placeholder="Name" required>
    <input type="text" name="message" placeholder="Message" required>
    <button type="submit">Insert</button>
  </form>
  <h3>Entries</h3>
  <?php if ($entries): ?>
  <table><tr><th>ID</th><th>Name</th><th>Message</th><th>Created</th></tr>
  <?php foreach ($entries as $r): ?>
  <tr><td><?= $r['id'] ?></td><td><?= htmlspecialchars($r['name']) ?></td>
      <td><?= htmlspecialchars($r['message']) ?></td><td><?= $r['created_at'] ?></td></tr>
  <?php endforeach; ?></table>
  <?php else: ?><p style="color:#6c757d;font-style:italic">No entries yet.</p><?php endif; ?>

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
</body></html>
""")

    apache_sites.prompt_db_import(db_name, db_user, db_pass, docroot)

    core.step("Writing Nginx vhost config...")
    if ssl_choice == "2":
        config = nginx_mod.nginx_lemp_https_vhost(domain, docroot, cert, key, fpm_socket)
    else:
        config = nginx_mod.nginx_lemp_http_vhost(domain, docroot, fpm_socket)

    vhost_path = nginx_mod.write_nginx_vhost(domain, config)

    core.step("Validating Nginx config...")
    ok_n, msg_n = nginx_mod.validate_nginx()

    if not ok_n:
        os.remove(vhost_path)
        core.err(f"Nginx config error:\n{msg_n}")
        return

    nginx_mod.nginx_enable_site(domain)
    sitemeta.save_site_meta(domain, "lamp", docroot, db_name=db_name, db_user=db_user, web_server="nginx", dns=create_dns)
    nginx_mod.reload_nginx()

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
                core.err(f"Zone error:\n{msg_z}")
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
                core.err(f"Reverse zone error:\n{msg_r}")
                return
            dns.add_zone_to_conf(rev_zone, rev_file)
            core.ok("Reverse zone created.")

        ok_b, msg_b = dns.validate_bind9()
        if not ok_b:
            core.err(f"BIND9 error:\n{msg_b}")
            return
        dns.reload_bind9()

    core.apply_reloads()

    proto = "https" if ssl_choice == "2" else "http"
    print(f"\n{C.BOLD}{'─' * 35}{C.RESET}")
    print(f"  {C.BOLD}Site:{C.RESET}    {C.GREEN}{domain}{C.RESET}")
    print(f"  Docroot: {docroot}")
    print(f"  Config:  {vhost_path}")
    print(f"  DB:      {db_name}  User: {db_user}")
    print(f"  PHP-FPM: {fpm_socket}")
    if create_dns:
        print(f"  Fwd zone: {fwd_file}")
        print(f"  Rev zone: {rev_file}")
    if cert:
        print(f"  Cert:    {cert}")
    print(f"  {C.BOLD}URL:{C.RESET}     {C.CYAN}{proto}://{domain}{C.RESET}")
    print(f"{C.BOLD}{'─' * 35}{C.RESET}")


def modify_lemp_site():
    core.menu_header("Modify LEMP Site")

    domains = nginx_mod.pick_nginx_sites()
    if not domains:
        return

    for domain in domains:
        conf = f"{core.NGINX_SITES_AVAILABLE}/{domain}.conf"

        if not os.path.isfile(conf):
            core.err(f"Config not found: {conf}")
            continue

        with open(conf) as f:
            current = f.read()

        print(f"\n  {C.BOLD}{domain}{C.RESET} — what would you like to change?")
        print("  1. Change document root")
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

            updated = re.sub(r"root\s+\S+;", f"root {new_docroot};", current)

            core.backup_config(conf)
            core.write_file(conf, updated)

            ok_n, msg_n = nginx_mod.validate_nginx()
            if not ok_n:
                core.write_file(conf, current)
                core.err(f"Nginx error (reverted):\n{msg_n}")
                continue

            nginx_mod.reload_nginx()
            core.apply_reloads()
            core.ok(f"Document root updated for {domain}.")

        elif sub == "2":
            meta     = sitemeta.get_site_meta(domain)
            docroot  = meta.get("docroot", f"/var/www/{domain}") if meta else f"/var/www/{domain}"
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

            php_updated = re.sub(r"\$pass\s*=\s*'[^']*'", f"$pass = '{new_pass}'", php)

            core.write_file(index_path, php_updated)

            core.ok(f"DB password updated in index.php for {domain}.")
            core.warn("Remember to also update the MariaDB user password manually.")

        elif sub == "3":
            print(f"\n  {C.YELLOW}Paste new vhost config. End with a line containing only END{C.RESET}")
            lines = []
            while True:
                line = input()
                if line.strip() == "END":
                    break
                lines.append(line)

            new_config = "\n".join(lines) + "\n"

            core.backup_config(conf)
            core.write_file(conf, new_config)

            ok_n, msg_n = nginx_mod.validate_nginx()
            if not ok_n:
                core.write_file(conf, current)
                core.err(f"Nginx error (reverted):\n{msg_n}")
                continue

            nginx_mod.reload_nginx()
            core.apply_reloads()
            core.ok(f"Config updated for {domain}.")

        elif sub == "4":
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
            if apache_sites.copy_existing_site_files(src, docroot):
                core.ok(f"Website files replaced for {domain}.")
            else:
                core.err("Failed to copy website files.")

        else:
            core.warn("Skipped.")


def lemp_site_menu():
    while True:
        core.menu_header("LEMP Site Manager (Nginx + PHP + MariaDB + optional DNS)")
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
            create_lemp_site()
        elif choice == "2":
            modify_lemp_site()
        elif choice == "3":
            nginx_mod.delete_nginx_site()
        elif choice == "4":
            nginx_mod.enable_nginx_existing_site()
        elif choice == "5":
            nginx_mod.disable_nginx_existing_site()
        elif choice == "6":
            nginx_mod.list_nginx_sites()
        elif choice == "0":
            break
        else:
            core.warn("Invalid choice.")


def nginx_menu():
    while True:
        nginx = core.service_status("nginx")

        core.menu_header("Nginx")
        print(f"  Nginx: {nginx}")
        print("=" * 35)
        print("1. Create HTTP site")
        print("2. Create HTTPS site (existing cert)")
        print("3. Create HTTPS site (self-signed)")
        print("4. List sites")
        print("5. Enable site")
        print("6. Disable site")
        print("7. Delete site")
        print("8. Config test")
        print("9. Reload Nginx")
        print("0. Back")

        choice = input("  \nChoice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue

        if choice == "1":
            nginx_mod.create_nginx_http_site()
        elif choice == "2":
            nginx_mod.create_nginx_https_existing()
        elif choice == "3":
            nginx_mod.create_nginx_https_self_signed()
        elif choice == "4":
            nginx_mod.list_nginx_sites()
        elif choice == "5":
            nginx_mod.enable_nginx_existing_site()
        elif choice == "6":
            nginx_mod.disable_nginx_existing_site()
        elif choice == "7":
            nginx_mod.delete_nginx_site()
        elif choice == "8":
            ok_n, msg_n = nginx_mod.validate_nginx()
            core.ok(msg_n) if ok_n else core.err(msg_n)
        elif choice == "9":
            ok_n, msg_n = nginx_mod.validate_nginx()
            if ok_n:
                nginx_mod.reload_nginx()
                core.apply_reloads()
            else:
                core.err(msg_n)
        elif choice == "0":
            break
        else:
            core.warn("Invalid choice.")

def nginx_site_menu():
    while True:
        nginx   = core.service_status("nginx")
        mariadb = core.service_status("mariadb")

        core.menu_header("Nginx")
        print(f"  Nginx: {nginx}   MariaDB: {mariadb}")
        core.menu_separator()
        print("1. Full Site (Nginx + DNS)")
        print("2. LEMP Site (Nginx + PHP + MariaDB + DNS)")
        print("3. WordPress Site")
        print("4. Reverse Proxy Site")
        print("5. Static Site (No DNS)")
        print("6. Let's Encrypt SSL Site {WIP}")
        print("0. Back")

        choice = input("  \nChoice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue

        if choice == "1":   full_nginx_site_menu()
        elif choice == "2": lemp_site_menu()
        elif choice == "3": wordpress.wordpress_nginx_menu()
        elif choice == "4": proxy_sites.reverse_proxy_nginx_menu()
        elif choice == "5": proxy_sites.static_nginx_menu()
        elif choice == "6": wordpress.letsencrypt_nginx_menu()
        elif choice == "0": break
        else: core.warn("Invalid choice.")
