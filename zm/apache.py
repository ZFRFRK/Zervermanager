from __future__ import annotations

import glob
import os
import re
import subprocess
from pathlib import Path

from . import core


#  Apache helpers

def move_listen_ports(text: str) -> str:
    """Apache gives 80 and 443 to nginx. The lines are often indented inside <IfModule>."""
    text = re.sub(r"^([ \t]*Listen[ \t]+)80[ \t]*$", r"\g<1>8080", text, flags=re.M)
    return re.sub(r"^([ \t]*Listen[ \t]+)443([ \t]+https)?[ \t]*$", r"\g<1>8443\2", text, flags=re.M)


def move_vhost_ports(text: str) -> str:
    text = re.sub(r"(<VirtualHost[ \t]+(?:\*|_default_)):80>", r"\1:8080>", text)
    return re.sub(r"(<VirtualHost[ \t]+(?:\*|_default_)):443>", r"\1:8443>", text)


def configure_apache_ports():
    ports_conf = "/etc/apache2/ports.conf"
    if os.path.exists(ports_conf):
        with open(ports_conf) as f:
            content = f.read()
        moved = move_listen_ports(content)
        if moved != content:
            if not core.DRY_RUN:
                with open(ports_conf, "w") as f:
                    f.write(moved)
            else:
                core.step(f"[dry-run] Would update ports in {ports_conf}")

    default_conf = "/etc/apache2/sites-available/000-default.conf"
    if os.path.exists(default_conf):
        with open(default_conf) as f:
            content = f.read()
        if "<VirtualHost *:8080>" not in content:
            content = re.sub(r"<VirtualHost \*:80>", "<VirtualHost *:8080>", content)
            if not core.DRY_RUN:
                with open(default_conf, "w") as f:
                    f.write(content)

    # Silence AH00558 ("Could not reliably determine the server's fully qualified
    # domain name") by giving Apache a global ServerName — unless one already exists.
    servername_conf = "/etc/apache2/conf-available/servername.conf"
    if not core.DRY_RUN and os.path.isdir("/etc/apache2/conf-available") and not os.path.exists(servername_conf):
        try:
            existing = ""
            for pth in ["/etc/apache2/apache2.conf"] + glob.glob("/etc/apache2/conf-enabled/*.conf"):
                try:
                    with open(pth) as f:
                        existing += f.read()
                except OSError:
                    pass
            if not re.search(r"^\s*ServerName\s", existing, re.MULTILINE):
                with open(servername_conf, "w") as f:
                    f.write("ServerName localhost\n")
                subprocess.run(["a2enconf", "servername"], capture_output=True)
        except Exception:
            pass

def apache_test():
    return core.run(["/usr/sbin/apache2ctl", "configtest"])


def validate_apache():
    test = apache_test()

    if test.returncode != 0:
        return False, test.stdout + test.stderr

    return True, "Syntax OK"


def reload_apache():
    core.mark_reload("apache2")


def ensure_modules():
    for mod in ("rewrite", "ssl"):
        core.run(["/usr/sbin/a2enmod", mod])


def enable_site(domain):
    return core.run(["/usr/sbin/a2ensite", f"{domain}.conf"])


def disable_site_cmd(domain):
    return core.run(["/usr/sbin/a2dissite", f"{domain}.conf"])


def write_vhost(domain, content):
    path = f"{core.APACHE_SITES_AVAILABLE}/{domain}.conf"

    core.safe_write(path, content)

    return path


def create_docroot(docroot, domain):
    Path(docroot).mkdir(parents=True, exist_ok=True)

    index = Path(docroot) / "index.html"

    if not index.exists():
        index.write_text(
            f"<html><body><h1>{domain}</h1></body></html>"
        )


def http_vhost(domain, docroot):
    return f"""
<VirtualHost *:8080>
    ServerName {domain}
    ServerAlias www.{domain}

    DocumentRoot "{docroot}"

    <Directory "{docroot}">
        Options Indexes FollowSymLinks
        AllowOverride All
        Require all granted
    </Directory>
</VirtualHost>
"""


def https_vhost(domain, docroot, cert, key):
    return f"""
<VirtualHost *:8080>
    ServerName {domain}
    ServerAlias www.{domain}

    RewriteEngine On
    RewriteRule ^ https://%{{HTTP_HOST}}%{{REQUEST_URI}} [R=301,L]
</VirtualHost>

<VirtualHost *:8443>
    ServerName {domain}
    ServerAlias www.{domain}

    DocumentRoot "{docroot}"

    SSLEngine On
    SSLCertificateFile {cert}
    SSLCertificateKeyFile {key}

    <Directory "{docroot}">
        Options Indexes FollowSymLinks
        AllowOverride All
        Require all granted
    </Directory>
</VirtualHost>
"""


def make_self_signed(domain):
    ssl_dir = f"/etc/ssl/{domain}"
    os.makedirs(ssl_dir, exist_ok=True)

    cert = f"{ssl_dir}/{domain}.crt"
    key  = f"{ssl_dir}/{domain}.key"

    result = core.run([
        "openssl", "req", "-x509", "-nodes",
        "-days", "365", "-newkey", "rsa:2048",
        "-keyout", key,
        "-out", cert,
        "-subj", f"/CN={domain}"
    ])

    if result.returncode != 0:
        return None, None, result.stderr

    return cert, key, None
