"""DKIM signing for outgoing mail with OpenDKIM."""
from __future__ import annotations

import os
import re

from . import auth
from . import core
from . import dns as dns_mod

KEY_DIR = "/etc/opendkim/keys"
CONF = "/etc/opendkim.conf"
KEY_TABLE = "/etc/opendkim/KeyTable"
SIGNING_TABLE = "/etc/opendkim/SigningTable"
TRUSTED = "/etc/opendkim/TrustedHosts"
SELECTOR = "mail"
MILTER = "inet:127.0.0.1:8891"

CONFIG = f"""# Managed by Zervermanager
Syslog yes
UMask 007
UserID opendkim
Mode sv
Canonicalization relaxed/simple
KeyTable {KEY_TABLE}
SigningTable refile:{SIGNING_TABLE}
ExternalIgnoreList {TRUSTED}
InternalHosts {TRUSTED}
Socket inet:8891@127.0.0.1
PidFile /run/opendkim/opendkim.pid
"""
TRUSTED_HOSTS = "127.0.0.1\n::1\nlocalhost\n10.0.0.0/8\n172.16.0.0/12\n192.168.0.0/16\n"


def set_line(path: str, key: str, line: str):
    """Replace the line starting with `key`, or add it, keeping every other domain."""
    old = []
    if os.path.exists(path):
        with open(path) as f:
            old = [l for l in f.read().splitlines() if l and l.split()[0] != key]
    core.write_file(path, "\n".join(old + [line]) + "\n")


def record_value(text: str) -> str:
    """Join the quoted pieces of an opendkim-genkey .txt file."""
    return "".join(re.findall(r'"([^"]*)"', text))


def zone_record(value: str) -> str:
    chunks = " ".join(f'"{value[i:i + 250]}"' for i in range(0, len(value), 250))
    return f"{SELECTOR}._domainkey IN TXT ( {chunks} )\n"


def add_to_zone(zonefile: str, domain: str, value: str) -> bool:
    """Publish the key in a local BIND zone, bumping its serial. Rolls back on error."""
    with open(zonefile) as f:
        old = f.read()
    text = re.sub(rf"^{SELECTOR}\._domainkey IN TXT \(.*\)\n", "", old, flags=re.M)
    text = re.sub(r"(\d+)(\s*;\s*Serial)", lambda m: f"{int(m[1]) + 1}{m[2]}", text, count=1)
    core.write_file(zonefile, text.rstrip("\n") + "\n" + zone_record(value))
    valid, message = dns_mod.validate_zone(domain, zonefile)
    if not valid:
        core.write_file(zonefile, old)
        core.err(message)
        return False
    dns_mod.reload_bind9()
    core.apply_reloads()
    return True


def _postfix_milter():
    for name in ("smtpd_milters", "non_smtpd_milters"):
        have = core.run(["postconf", "-h", name]).stdout.strip()
        if MILTER not in have:
            core.run(["postconf", "-e", f"{name}={f'{have}, {MILTER}' if have else MILTER}"])
    core.run(["postconf", "-e", "milter_default_action=accept"])
    core.run(["postconf", "-e", "milter_protocol=6"])


def setup_dkim(domain: str) -> bool:
    try:
        domain = auth.validate_domain_input(domain)
    except ValueError as e:
        core.err(str(e))
        return False
    if not core.is_installed("postfix"):
        core.err("Install the mail server first.")
        return False
    if not all(core.is_installed(p) for p in ("opendkim", "opendkim-tools")):
        core.run_live(["apt-get", "update"])
        if core.run_live(["apt-get", "install", "-y", "opendkim", "opendkim-tools"])[0] != 0:
            core.err("Could not install OpenDKIM.")
            return False
    folder = f"{KEY_DIR}/{domain}"
    private = f"{folder}/{SELECTOR}.private"
    if core.DRY_RUN:
        core.step(f"[dry-run] Would create a key for {domain} and configure OpenDKIM and Postfix")
        return True
    os.makedirs(folder, mode=0o750, exist_ok=True)
    if not os.path.exists(private):     # never rotate a published key by accident
        result = core.run(["opendkim-genkey", "-b", "2048", "-d", domain, "-s", SELECTOR, "-D", folder])
        if result.returncode != 0:
            core.err(result.stderr.strip())
            return False
    # The opendkim user must be able to pass through these folders.
    for path in (os.path.dirname(KEY_DIR), KEY_DIR):
        os.chmod(path, 0o755)
    core.run(["chown", "-R", "opendkim:opendkim", KEY_DIR])
    core.run(["chmod", "600", private])
    core.backup_config(CONF)
    core.write_file(CONF, CONFIG)
    core.write_file(TRUSTED, TRUSTED_HOSTS)
    record = f"{SELECTOR}._domainkey.{domain}"
    set_line(KEY_TABLE, record, f"{record} {domain}:{SELECTOR}:{private}")
    set_line(SIGNING_TABLE, f"*@{domain}", f"*@{domain} {record}")
    core.run(["systemctl", "enable", "opendkim"])
    if core.run(["systemctl", "restart", "opendkim"]).returncode != 0:
        core.err("OpenDKIM did not start. Its last messages:")
        core.show(["journalctl", "-u", "opendkim", "-n", "15", "--no-pager"])
        return False
    _postfix_milter()
    core.run(["systemctl", "restart", "postfix"])
    with open(f"{folder}/{SELECTOR}.txt") as f:
        value = record_value(f.read())
    zonefile = f"{core.BIND_DIR}/db.{domain}"
    if os.path.exists(zonefile) and add_to_zone(zonefile, domain, value):
        core.ok("DNS record added to this server's zone.")
    else:
        core.info("Add this TXT record at your DNS provider:")
    print(f"  Name : {record}\n  Value: {value}")
    core.ok(f"Mail from @{domain} is now signed.")
    return True
