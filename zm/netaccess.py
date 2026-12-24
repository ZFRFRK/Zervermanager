from __future__ import annotations

from . import webauth

import fcntl
import ipaddress
import json
import os
import re
import shutil
import signal
import socket
import socketserver
import subprocess
import sys
import time

from . import auth
from . import constants
from . import core
from . import qrcodegen
from . import safety
from . import webserver
from .constants import C
import contextlib


class _WebServer(socketserver.ThreadingTCPServer):
    """Multi-threaded TCP server. SO_REUSEPORT intentionally removed (Phase 0):
    a stale instance must not silently share the port with a new one."""
    allow_reuse_address = True

    def server_bind(self):
        # SO_REUSEPORT deliberately NOT set here — see plan.md §5.6 Phase 0.
        # allow_reuse_address (SO_REUSEADDR) is sufficient and does not let
        # two live processes share the same port simultaneously.
        super().server_bind()

def _find_free_port(preferred, max_tries=10):
    """Return *preferred* if available, else the next free port up to preferred+max_tries.
    Ports reserved for Apache are never returned."""
    for port in range(preferred, preferred + max_tries):
        if port in core.APACHE_BACKEND_PORTS:
            continue
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                s.bind(("0.0.0.0", port))
            return port
        except OSError:
            continue
    return None

def _port_is_busy(port) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("0.0.0.0", port))
        return False
    except OSError:
        return True

def _port_owner(port):
    """(name, pid) of every process listening on *port* — via ss, else lsof.
    ss -p only shows other users' processes as root, which is how this app runs.
    Returns [] when nothing listens or the platform has neither tool."""
    try:
        out = subprocess.run(["ss", "-ltnp", f"sport = :{port}"],
                             capture_output=True, text=True, timeout=5).stdout or ""
        pairs, seen = [], set()
        for name, pid in re.findall(r'users:\(\("([^"]+)",pid=(\d+)', out):
            if (name, pid) not in seen:
                seen.add((name, pid))
                pairs.append((name, int(pid)))
        if pairs:
            return pairs
    except Exception:
        pass
    try:
        out = subprocess.run(["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN"],
                             capture_output=True, text=True, timeout=5).stdout or ""
        pairs = []
        for line in out.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                pairs.append((parts[0], int(parts[1])))
        return pairs
    except Exception:
        return []

def _kill_port_owners(port, owners) -> bool:
    """SIGTERM the listeners, escalate to SIGKILL, then verify the port is free."""
    for _, pid in owners:
        with contextlib.suppress(Exception):
            os.kill(pid, signal.SIGTERM)
    time.sleep(1.0)
    alive = []
    for _, pid in owners:
        try:
            os.kill(pid, 0)          # still exists?
            alive.append(pid)
        except OSError:
            pass
    for pid in alive:
        with contextlib.suppress(Exception):
            os.kill(pid, signal.SIGKILL)
    if alive:
        time.sleep(0.5)
    return not _port_is_busy(port)

def _warn_if_apache_port_blocked(ports_conf="/etc/apache2/ports.conf"):
    """Apache is configured to Listen on 8080. If some other process already owns that
    port, Apache fails with "(98)Address already in use" — say so, and say who it is."""
    try:
        if not os.path.exists(ports_conf):
            return
        with open(ports_conf) as f:
            if not re.search(r"^\s*Listen\s+(?:\S+:)?8080\b", f.read(), re.MULTILINE):
                return
        out = subprocess.run(["ss", "-H", "-ltnp", "sport = :8080"],
                             capture_output=True, text=True, timeout=5).stdout
        owners = re.findall(r'users:\(\("([^"]+)",pid=(\d+)', out)
        others = [(n, p) for n, p in owners if n not in ("apache2", "httpd")]
        if others:
            who = ", ".join(f"{n} (pid {p})" for n, p in others)
            core.warn(f"Port 8080 is in use by {who}.")
            core.warn("Apache is configured to listen on 8080, so it will not start until that process is stopped.")
            core.warn("Find it with:  ss -ltnp 'sport = :8080'    stop it with:  kill <pid>")
    except Exception:
        pass            # purely advisory — never block startup


