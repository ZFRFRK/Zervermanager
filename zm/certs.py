"""Let's Encrypt certificates.

nginx owns port 80 and proxies Apache sites to :8080, so Apache sites also get
their certificate through nginx.
"""
from __future__ import annotations

from . import localssl

import os
import socket

from . import apache as apache_mod
from . import auth
from . import core
from . import mail
from . import nginx as nginx_mod


def _resolves(name: str) -> bool:
    try:
        socket.getaddrinfo(name, 80)
        return True
    except OSError:
        return False


def _ensure_packages() -> bool:
    packages = ["certbot", "python3-certbot-nginx"]
    if all(core.is_installed(p) for p in packages):
        return True
    core.info("Installing Certbot...")
    core.run_live(["apt-get", "update"])
    return core.run_live(["apt-get", "install", "-y", *packages])[0] == 0


def _prepare_front_door(domain: str, names: list, server: str) -> bool:
    """Make sure an nginx server block on port 80 answers for `domain`."""
    if server == "apache":
        apache_mod.configure_apache_ports()     # frees port 80 for nginx
        core.run(["systemctl", "restart", "apache2"])
    if not nginx_mod.ensure_nginx():
        return False
    path = os.path.join(core.NGINX_SITES_AVAILABLE, f"{domain}.conf")
    if not os.path.exists(path):
        if server != "apache" and not core.DRY_RUN:
            core.err(f"No nginx site found for {domain}. Create the site first.")
            return False
        nginx_mod.write_nginx_vhost(domain, mail.nginx_front_door_vhost(" ".join(names)))
    nginx_mod.nginx_enable_site(domain)
    valid, message = nginx_mod.validate_nginx()
    if not valid:
        core.err(f"nginx configuration error:\n{message}")
        return False
    nginx_mod.reload_nginx()
    return True


def _open_firewall():
    if "Status: active" in core.run(["ufw", "status"]).stdout:
        for port in ("80/tcp", "443/tcp"):
            core.run(["ufw", "allow", port])


def issue_certificate(domain: str, email: str, server: str = "nginx") -> bool:
    """Get a certificate for an existing site and redirect it to HTTPS."""
    if localssl.is_local(domain.strip().lower()):
        core.info(f"{domain} is private, so Let's Encrypt cannot verify it. Using the local CA.")
        return localssl.issue(domain)
    try:
        domain = auth.validate_domain_input(domain)
        email = auth.validate_email_input(email)
    except ValueError as e:
        core.err(str(e))
        return False
    # Checked first: failed attempts count against Let's Encrypt's rate limits.
    if not core.DRY_RUN and not _resolves(domain):
        core.err(f"{domain} has no DNS record. Point it at this server's public IP first.")
        return False
    names = [domain]
    if not domain.startswith("www.") and (core.DRY_RUN or _resolves(f"www.{domain}")):
        names.append(f"www.{domain}")
    if not _ensure_packages():
        core.err("Could not install Certbot.")
        return False
    if not _prepare_front_door(domain, names, server):
        return False
    _open_firewall()

    command = ["certbot", "--nginx", "--non-interactive", "--agree-tos", "--no-eff-email",
               "-m", email, "--redirect", "--keep-until-expiring", "--expand",
               "--cert-name", domain]
    if os.environ.get("ZM_CERT_STAGING") == "1":
        command.append("--staging")     # untrusted test certificate, generous limits
    for name in names:
        command += ["-d", name]
    core.step("Requesting certificate...")
    result = core.run(command)
    if result.returncode != 0:
        core.err("Certbot failed. The domain must reach this server on port 80.")
        print((result.stderr or result.stdout).strip()[-800:])
        return False
    core.run(["systemctl", "enable", "--now", "certbot.timer"])
    core.ok(f"Certificate installed: https://{domain}")
    return True


def renew_certificates() -> bool:
    result = core.run(["certbot", "renew"])
    print((result.stdout or result.stderr).strip()[-1500:])
    return result.returncode == 0
