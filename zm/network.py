from __future__ import annotations

import json

import re

import ipaddress

import glob

import os
import shutil
import subprocess

from . import core
from .constants import C


#  Server IP management (Debian 12)

NETWORK_INTERFACES = "/etc/network/interfaces"


def _read_interfaces():
    if not os.path.isfile(NETWORK_INTERFACES):
        return None
    with open(NETWORK_INTERFACES) as f:
        return f.read()


def _parse_interfaces(content):
    """Return list of dicts: {name, method, options{}}."""
    interfaces = []
    current    = None

    for line in content.splitlines():
        stripped = line.strip()

        if stripped.startswith("iface "):
            parts = stripped.split()
            if len(parts) >= 4:
                if current:
                    interfaces.append(current)
                current = {
                    "name":    parts[1],
                    "family":  parts[2],
                    "method":  parts[3],
                    "options": {},
                }
        elif current and stripped and not stripped.startswith("#"):
            if " " in stripped:
                key, _, val = stripped.partition(" ")
                current["options"][key] = val

    if current:
        interfaces.append(current)

    return interfaces


def _replace_iface_block(content, iface_name, new_block):
    """Replace the auto + iface block for iface_name with new_block."""
    lines     = content.splitlines(keepends=True)
    new_lines = []
    skip      = False
    inserted  = False

    i = 0
    while i < len(lines):
        line     = lines[i]
        stripped = line.strip()

        # Replace 'auto <iface>' line
        if stripped == f"auto {iface_name}":
            if not inserted:
                new_lines.append(new_block + "\n")
                inserted = True
            skip = True
            i += 1
            continue

        # Replace 'iface <iface> ...' line (if auto was missing)
        if stripped.startswith(f"iface {iface_name} "):
            if not inserted:
                new_lines.append(new_block + "\n")
                inserted = True
            skip = True
            i += 1
            continue

        # Skip indented option lines that belong to the replaced block
        if skip:
            if line.startswith((" ", "\t")):
                i += 1
                continue
            skip = False

        new_lines.append(line)
        i += 1

    if not inserted:
        new_lines.append("\n" + new_block + "\n")

    return "".join(new_lines)


def _pick_interface(interfaces):
    """Numbered picker; returns selected interface dict or None."""
    if not interfaces:
        core.warn("No interfaces found in configuration.")
        return None

    print()
    for i, iface in enumerate(interfaces, 1):
        if iface["method"] == "static":
            mlabel = f"{C.GREEN}static{C.RESET}"
        else:
            mlabel = f"{C.CYAN}{iface['method']}{C.RESET}"
        print(f"  {C.BOLD}{i}.{C.RESET} {iface['name']} [{mlabel}]")
        for k, v in iface["options"].items():
            print(f"       {C.DIM}{k}: {v}{C.RESET}")

    print()
    raw = input("  Select interface: ").strip()

    # Allow exact name match for Web UI integration
    for iface in interfaces:
        if iface["name"] == raw:
            return iface

    try:
        idx = int(raw) - 1
        if 0 <= idx < len(interfaces):
            return interfaces[idx]
        core.warn("Invalid selection.")
    except ValueError:
        core.warn("Invalid input.")

    return None


def _apply_networking(iface_name, backup_path):
    apply_now = input(
        "\n  Apply changes now? Networking will restart (yes/no): "
    ).strip().lower()

    if apply_now != "yes":
        core.warn("Changes saved. Run 'systemctl restart networking' to apply.")
        return

    core.step("Restarting networking service...")
    result = core.run(["systemctl", "restart", "networking"])

    if result.returncode == 0:
        core.ok("Networking restarted successfully.")

        result2 = core.run(["ip", "addr", "show", iface_name])
        if result2.returncode == 0:
            print()
            for line in result2.stdout.splitlines():
                print(f"    {C.DIM}{line}{C.RESET}")
    else:
        core.err(f"Networking restart failed:\n{result.stderr.strip()}")
        core.warn(f"Original backed up at {backup_path} — restore with:")
        core.info(f"  cp {backup_path} {NETWORK_INTERFACES}")