def _ensure_ufw_allows_port(port: int) -> None:
    """If UFW is active, make sure the Web UI port is open. Without this a LAN
    phone gets ERR_CONNECTION_REFUSED even though the server bound 0.0.0.0 —
    the firewall answers before the listener ever sees the packet. Also covers
    the fallback-port case: 8090 may be allowed while a busy-8090 run moves to
    8091, which nothing else ever opens."""
    if shutil.which("ufw") is None:
        return
    try:
        status = subprocess.run(["ufw", "status"], capture_output=True,
                                text=True, timeout=8).stdout or ""
        if "Status: active" not in status:
            return
        for line in status.splitlines():
            if re.match(rf"\s*{port}/(?:tcp|udp)\s+ALLOW", line) or \
               re.match(rf"\s*{port}\s+ALLOW", line):
                return                      # already open — nothing to do
        r = subprocess.run(["ufw", "allow", f"{port}/tcp"],
                           capture_output=True, text=True, timeout=8)
        if r.returncode == 0:
            print(f"  {C.DIM}UFW: opened port {port}/tcp for the Web UI.{C.RESET}")
        else:
            core.warn(f"UFW is active but port {port} could not be opened: "
                 f"{(r.stderr or r.stdout or '').strip()}")
    except Exception as exc:
        core.warn(f"Could not check UFW for the Web UI port: {exc}")


#  WIP-PHONE-ACCESS: the "Connect from your phone" feature is WORK IN
#  PROGRESS and does NOT yet work from actual phones. Paused 2026-11-13:
#  the phone's packets never reach the server (router/AP-side block —
#  tcpdump confirmed zero inbound from the phone; PC works fine).
#  Debugging is on hold at the user's request. The scan, /api/access and
#  the console QR below are kept intact; the web UI shows a WIP notice
#  and the API returns "wip": true. Search "WIP-PHONE-ACCESS" for every
#  touchpoint (this file: this banner, _print_phone_access, the boot
#  call in start_web_ui; web_config: index.html, app.js, style.css).

#  Connect from phone — reachable-address scan (stdlib only)
#  Lists every way a phone could currently reach the Web UI: LAN, Tailscale,
#  WireGuard, ZeroTier. No third-party modules; phone needs only a browser.

_TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")   # CGNAT range Tailscale uses
_IFACE_SKIP = ("lo", "docker", "veth", "vethernet", "br-", "virbr", "podman", "cni",
               "flannel", "kube", "vmnet", "vmware", "virtualbox")
_ACCESS_NOTES = {
    "lan": "phone on the same Wi-Fi/LAN",
    "tailscale": "phone needs the Tailscale app (same tailnet)",
    "wireguard": "phone needs the WireGuard tunnel",
    "zerotier": "phone needs the ZeroTier app (same network)",
}
_ACCESS_LABELS = {"lan": "LAN", "tailscale": "Tailscale", "wireguard": "WireGuard", "zerotier": "ZeroTier"}


def _iter_iface_ipv4s():
    """Yield (iface_name, 'a.b.c.d') for every IPv4 address of this machine.
    Order tried: SIOCGIFCONF ioctl (Linux, stdlib fcntl) -> `ip` -> `ipconfig`
    (Windows dev boxes) -> the single default-route address."""
    # 1) Linux ioctl — the dependency-free way to see every interface.
    try:
        import array
        import struct
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            buf = array.array("B", b"\x00" * 8192)
            size = struct.unpack(
                "iL",
                fcntl.ioctl(s.fileno(), 0x8912,  # SIOCGIFCONF
                            struct.pack("iL", len(buf), buf.buffer_info()[0]))
            )[0]
            raw = buf.tobytes()
            found = False
            for i in range(0, min(size, len(raw)), 40):
                name = raw[i:i + 16].split(b"\x00", 1)[0].decode("ascii", "ignore")
                yield name, socket.inet_ntoa(raw[i + 20:i + 24])
                found = True
            if found:
                return
        finally:
            s.close()
    except Exception:
        pass
    # 2) iproute2 (present on every Debian).
    try:
        out = subprocess.run(["ip", "-4", "-o", "addr"], capture_output=True,
                             text=True, timeout=5).stdout
        for line in out.splitlines():
            m = re.search(r"inet\s+(\d+\.\d+\.\d+\.\d+)", line)
            if m:
                name = line.split(":")[1].strip() if ":" in line else "?"
                yield name, m.group(1)
        if out.strip():
            return
    except Exception:
        pass
    # 3) Windows ipconfig (only relevant on dev machines).
    try:
        out = subprocess.run(["ipconfig"], capture_output=True, text=True, timeout=5).stdout
        iface = "?"
        for line in out.splitlines():
            t = line.strip()
            if t.endswith(":") and "adapter" in t.lower():
                iface = t[:-1]
                # "Ethernet adapter vEthernet (…)" → "vEthernet (…)"
                low = iface.lower()
                if " adapter " in low:
                    iface = iface[low.index(" adapter ") + 9:].strip() or iface
            m = re.match(r"IPv4[^\d]*(\d+\.\d+\.\d+\.\d+)", t)
            if m:
                yield iface, m.group(1)
        if out.strip():
            return
    except Exception:
        pass
    # 4) Last resort: the outbound address only (previous behaviour).
    ip = core.detect_server_ip()
    if ip:
        yield "?", ip


