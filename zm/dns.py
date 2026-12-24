from __future__ import annotations

import os
import re

from . import core


#  BIND9 helpers

def validate_bind9():
    result = core.run(["named-checkconf"])

    if result.returncode != 0:
        return False, result.stdout + result.stderr

    return True, "Syntax OK"


def validate_zone(domain, zonefile):
    result = core.run(["named-checkzone", domain, zonefile])

    if result.returncode != 0:
        return False, result.stdout + result.stderr

    return True, "Zone OK"


def reload_bind9():
    core.mark_reload("bind9")


def zone_exists(domain):
    if not os.path.isfile(core.NAMED_CONF_LOCAL):
        return False

    with open(core.NAMED_CONF_LOCAL) as f:
        content = f.read()

    return f'zone "{domain}"' in content


def add_zone_to_conf(domain, zonefile):
    block = f"""
zone "{domain}" {{
    type master;
    file "{zonefile}";
}};
"""

    core.backup_config(core.NAMED_CONF_LOCAL)
    if core.DRY_RUN:
        core.step(f"[dry-run] Would append to { core.NAMED_CONF_LOCAL }")
    else:
        with open(core.NAMED_CONF_LOCAL, "a") as f:
            f.write(block)


def remove_zone_from_conf(domain):
    with open(core.NAMED_CONF_LOCAL) as f:
        content = f.read()

    pattern = (
        rf'\nzone "{re.escape(domain)}"'
        rf' \{{[^}}]*\}};\n'
    )

    new_content = re.sub(pattern, "\n", content)

    core.backup_config(core.NAMED_CONF_LOCAL)
    core.write_file(core.NAMED_CONF_LOCAL, new_content)


def reverse_zone_name(ip):
    parts = ip.split(".")
    return f"{parts[2]}.{parts[1]}.{parts[0]}.in-addr.arpa"


def reverse_zone_file(ip):
    parts = ip.split(".")
    return f"{core.BIND_DIR}/db.{parts[0]}.{parts[1]}.{parts[2]}"


def last_octet(ip):
    return ip.split(".")[-1]


def write_forward_zone(domain, ip, zonefile):
    serial = core.get_serial()

    content = f"""; Forward zone for {domain}
$TTL    604800
@   IN  SOA     {domain}. admin.{domain}. (
                {serial}    ; Serial
                604800      ; Refresh
                86400       ; Retry
                2419200     ; Expire
                604800 )    ; Negative TTL

@   IN  NS      {domain}.
@   IN  A       {ip}
www IN  A       {ip}
"""

    core.backup_config(zonefile)
    core.write_file(zonefile, content)


def write_reverse_zone(domain, ip, zonefile):
    serial = core.get_serial()
    octet  = last_octet(ip)

    content = f"""; Reverse zone for {domain}
$TTL    604800
@   IN  SOA     {domain}. admin.{domain}. (
                {serial}    ; Serial
                604800      ; Refresh
                86400       ; Retry
                2419200     ; Expire
                604800 )    ; Negative TTL

@       IN  NS      {domain}.
{octet}     IN  PTR     {domain}.
"""

    core.backup_config(zonefile)
    core.write_file(zonefile, content)