def show_current_ip_config():
    core.menu_header("Current Network Configuration")

    result = core.run(["ip", "-c=never", "addr"])

    if result.returncode == 0:
        for line in result.stdout.splitlines():
            print(f"  {C.DIM}{line}{C.RESET}")
    else:
        result = core.run(["ip", "addr"])
        for line in result.stdout.splitlines():
            print(f"  {C.DIM}{line}{C.RESET}")

    print()
    if detect_netplan():
        for path in sorted(glob.glob(os.path.join(NETPLAN_DIR, "*.yaml"))):
            print(f"  {C.BOLD}{path}:{C.RESET}")
            with open(path) as f:
                print(f.read())
        return

    content = _read_interfaces()

    if content:
        print(f"  {C.BOLD}{NETWORK_INTERFACES}:{C.RESET}")
        for line in content.splitlines():
            print(f"  {C.DIM}{line}{C.RESET}")
    else:
        core.warn(f"{NETWORK_INTERFACES} not found.")

    print()


def get_bind9_service_name():
    # Use named if bind9 service isn't found
    res = subprocess.run(["systemctl", "is-active", "bind9"], capture_output=True, text=True)
    if "unknown" in res.stdout or "not-found" in res.stderr:
        return "named"
    return "bind9"

def set_interface_static():
    """Interactively set (or update) an interface to a static IP."""
    core.menu_header("Set / Change Static IP")

    content = _read_interfaces()

    if content is None:
        core.err(f"{NETWORK_INTERFACES} not found.")
        return

    iface = _pick_interface(_parse_interfaces(content))

    if not iface:
        return

    iface_name  = iface["name"]
    cur_addr    = iface["options"].get("address", "")
    cur_netmask = iface["options"].get("netmask", "255.255.255.0")
    cur_gw      = iface["options"].get("gateway", "")
    cur_dns     = iface["options"].get("dns-nameservers", "8.8.8.8 8.8.4.4")

    print(f"\n  Configuring {C.BOLD}{iface_name}{C.RESET} as static\n")

    new_addr    = input(f"  IP address    [{cur_addr}]: ").strip()    or cur_addr
    new_netmask = input(f"  Netmask       [{cur_netmask}]: ").strip() or cur_netmask
    
    gw_prefix = ""
    if new_addr and new_addr.count(".") == 3:
        gw_prefix = ".".join(new_addr.split(".")[:3]) + "."
        
    gw_prompt = f"  Gateway       [{cur_gw if cur_gw else gw_prefix}]: "
    new_gw_in   = input(gw_prompt).strip()
    
    if not new_gw_in:
        new_gw = cur_gw
    elif "." not in new_gw_in and gw_prefix:
        new_gw = gw_prefix + new_gw_in
    else:
        new_gw = new_gw_in
    new_dns     = input(f"  DNS servers   [{cur_dns}]: ").strip()     or cur_dns

    if not new_addr:
        core.err("IP address is required.")
        return

    new_block = (
        f"auto {iface_name}\n"
        f"iface {iface_name} inet static\n"
        f"    address {new_addr}\n"
        f"    netmask {new_netmask}\n"
    )

    if new_gw:
        new_block += f"    gateway {new_gw}\n"
    if new_dns:
        new_block += f"    dns-nameservers {new_dns}\n"

    backup = f"{NETWORK_INTERFACES}.bak"
    shutil.copy2(NETWORK_INTERFACES, backup)
    core.step(f"Backup saved → {backup}")

    new_content = _replace_iface_block(content, iface_name, new_block)

    core.backup_config(NETWORK_INTERFACES)
    core.write_file(NETWORK_INTERFACES, new_content)

    core.ok(f"{iface_name} updated to static {new_addr}.")
    _apply_networking(iface_name, backup)