def _classify_addr(name: str, ip: str):
    """Return an access kind for (interface, ip), or None to hide it."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return None
    if addr.version != 4 or addr.is_loopback:
        return None
    n = (name or "").lower()
    if n.startswith("tailscale") or addr in _TAILSCALE_NET:
        return "tailscale"
    if n.startswith("zt"):
        return "zerotier"
    if n.startswith("wg"):
        return "wireguard"
    if any(n == s or n.startswith(s) for s in _IFACE_SKIP):
        return None
    if addr.is_private:
        return "lan"
    return None


def _tailscale_magic_dns() -> str:
    """The MagicDNS name (host.tailnet.ts.net), if the tailscale CLI is around."""
    exe = shutil.which("tailscale")
    if not exe:
        return ""
    try:
        out = subprocess.run([exe, "status", "--json"], capture_output=True,
                             text=True, timeout=4)
        data = json.loads(out.stdout or "{}")
        dns = str(((data.get("Self") or {}).get("DNSName")) or "").strip(".").lower()
        return dns if dns and "." in dns else ""
    except Exception:
        return ""


def enumerate_access_hosts(port: int = constants.WEB_UI_DEFAULT_PORT) -> dict:
    """Every way a phone could currently reach the Web UI."""
    hosts, seen = [], set()
    for name, ip in _iter_iface_ipv4s():
        kind = _classify_addr(name, ip)
        if not kind or ip in seen:
            continue
        seen.add(ip)
        hosts.append({"ip": ip, "iface": name, "kind": kind,
                      "url": f"http://{ip}:{port}", "note": _ACCESS_NOTES[kind]})
    hosts.sort(key=lambda h: ({"lan": 0, "tailscale": 1, "wireguard": 2,
                               "zerotier": 3}.get(h["kind"], 9), h["ip"]))
    return {"port": port, "bind": "0.0.0.0", "hosts": hosts,
            "magic_dns": _tailscale_magic_dns(),
            "wip": True}   # WIP-PHONE-ACCESS: feature not yet phone-verified


def _ascii_qr(text: str, quiet: int = 2) -> str:
    """QR as terminal text, half-block rendered with explicit ANSI colours —
    light modules get a white background and dark modules a black one, so the
    symbol is true dark-on-light on every terminal theme and phone cameras
    always decode it. No external dependencies."""
    qr = qrcodegen.QrCode.encode_text(text, qrcodegen.QrCode.Ecc.MEDIUM)
    size = qr.get_size()
    n = size + quiet * 2
    esc = "\x1b["
    fg = {"l": esc + "97m", "d": esc + "30m"}     # top half colour
    bg = {"l": esc + "47m", "d": esc + "40m"}     # bottom half colour

    def dark(x, y):
        return (quiet <= x < quiet + size and quiet <= y < quiet + size
                and qr.get_module(x - quiet, y - quiet))

    rows = []
    for y in range(0, n, 2):
        parts, last_f, last_b = [], None, None
        for x in range(n):
            top = "l" if not dark(x, y) else "d"
            bot = "l" if (y + 1 < n and not dark(x, y + 1)) else "d"
            if last_f != fg[top]:
                parts.append(fg[top])
                last_f = fg[top]
            if last_b != bg[bot]:
                parts.append(bg[bot])
                last_b = bg[bot]
            parts.append("▀")
        parts.append(esc + "0m")
        rows.append("    " + "".join(parts))
    return "\n".join(rows)


def _print_phone_access(access: dict) -> None:
    """Console 'connect from your phone' block, with two scannable QRs:
    one for the LAN address, one for the tailnet (works from anywhere)."""
    hosts = access.get("hosts") or []
    if not hosts:
        print(f"  {C.DIM}  Phone access: no reachable addresses found"
              f" (no LAN/VPN interfaces up).{C.RESET}")
        return
    print(f"  {C.BOLD}  Connect from your phone:{C.RESET}")
    # WIP-PHONE-ACCESS: surface the unfinished state right in the boot output.
    print(f"  {C.YELLOW}  WIP — this does not work from phones yet (debugging paused).{C.RESET}")
    for h in hosts:
        label = _ACCESS_LABELS.get(h["kind"], h["kind"])
        print(f"    • {label:<9} {h['url']}{C.DIM}  ({h['note']}){C.RESET}")
    port = access.get("port", constants.WEB_UI_DEFAULT_PORT)
    dns = access.get("magic_dns")
    if dns:
        print(f"    • {'MagicDNS':<9} http://{dns}:{port}"
              f"{C.DIM}  (needs Tailscale with MagicDNS on the phone){C.RESET}")

    lan = next((h for h in hosts if h["kind"] == "lan"), hosts[0])
    tail = next((h for h in hosts if h["kind"] == "tailscale"), None)

    def _print_qr(label: str, url: str) -> None:
        try:
            print(f"\n  {C.BOLD}  {label}{C.RESET}  {C.CYAN}{url}{C.RESET}")
            for line in _ascii_qr(url).splitlines():
                print(line)
        except Exception:
            pass

    _print_qr("On this Wi-Fi:", lan["url"])
    if tail:
        _print_qr("From anywhere (Tailscale):", tail["url"])
        if dns:
            print(f"    {C.DIM}  MagicDNS link: http://{dns}:{port}{C.RESET}")
    print(f"\n  {C.DIM}  Scan with the phone's camera, or type the URL."
          f" Both QRs are also in the Web UI: Dashboard → 'Connect from phone'.{C.RESET}")


def _tailscale_self_info():
    """(tailnet_ipv4, magic_dns) of this node, from `tailscale status --json`."""
    exe = shutil.which("tailscale")
    if not exe:
        return "", ""
    try:
        out = subprocess.run([exe, "status", "--json"], capture_output=True,
                             text=True, timeout=6).stdout or ""
        data = json.loads(out)
        self_ = data.get("Self") or {}
        ips = self_.get("TailscaleIPs") or []
        v4 = next((i for i in ips if ":" not in i), "")
        dns = str(self_.get("DNSName") or "").strip(".").lower()
        return v4, dns
    except Exception:
        return "", ""


def _tailscale_auth_qr(url: str) -> None:
    """Show the tailscale login URL as text + scannable QR, so the approval
    can be done straight from a phone camera at the console."""
    print(f"\n  {C.BOLD}  Approve this server in your tailnet:{C.RESET}")
    print(f"  {C.CYAN}  {url}{C.RESET}")
    try:
        for line in _ascii_qr(url).splitlines():
            print(line)
        print(f"  {C.DIM}  (Scan with any phone camera — opens the approval page){C.RESET}\n")
    except Exception:
        pass


def _offer_tailscale_setup() -> None:
    """WIP-PHONE-ACCESS: when the user picks the Web UI, offer to install
    Tailscale (official install script) and connect the node, so the UI is
    reachable from anywhere via the tailnet — not just on the LAN."""
    if not sys.stdin.isatty() or core.DRY_RUN:
        return
    if shutil.which("tailscale") is None:
        if not core.prompt_confirm("Install Tailscale so you can reach this UI from anywhere?"):
            return
        core.info("Installing Tailscale (official install script)...")
        if shutil.which("curl") is None:
            core.run(["apt-get", "install", "-y", "curl"])
        collected = []
        try:
            proc = subprocess.Popen(["sh", "-c", "curl -fsSL https://tailscale.com/install.sh | sh"],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            for line in proc.stdout:
                collected.append(line)
                t = line.rstrip()
                # stream the meaningful lines live (same filter style as run_live)
                if re.match(r"^(Get:|Fetched|Reading|Setting up|Unpacking|Selecting|Processing|Preparing|Removing)", t):
                    print(f"    {t}")
            proc.wait()
        except Exception as exc:
            core.warn(f"Tailscale install script failed to run: {exc}")
            return
        if proc.returncode != 0 or shutil.which("tailscale") is None:
            core.err("Tailscale could not be installed — continuing without it.")
            # surface the error lines the progress filter would have hidden
            problems = [l.rstrip() for l in collected
                        if re.match(r"^\s*(E:|Err:|W:|curl:)", l) or "error" in l.lower()]
            for l in problems[-10:]:
                core.warn(l[:240])
            if not problems and collected:
                core.warn("Last output line: " + collected[-1].rstrip()[:230])
            return
        core.ok("Tailscale installed.")
    v4, dns = _tailscale_self_info()
    if v4:
        core.ok(f"Tailscale already connected (tailnet IP {v4}).")
        return
    if not core.prompt_confirm("Connect this server to your tailnet now (tailscale up)?"):
        return
    core.info("Starting Tailscale — approve the login URL below when it appears (waiting for you)...")
    auth_url = None
    try:
        proc = subprocess.Popen(["tailscale", "up"],
                                stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)
        for line in proc.stdout:
            print(f"    {line}", end="")
            m = re.search(r"https://login\.tailscale\.com/a/[A-Za-z0-9]+", line)
            if m and not auth_url:
                auth_url = m.group(1)
                _tailscale_auth_qr(auth_url)
        proc.wait()
    except Exception as exc:
        core.warn(f"tailscale up failed: {exc}")
        return
    v4, dns = _tailscale_self_info()
    if v4:
        core.ok(f"Tailscale connected — tailnet IP {v4}" + (f" ({dns})" if dns else ""))
        print(f"  {C.DIM}  The tailnet address + QR appear in 'Connect from your phone' below.{C.RESET}")
    else:
        core.warn("Tailscale did not connect — finish the login and re-run, or run 'tailscale up' manually.")


def start_web_ui():
    # Single-instance lock
    if not auth.acquire_instance_lock():
        core.err("Another instance of Zervermanager is already running. "
            "If this is wrong, remove /var/lib/zervermanager/lock/instance.lock")
        sys.exit(1)

    # Startup journal recovery
    safety._startup_journal_recovery()
    if safety.is_safe_mode():
        core.warn("SAFE MODE: an interrupted transaction was detected. "
             "Only read-only and recovery routes are available until it is resolved.")

    # Startup self-check (lint)
    safety.startup_selfcheck()

    # Start watchdog thread
    safety.watchdog_start()

    # Prune old trash entries
    with contextlib.suppress(Exception):
        safety.trash_purge()

    # Auth is intentionally disabled (open control panel)

    # Port & bind address
    PREFERRED_PORT = constants.WEB_UI_DEFAULT_PORT
    _env_port = os.environ.get("ZM_PORT", "").strip()
    if _env_port.isdigit():
        if int(_env_port) in core.APACHE_BACKEND_PORTS:
            core.warn(f"ZM_PORT={_env_port} is reserved for Apache — using {constants.WEB_UI_DEFAULT_PORT} instead.")
        else:
            PREFERRED_PORT = int(_env_port)

    # Default: bind to all interfaces so the Web UI is reachable from the
    # admin's browser. Login is disabled; use --listen 127.0.0.1 to restrict
    # access to loopback only.
    LISTEN_ADDR = "0.0.0.0"
    if "--listen" in sys.argv:
        idx = sys.argv.index("--listen")
        if idx + 1 < len(sys.argv):
            LISTEN_ADDR = sys.argv[idx + 1]
    if LISTEN_ADDR == "127.0.0.1":
        core.warn("Web UI bound to 127.0.0.1 — only accessible from this machine.")

    # Register manager port as protected
    auth._PROTECTED_PORTS.add(PREFERRED_PORT)

    _warn_if_apache_port_blocked()

    # WIP-PHONE-ACCESS: optional Tailscale install/connect so the Web UI is
    # reachable from anywhere, not just the LAN. Fully skippable.
    if LISTEN_ADDR != "127.0.0.1":
        try:
            _offer_tailscale_setup()
        except Exception as exc:
            core.warn(f"Tailscale setup skipped: {exc}")

    web_dir = os.path.join(core.ROOT_DIR, 'web_config')
    os.makedirs(web_dir, exist_ok=True)

    # Port selection
    # If the preferred port is taken, ask: free it (shows what holds it) or fall back.
    PORT = None
    if not _port_is_busy(PREFERRED_PORT):
        PORT = _find_free_port(PREFERRED_PORT)
    else:
        owners = _port_owner(PREFERRED_PORT)
        who = ", ".join(f"{n} (pid {p})" for n, p in owners)
        if owners and sys.stdin.isatty():
            core.warn(f"Port {PREFERRED_PORT} is in use by {who}.")
            print()
            print(f"  {C.BOLD}How would you like to proceed?{C.RESET}")
            print(f"  1. Kill {who} and use port {PREFERRED_PORT}")
            print("  2. Leave it running and use the next available port")
            while True:
                choice = input("  Choice [2]: ").strip() or "2"
                if choice in ("1", "2"):
                    break
                core.warn("Please enter 1 or 2.")
            if choice == "1":
                if _kill_port_owners(PREFERRED_PORT, owners):
                    PORT = PREFERRED_PORT
                    core.ok(f"Freed port {PREFERRED_PORT}.")
                else:
                    core.warn("Could not free the port — falling back.")
        else:
            # Headless / unknown owner: keep the old silent-fallback behaviour.
            if who:
                core.warn(f"Port {PREFERRED_PORT} is in use by {who} — using the next available port.")
        if PORT is None:
            PORT = _find_free_port(PREFERRED_PORT)
    if PORT is None:
        core.err(f"No free port found in range {PREFERRED_PORT}-{PREFERRED_PORT + 9}.")
        core.err("Stop any service using those ports and try again.")
        sys.exit(1)

    try:
        httpd = _WebServer((LISTEN_ADDR, PORT), webserver.WebUIHandler)
    except OSError as exc:
        core.err(f"Cannot bind to {LISTEN_ADDR}:{PORT}: {exc}")
        sys.exit(1)

    # If UFW is enabled, open the UI port — otherwise phones/LAN get refused.
    if LISTEN_ADDR != "127.0.0.1":
        _ensure_ufw_allows_port(PORT)

    ip = core.detect_server_ip() or "127.0.0.1"
    display_addr = "127.0.0.1" if LISTEN_ADDR == "127.0.0.1" else ip
    if PORT != PREFERRED_PORT:
        core.warn(f"Port {PREFERRED_PORT} was busy — using port {PORT} instead.")
    print(f"\n  {C.GREEN}\u2713 Web Configuration started.{C.RESET}")
    if not webauth.stored_hash():
        core.warn("No web password is set. Set one with: sudo python3 zervermanager.py passwd")
    print(f"  {C.CYAN}Please open your browser to: http://{display_addr}:{PORT}{C.RESET}")
    if safety.is_safe_mode():
        print(f"  {C.RED}  SAFE MODE ACTIVE — recovery only.{C.RESET}")
    print(f"  {C.DIM}Press Ctrl+C to stop the web server and exit.{C.RESET}\n")
    # WIP-PHONE-ACCESS: the scan still runs at boot (and /api/access still
    # works), but the feature is NOT yet verified from an actual phone —
    # see the WIP banner comment above the phone-access block.
    # Connect-from-phone: scan every way a phone could reach the UI right now.
    if LISTEN_ADDR != "127.0.0.1":
        try:
            _print_phone_access(enumerate_access_hosts(port=PORT))
        except Exception as exc:
            core.warn(f"Phone-access scan failed: {exc}")

    with httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print(f"\n  {C.YELLOW}Stopping Web UI...{C.RESET}")
            safety.watchdog_stop()
            httpd.shutdown()
            sys.exit(0)
