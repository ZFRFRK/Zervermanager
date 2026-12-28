"""HTTPS for IP addresses and local names, signed by this server's own CA."""
from __future__ import annotations

import ipaddress
import os
import re

from . import core
from . import nginx as nginx_mod

CA_DIR = "/etc/zervermanager/ca"
CERT_DIR = "/etc/zervermanager/certs"
PRIVATE_SUFFIXES = (".local", ".lan", ".test", ".home.arpa", ".internal", ".localhost")
_NAME_RE = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*")


def _ip(name: str):
    try:
        return ipaddress.ip_address(name)
    except ValueError:
        return None


def is_local(name: str) -> bool:
    """True when no public certificate authority could verify `name`."""
    address = _ip(name)
    if address:
        return not address.is_global
    return "." not in name or name.endswith(PRIVATE_SUFFIXES)


def _openssl(*args: str) -> bool:
    result = core.run(["openssl", *args])
    if result.returncode != 0:
        core.err(result.stderr.strip()[-400:])
    return result.returncode == 0


def ensure_ca() -> bool:
    key, crt = f"{CA_DIR}/ca.key", f"{CA_DIR}/ca.crt"
    if os.path.exists(key) and os.path.exists(crt):
        return True
    os.makedirs(CA_DIR, mode=0o700, exist_ok=True)
    host = os.uname().nodename[:40]
    if not _openssl("req", "-x509", "-newkey", "rsa:3072", "-nodes", "-days", "3650", "-sha256",
                    "-subj", f"/CN=Zervermanager CA ({host})",
                    "-addext", "keyUsage=critical,keyCertSign,cRLSign",
                    "-keyout", key, "-out", crt):
        return False
    os.chmod(key, 0o600)
    return True


def make_certificate(name: str):
    """Create a CA-signed certificate. Returns (crt, key) or None."""
    if not ensure_ca():
        return None
    os.makedirs(CERT_DIR, mode=0o700, exist_ok=True)
    base = f"{CERT_DIR}/{name.replace(':', '_')}"
    san = f"IP:{name}" if _ip(name) else f"DNS:{name}"
    with open(f"{base}.ext", "w") as f:
        f.write(f"subjectAltName={san}\nbasicConstraints=CA:FALSE\n"
                "keyUsage=digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\n"
                "authorityKeyIdentifier=keyid\n")
    # Browsers reject certificates that live much longer than a year.
    if not (_openssl("req", "-newkey", "rsa:2048", "-nodes", "-subj", f"/CN={name[:64]}",
                     "-keyout", f"{base}.key", "-out", f"{base}.csr")
            and _openssl("x509", "-req", "-in", f"{base}.csr", "-CA", f"{CA_DIR}/ca.crt",
                         "-CAkey", f"{CA_DIR}/ca.key", "-CAcreateserial", "-days", "397",
                         "-sha256", "-extfile", f"{base}.ext", "-out", f"{base}.crt")):
        return None
    os.chmod(f"{base}.key", 0o600)
    return f"{base}.crt", f"{base}.key"


def vhost(name: str, crt: str, key: str, port: int = 80) -> str:
    """A port 443 front end that forwards to the site already served on port 80."""
    address = _ip(name)
    shown = f"[{name}]" if address and address.version == 6 else name
    listen = "[::]:443" if address and address.version == 6 else "443"
    # Browsers send no SNI for an IP address, so that block must be the default.
    default = " default_server" if address else ""
    return f"""server {{
    listen {listen} ssl{default};
    server_name {shown};
    ssl_certificate {crt};
    ssl_certificate_key {key};
    client_max_body_size 512m;
    location / {{
        proxy_pass http://127.0.0.1:{port};
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $http_connection;
    }}
}}
"""


def issue(name: str) -> bool:
    name = name.strip().lower()
    if not (_ip(name) or (len(name) <= 253 and _NAME_RE.fullmatch(name))):
        core.err("Enter a domain name or an IP address.")
        return False
    if core.DRY_RUN:
        core.step(f"[dry-run] Would create a local certificate for {name}")
        return True
    nginx_mod.free_web_ports()          # before nginx is installed, so it can start
    if not nginx_mod.ensure_nginx():
        return False
    pair = make_certificate(name)
    if not pair:
        return False
    # Forward to the nginx site of this name if there is one, else straight to Apache.
    has_site = os.path.exists(f"{core.NGINX_SITES_AVAILABLE}/{name}.conf")
    port = 8080 if not has_site and core.is_installed("apache2") else 80
    site = f"{name.replace(':', '_')}-local-ssl"
    nginx_mod.write_nginx_vhost(site, vhost(name, *pair, port=port))
    nginx_mod.nginx_enable_site(site)
    if not nginx_mod.start_nginx():
        nginx_mod.nginx_disable_site(site)
        return False
    core.ok(f"HTTPS is on: https://{name}")
    core.info(f"Install {CA_DIR}/ca.crt on each testing device to remove browser warnings.")
    return True