def set_interface_dhcp():
    """Switch an interface to DHCP."""
    core.menu_header("Set Interface to DHCP")

    content = _read_interfaces()

    if content is None:
        core.err(f"{NETWORK_INTERFACES} not found.")
        return

    iface = _pick_interface(_parse_interfaces(content))

    if not iface:
        return

    iface_name = iface["name"]
    new_block  = (
        f"auto {iface_name}\n"
        f"iface {iface_name} inet dhcp\n"
    )

    backup = f"{NETWORK_INTERFACES}.bak"
    shutil.copy2(NETWORK_INTERFACES, backup)
    core.step(f"Backup saved → {backup}")

    new_content = _replace_iface_block(content, iface_name, new_block)

    core.backup_config(NETWORK_INTERFACES)
    core.write_file(NETWORK_INTERFACES, new_content)

    core.ok(f"{iface_name} set to DHCP.")
    _apply_networking(iface_name, backup)


def restore_interfaces_backup():
    """Restore /etc/network/interfaces from the .bak file."""
    backup = f"{NETWORK_INTERFACES}.bak"

    if not os.path.isfile(backup):
        core.warn(f"No backup found at {backup}.")
        return

    core.menu_header("Restore Network Interfaces Backup")

    with open(backup) as f:
        content = f.read()

    print(f"\n  {C.BOLD}Backup content:{C.RESET}")
    for line in content.splitlines():
        print(f"  {C.DIM}{line}{C.RESET}")

    if not core.prompt_confirm(f"{C.YELLOW}Restore this backup?{C.RESET}"):
        core.warn("Cancelled.")
        return

    shutil.copy2(backup, NETWORK_INTERFACES)
    core.ok(f"Restored from {backup}.")
    _apply_networking("", backup)


NETPLAN_DIR = "/etc/netplan"
NETPLAN_FILE = "99-zervermanager.yaml"


def detect_netplan():
    return bool(glob.glob(os.path.join(NETPLAN_DIR, "*.yaml")))


def current_dns(path: str = "/run/systemd/resolve/resolv.conf") -> list:
    try:
        with open(path) as f:
            return [line.split()[1] for line in f if line.startswith("nameserver ")]
    except OSError:
        return []


