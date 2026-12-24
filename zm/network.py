from __future__ import annotations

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


def detect_netplan():
    return os.path.isdir("/etc/netplan")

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

    routes_block = f"\n      routes:\n        - to: default\n          via: {new_gw}" if new_gw else ""
    
    if new_dns:
        dns_list = ", ".join(f'"{d.strip()}"' for d in new_dns.split(","))
        dns_block = f"\n      nameservers:\n        addresses: [{dns_list}]"
    else:
        dns_block = ""

    yaml_content = f"""network:
  version: 2
  renderer: networkd
  ethernets:
    {iface_name}:
      dhcp4: false
      addresses:
        - {new_addr}{routes_block}{dns_block}
"""
    yaml_path = "/etc/netplan/99-zervermanager.yaml"
    
    if core.DRY_RUN:
        core.step(f"[dry-run] Would write static config to {yaml_path}")
    else:
        with open(yaml_path, "w") as f:
            f.write(yaml_content)
        core.step(f"Netplan generated at {yaml_path}")
        print(f"  {C.CYAN}Applying Netplan...{C.RESET}", end=" ", flush=True)
        res = core.run(["netplan", "apply"])
        if res.returncode == 0:
            print(f"{C.GREEN}✓{C.RESET}")
            core.ok("Static IP applied.")
        else:
            print(f"{C.RED}✗{C.RESET}")
            core.err(res.stderr.strip())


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