def netplan_yaml(iface: str, address: str = "", gateway: str = "", dns=()) -> str:
    """DHCP when `address` is empty. Every value is validated before it reaches the YAML."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,15}", iface):
        raise ValueError("Invalid interface name.")
    lines = ["network:", "  version: 2", "  ethernets:", f"    {iface}:"]
    if not address:
        return "\n".join(lines + ["      dhcp4: true"]) + "\n"
    lines += ["      dhcp4: false", f'      addresses: ["{ipaddress.ip_interface(address).with_prefixlen}"]']
    if gateway:
        lines += ["      routes:", "        - to: default", f'          via: "{ipaddress.ip_address(gateway)}"']
    if dns:
        servers = ", ".join(f'"{ipaddress.ip_address(d)}"' for d in dns)
        lines += ["      nameservers:", f"        addresses: [{servers}]"]
    return "\n".join(lines) + "\n"


def apply_netplan(content) -> bool:
    """Write (or remove, if None) our netplan file; roll back if netplan rejects it."""
    path = os.path.join(NETPLAN_DIR, NETPLAN_FILE)
    if core.DRY_RUN:
        core.step(f"[dry-run] Would update {path} and run netplan apply")
        return True
    previous = None
    if os.path.exists(path):
        with open(path) as f:
            previous = f.read()

    def put(text):
        if text is None:
            if os.path.exists(path):
                os.remove(path)
            return
        with open(path, "w") as f:
            f.write(text)
        os.chmod(path, 0o600)       # netplan warns about world-readable files

    put(content)
    result = core.run(["netplan", "generate"])
    if result.returncode != 0:
        put(previous)
        core.err(f"Netplan rejected the configuration:\n{result.stderr.strip()}")
        return False
    result = core.run(["netplan", "apply"])
    if result.returncode != 0:
        core.err(result.stderr.strip())
        return False
    core.ok("Network configuration applied.")
    return True


def list_interfaces() -> list:
    """Real network cards with their IPv4 address; the default-route one comes first."""
    try:
        links = json.loads(core.run(["ip", "-j", "addr"]).stdout or "[]")
        routes = json.loads(core.run(["ip", "-j", "route", "show", "default"]).stdout or "[]")
    except ValueError:
        return []
    primary = routes[0].get("dev") if routes else None
    found = []
    for link in links:
        name = link.get("ifname", "")
        if not name or name == "lo" or name.startswith(("docker", "veth", "br-", "virbr", "ifb", "dummy")):
            continue
        address = next((f"{a['local']}/{a['prefixlen']}" for a in link.get("addr_info", []) if a.get("family") == "inet"), "")
        found.append({"name": name, "address": address, "primary": name == primary,
                      "up": link.get("operstate") != "DOWN"})
    return sorted(found, key=lambda i: (not i["primary"], i["name"]))


def apply_interfaces(action: str, iface: str, ip: str = "", netmask: str = "", gateway: str = "") -> bool:
    """The web form on systems that use /etc/network/interfaces."""
    backup = f"{NETWORK_INTERFACES}.bak"
    content = _read_interfaces()
    if action == "restore":
        if not os.path.exists(backup):
            core.err("There is no backup to restore.")
            return False
        with open(backup) as f:
            new = f.read()
    elif content is None:
        core.err(f"{NETWORK_INTERFACES} not found.")
        return False
    else:
        block = f"auto {iface}\niface {iface} inet dhcp\n"
        if action == "static":
            try:
                address = ipaddress.ip_interface(f"{ip}/{netmask or '255.255.255.0'}")
                if gateway:
                    ipaddress.ip_address(gateway)
            except ValueError as e:
                core.err(str(e))
                return False
            block = (f"auto {iface}\niface {iface} inet static\n    address {address.ip}\n"
                     f"    netmask {address.netmask}\n" + (f"    gateway {gateway}\n" if gateway else ""))
        new = _replace_iface_block(content, iface, block)
    if core.DRY_RUN:
        core.step(f"[dry-run] Would update {NETWORK_INTERFACES}")
        return True
    if content is not None and action != "restore":
        with open(backup, "w") as f:
            f.write(content)
    with open(NETWORK_INTERFACES, "w") as f:
        f.write(new)
    if action == "restore":
        core.ok("Backup restored.")
        return core.run(["systemctl", "restart", "networking"]).returncode == 0
    core.run(["ifdown", "--force", iface])
    result = core.run(["ifup", iface])
    if result.returncode != 0:      # put the working settings back
        with open(NETWORK_INTERFACES, "w") as f:
            f.write(content)
        core.run(["ifup", iface])
        core.err(f"Could not apply, so the old settings were restored:\n{result.stderr.strip()}")
        return False
    core.ok(f"{iface} is configured.")
    return True


def has_network_confirmation(data: dict) -> bool:
    """Only the ticked checkbox value counts as consent."""
    return data.get("confirm") == "on"


def web_action(data: dict) -> bool:
    action, iface = data.get("action"), str(data.get("iface", "")).strip()
    if action == "show":
        return core.show(["ip", "addr", "show"] + ([iface] if iface else []))
    if action not in ("static", "dhcp", "restore"):
        core.err("Unknown action.")
        return False
    if not has_network_confirmation(data):
        core.err("Tick the box that you understand you may lose the connection.")
        return False
    if action != "restore" and iface not in [i["name"] for i in list_interfaces()]:
        core.err("Choose a network interface from the list.")
        return False
    apply = web_netplan if detect_netplan() else apply_interfaces
    return apply(action, iface, str(data.get("ip", "")).strip(),
                 str(data.get("netmask", "")).strip(), str(data.get("gateway", "")).strip())


def web_netplan(action: str, iface: str, ip: str = "", netmask: str = "", gateway: str = "") -> bool:
    """The web network form on netplan systems."""
    try:
        if action == "restore":
            return apply_netplan(None)
        if action == "dhcp":
            return apply_netplan(netplan_yaml(iface))
        address = ip if "/" in ip else f"{ip}/{netmask or '255.255.255.0'}"
        # A static address drops the DHCP-provided resolvers, so keep the current ones.
        return apply_netplan(netplan_yaml(iface, address, gateway, current_dns()))
    except ValueError as e:
        core.err(str(e))
        return False

def _pick_netplan_interface():
    result = subprocess.run(["ip", "-o", "link", "show"], capture_output=True, text=True)
    ifaces = []
    for line in result.stdout.splitlines():
        parts = line.split(":")
        if len(parts) > 1:
            name = parts[1].strip()
            if name != "lo" and "@" not in name:
                ifaces.append(name)
    if not ifaces:
        core.err("No network interfaces found.")
        return None

    print("\n  Available Interfaces:")
    for i, name in enumerate(ifaces, 1):
        print(f"  {i}. {name}")
    
    choice = input("  \nSelect interface number: ").strip()
    try:
        idx = int(choice) - 1
        if 0 <= idx < len(ifaces):
            return ifaces[idx]
    except ValueError:
        pass
    core.err("Invalid choice.")
    return None

def set_netplan_static():
    core.menu_header("Set Static IP (Netplan)")
    iface_name = _pick_netplan_interface()
    if not iface_name: return

    print(f"\n  Configuring {C.BOLD}{iface_name}{C.RESET} as static\n")
    
    new_addr = input("  IP address (CIDR, e.g. 192.168.1.10/24): ").strip()
    if not new_addr or "/" not in new_addr:
        core.err("Invalid IP. CIDR notation (e.g. /24) is required for Netplan.")
        return

    new_gw = input("  Gateway: ").strip()
    new_dns = input("  DNS servers (comma separated, e.g. 8.8.8.8, 8.8.4.4): ").strip()

    dns = [d.strip() for d in new_dns.split(",") if d.strip()] or current_dns()
    try:
        apply_netplan(netplan_yaml(iface_name, new_addr, new_gw, dns))
    except ValueError as e:
        core.err(str(e))


def set_netplan_dhcp():
    core.menu_header("Set Interface to DHCP (Netplan)")
    iface_name = _pick_netplan_interface()
    if not iface_name: return
    
    yaml_content = f"""network:
  version: 2
  renderer: networkd
  ethernets:
    {iface_name}:
      dhcp4: true
"""
    yaml_path = "/etc/netplan/99-zervermanager.yaml"
    
    if core.DRY_RUN:
        core.step(f"[dry-run] Would write DHCP config to {yaml_path}")
    else:
        with open(yaml_path, "w") as f:
            f.write(yaml_content)
        core.step(f"Netplan generated at {yaml_path}")
        print(f"  {C.CYAN}Applying Netplan...{C.RESET}", end=" ", flush=True)
        res = core.run(["netplan", "apply"])
        if res.returncode == 0:
            print(f"{C.GREEN}✓{C.RESET}")
            core.ok("DHCP applied.")
        else:
            print(f"{C.RED}✗{C.RESET}")
            core.err(res.stderr.strip())

def manage_server_ip():
    while True:
        core.menu_header("Manage Server IP")
        print("1. Show current IP / interface config")
        print("2. Set / change static IP")
        print("3. Set interface to DHCP")
        print("4. Restore backup (/etc/network/interfaces.bak)")
        print("0. Back")

        choice = input("  \nChoice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue

        if choice == "1":
            show_current_ip_config()
        elif choice == "2":
            if detect_netplan():
                set_netplan_static()
            else:
                set_interface_static()
        elif choice == "3":
            if detect_netplan():
                set_netplan_dhcp()
            else:
                set_interface_dhcp()
        elif choice == "4":
            restore_interfaces_backup()
        elif choice == "0":
            break
        else:
            core.warn("Invalid choice.")
