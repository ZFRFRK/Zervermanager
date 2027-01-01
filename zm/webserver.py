from __future__ import annotations

from . import webfeatures

from . import webauth

from . import constants

from . import certs

import threading
import ipaddress
import http.server
import json
import os
import re
import shutil
import subprocess
import urllib.parse
from pathlib import Path

from . import apache
from . import apache_sites
from . import core
from . import dns as dns_mod
from . import docker
from . import mail
from . import mariadb
from . import menus
from . import metrics
from . import netaccess
from . import network
from . import nginx
from . import nginx_sites
from . import proxy_sites
from . import safety
from . import services
from . import sitemeta
from . import system
from . import terminal
from . import webapi
from . import wordpress
import contextlib


_STATUS_SERVICES = ("apache2", "nginx", "bind9", "mariadb", "postfix", "dovecot", "ufw")

# Site names become file names, so no path separators or leading dots.
_SITE_NAME_RE = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,252}")
# Characters that would break out of the SQL or PHP string literals.
_UNSAFE_DB_PASS_RE = re.compile(r"""['"\\$\x00-\x1f]""")


def _list_sites(available_dir: str, enabled_dir: str, server: str) -> list:
    """Describe every *.conf vhost in `available_dir` for /api/sites."""
    if not os.path.exists(available_dir):
        return []
    sites = []
    for file in sorted(os.listdir(available_dir)):
        if not file.endswith(".conf"):
            continue
        domain = file[:-5]
        meta = sitemeta.get_site_meta(domain) or {}
        sites.append({
            "domain": domain,
            "server": server,
            "type": meta.get("type", "unknown"),
            "docroot": meta.get("docroot", f"/var/www/{domain}"),
            "container_name": meta.get("container_name"),
            "host_port": meta.get("host_port"),
            "enabled": os.path.exists(f"{enabled_dir}/{file}"),
        })
    return sites


def _origin_allowed(origin: str, host: str) -> bool:
    """True when there is no Origin, or it names exactly this Host."""
    if not origin:
        return True
    parsed = urllib.parse.urlsplit(origin)
    if parsed.scheme not in ("http", "https"):
        return False
    return not host or parsed.netloc.lower() == host.lower()


# sys.stdin/stdout are process-wide, so only one streamed action may own them.
_STREAM_LOCK = threading.Lock()
_IFACE_RE = re.compile(r"[A-Za-z0-9_.:@-]{1,15}")


def _network_validation_error(data):
    """Return why a network request is invalid, or None if it is acceptable."""
    action = data.get("action")
    iface = str(data.get("iface") or "").strip()
    if action not in ("show", "static", "dhcp", "restore"):
        return "Choose a valid network action."
    if iface and not _IFACE_RE.fullmatch(iface):
        return "Invalid interface name."
    if action == "show":
        return None
    if not network.has_network_confirmation(data):
        return "Network change acknowledgment is required."
    if action == "restore":
        return None
    if not iface:
        return "Interface name is required."
    if action == "dhcp":
        return None
    ip = str(data.get("ip") or "").strip()
    if not ip:
        return "IP address is required for a static configuration."
    mask = str(data.get("netmask") or "").strip()
    try:
        ipaddress.IPv4Interface(ip)
        if mask:
            ipaddress.IPv4Network(f"0.0.0.0/{mask}")
    except ValueError:
        return "Invalid IP address or subnet mask."
    gateway = str(data.get("gateway") or "").strip()
    if gateway:
        try:
            ipaddress.IPv4Address(gateway)
        except ValueError:
            return "Invalid gateway address."
    return None


MAX_BODY = 10 * 1024 * 1024
MAX_UPLOAD = 512 * 1024 * 1024
MAX_EXTRACTED = 1024 * 1024 * 1024


def _run_reported(cmd, done):
    """Run a command and report success only if it exited cleanly."""
    result = core.run(cmd)
    if result.returncode == 0:
        core.ok(done)
        return True
    core.err((result.stderr or result.stdout or "Command failed.").strip())
    return False


class WebUIHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        # Serve static files from the web_config directory
        kwargs['directory'] = os.path.join(core.ROOT_DIR, 'web_config')
        super().__init__(*args, **kwargs)

    def parse_request(self):
        """Check the password before any method or static file is handled."""
        if not super().parse_request():
            return False
        status = webauth.check(self.headers.get("Authorization", ""), self.client_address[0])
        if status == 200:
            return True
        self.send_response(status)
        if status == 401:
            self.send_header("WWW-Authenticate", 'Basic realm="Zervermanager"')
        self.send_header("Content-Length", "0")
        self.end_headers()
        self.close_connection = True
        return False

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)

        if parsed.path.startswith("/api/"):
            # Open access: no login required
            self.zm_session = {"actor": "web", "role": "admin", "csrf": ""}

            if parsed.path == "/api/session":
                webapi._web_json(self, {"ok": True, "actor": "web", "role": "admin", "csrf": ""})
                return

            # New API endpoints
            if webapi.web_handle_new_api(self, parsed.path):
                return

            # Web terminal: stream + state (streaming, handled here)
            if parsed.path.startswith("/api/terminal/"):
                if terminal._handle_terminal_get(self, parsed):
                    return

            # Existing GET handler
            self.handle_api_get(parsed)
        else:
            super().do_GET()

    def log_request(self, code="-", size="-"):
        pass  # access logs go to the audit log, not stdout

    def log_error(self, fmt, *args):
        pass  # suppress error spam from broken pipe / client disconnect

    def handle_api_get(self, parsed):
        self.send_response(200)
        self.send_header("Content-type", "application/json")
        self.send_header("X-ZM-API-Version", safety.API_VERSION)
        self.end_headers()
        
        if parsed.path == "/api/status":
            uptime_info = metrics.get_system_uptime()
            ram_info = metrics.get_ram_usage()
            cpu_info = metrics.get_cpu_usage()

            open_inc = safety.incidents_list("open")
            data = {
                "os": menus.get_os_version(),
                **core.service_statuses(_STATUS_SERVICES),
                "docker_installed": docker.is_docker_installed(),
                "version": constants.SCRIPT_VERSION,
                "api_version": safety.API_VERSION,
                "safe_mode": safety.is_safe_mode(),
                "open_incidents": len(open_inc),
                "high_severity": sum(1 for i in open_inc if i["severity"] in ("high", "critical")),
                "uptime": uptime_info["formatted"],
                "uptime_seconds": uptime_info["seconds"],
                "boot_time": uptime_info.get("boot_time", ""),
                "cpu": cpu_info["percent"],
                "cpu_cores": cpu_info["cores"],
                "cpu_load": cpu_info["load_str"],
                "ram": ram_info["percent"],
                "ram_used_gb": ram_info["used_gb"],
                "ram_total_gb": ram_info["total_gb"],
                "ram_formatted": ram_info["formatted"]
            }
            self.wfile.write(json.dumps(data).encode("utf-8"))
        elif parsed.path == "/api/access":
            self.wfile.write(json.dumps(netaccess.enumerate_access_hosts(
                port=self.server.server_address[1])).encode("utf-8"))
        elif parsed.path == "/api/sites":
            sites = (_list_sites(core.APACHE_SITES_AVAILABLE, "/etc/apache2/sites-enabled", "apache")
                     + _list_sites(core.NGINX_SITES_AVAILABLE, "/etc/nginx/sites-enabled", "nginx"))
            self.wfile.write(json.dumps(sites).encode("utf-8"))
        elif parsed.path == "/api/interfaces":
            self.wfile.write(json.dumps(network.list_interfaces()).encode())
        elif parsed.path == "/api/features":
            self.wfile.write(json.dumps(webfeatures.state()).encode())
        elif parsed.path == "/api/docker_containers":
            containers = []
            if docker.is_docker_installed():
                res = core.run(["docker", "ps", "-a", "--format", "{{.Names}}|{{.Image}}|{{.Status}}"])
                if res.returncode == 0 and res.stdout.strip():
                    for line in res.stdout.strip().split("\n"):
                        parts = line.split("|")
                        if len(parts) >= 3:
                            containers.append({"name": parts[0], "image": parts[1], "status": parts[2]})
            self.wfile.write(json.dumps(containers).encode("utf-8"))
        elif parsed.path == "/api/manage/dns":
            query = urllib.parse.parse_qs(parsed.query)
            if query.get('action', [''])[0] == 'list':
                zones_list = []
                if os.path.isfile(core.NAMED_CONF_LOCAL):
                    with open(core.NAMED_CONF_LOCAL) as f:
                        content = f.read()
                    zones = re.findall(r'zone "([^"]+)"', content)
                    for z in zones:
                        z_type = "reverse" if z.endswith(".in-addr.arpa") else "forward"
                        zones_list.append({"domain": z, "type": z_type})
                self.wfile.write(json.dumps(zones_list).encode("utf-8"))
            else:
                self.wfile.write(b"[]")
        elif parsed.path == "/api/manage/mail":
            query = urllib.parse.parse_qs(parsed.query)
            action_q = query.get('action', [''])[0]
            if action_q == 'info':
                self.wfile.write(json.dumps({
                    "installed": mail.mail_server_installed(),
                    "domain": mail.get_mail_domain(),
                    "users": mail.get_mail_users(),
                }).encode("utf-8"))
            elif action_q == 'list':
                self.wfile.write(json.dumps(mail.get_mail_users()).encode("utf-8"))
            else:
                self.wfile.write(b"[]")
        else:
            self.wfile.write(b"{}")

    def send_response(self, code, message=None):
        super().send_response(code, message)
        # About 4 MB of fonts: let the browser keep them for a week.
        if code == 200 and getattr(self, "path", "").startswith("/fonts/"):
            self.send_header("Cache-Control", "private, max-age=604800")

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            length = -1
        limit = MAX_UPLOAD if self.path.startswith("/api/upload_site") else MAX_BODY
        if not 0 <= length <= limit:
            self.send_error(400 if length < 0 else 413)
            return
        try:
            self._route_post()
        except (json.JSONDecodeError, UnicodeDecodeError):
            self.send_error(400, "Invalid JSON")

    def _route_post(self):
        parsed = urllib.parse.urlparse(self.path)

        # Open access: no login or CSRF token required
        self.zm_session = {"actor": "web", "role": "admin", "csrf": ""}

        # Safe-mode guard
        SAFE_MODE_ALLOWED = {
            "/api/snapshots", "/api/changes", "/api/incidents",
            "/api/doctor", "/api/auth/reset", "/api/confirm",
            "/api/safe-mode", "/api/features",
        }
        if safety.is_safe_mode():
            allowed = any(
                parsed.path == p or parsed.path.startswith(p + "/")
                for p in SAFE_MODE_ALLOWED
            )
            if not allowed:
                self.send_response(503)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(
                    b'{"error":"safe mode active - only recovery routes are available"}'
                )
                return

        # Origin / Host check
        origin = self.headers.get("Origin", "")
        host   = self.headers.get("Host", "")
        if not _origin_allowed(origin, host):
            self.send_error(403, "Forbidden: cross-origin request")
            return

        # Audit context
        self._zm_actor = "web"
        self._zm_src   = self.client_address[0] if self.client_address else ""

        # New API endpoints
        if webapi.web_handle_new_api(self, parsed.path):
            return

        # Web terminal: input / size / start / stop
        if parsed.path.startswith("/api/terminal/"):
            terminal._handle_terminal_post(self, parsed)
            return

        # Existing POST routing
        if parsed.path.startswith("/api/makesite/"):
            self.handle_makesite_post(parsed.path)
        elif parsed.path == "/api/features":
            self.handle_features_post()
        elif parsed.path.startswith("/api/manage/docker"):
            self.handle_manage_docker_post(parsed.path)
        elif parsed.path == "/api/makesite_docker":
            self.handle_makesite_post("/api/makesite/docker")
        elif parsed.path.startswith("/api/manage/site_action"):
            self.handle_site_action_post()
        elif parsed.path.startswith("/api/manage/"):
            self.handle_manage_post(parsed.path)
        elif parsed.path.startswith("/api/install/") or parsed.path.startswith("/api/uninstall/"):
            self.handle_install_post(parsed.path)
        elif parsed.path.startswith("/api/upload_site"):
            self.handle_upload_site(parsed)
        else:
            self.send_error(404)

    def handle_upload_site(self, parsed):
        content_length = int(self.headers.get('Content-Length', 0))
        if content_length == 0:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b'{"success": false, "error": "No content"}')
            return

        import shutil, tempfile, zipfile
        upload_dir = tempfile.mkdtemp(prefix="zerver_upload_")
        temp_zip_path = os.path.join(upload_dir, "upload.zip")
        extract_path = os.path.join(upload_dir, "site")
        
        try:
            with open(temp_zip_path, "wb") as f:
                bytes_read = 0
                while bytes_read < content_length:
                    chunk = self.rfile.read(min(8192, content_length - bytes_read))
                    if not chunk:
                        break
                    f.write(chunk)
                    bytes_read += len(chunk)
                    
            os.mkdir(extract_path)
            with zipfile.ZipFile(temp_zip_path, 'r') as zip_ref:
                if sum(i.file_size for i in zip_ref.infolist()) > MAX_EXTRACTED:
                    raise ValueError("Archive is too large when extracted.")
                zip_ref.extractall(extract_path)
                
            if os.path.exists(temp_zip_path):
                os.remove(temp_zip_path)
            
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            response = {"success": True, "path": extract_path}
            self.wfile.write(json.dumps(response).encode("utf-8"))
        except Exception as e:
            shutil.rmtree(upload_dir, ignore_errors=True)
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            response = {"success": False, "error": str(e)}
            self.wfile.write(json.dumps(response).encode("utf-8"))

    def handle_site_action_post(self):
        content_length = int(self.headers.get('Content-Length', 0))
        post_data = self.rfile.read(content_length) if content_length > 0 else b'{}'
        data = json.loads(post_data.decode('utf-8'))
        
        action = data.get("action")
        domain = data.get("domain")
        server = data.get("server", "apache")
        
        success = False
        message = ""
        
        try:
            if not domain:
                raise Exception("Domain is required.")
            if not _SITE_NAME_RE.fullmatch(str(domain)):
                raise Exception("Invalid domain name.")
                
            conf_dir = core.APACHE_SITES_AVAILABLE if server == "apache" else core.NGINX_SITES_AVAILABLE
            enabled_dir = "/etc/apache2/sites-enabled" if server == "apache" else "/etc/nginx/sites-enabled"
            conf_path = f"{conf_dir}/{domain}.conf"
            link_path = f"{enabled_dir}/{domain}.conf"
            
            if action == "enable":
                if server == "apache":
                    apache.enable_site(domain)
                    apache.reload_apache()
                else:
                    if not os.path.exists(link_path) and os.path.exists(conf_path):
                        os.symlink(conf_path, link_path)
                    nginx.reload_nginx()
                success = True
                message = f"Enabled {domain}."
                
            elif action == "disable":
                if server == "apache":
                    apache.disable_site_cmd(domain)
                    apache.reload_apache()
                else:
                    if os.path.islink(link_path):
                        os.unlink(link_path)
                    nginx.reload_nginx()
                success = True
                message = f"Disabled {domain}."
                
            elif action == "delete":
                remove_docroot = data.get("remove_docroot", False)
                meta = sitemeta.get_site_meta(domain)
                docroot = meta.get("docroot", f"/var/www/{domain}") if meta else f"/var/www/{domain}"
                
                # Delete DB if lamp or lemp
                if meta and meta.get("type") in ["lamp", "lemp"]:
                    db_name = meta.get("db_name")
                    db_user = meta.get("db_user")
                    if db_name and db_user:
                        sql = f"DROP DATABASE IF EXISTS `{db_name}`; DROP USER IF EXISTS '{db_user}'@'localhost'; FLUSH PRIVILEGES;"
                        core.run(["mysql", "-e", sql])
                        
                # Disable site and remove configs
                if server == "apache":
                    apache.disable_site_cmd(domain)
                    if os.path.islink(link_path): os.unlink(link_path)
                    if os.path.isfile(conf_path): os.remove(conf_path)
                    apache.reload_apache()
                else:
                    if os.path.islink(link_path): os.unlink(link_path)
                    if os.path.isfile(conf_path): os.remove(conf_path)
                    nginx.reload_nginx()
                    
                if remove_docroot and os.path.exists(docroot):
                    shutil.rmtree(docroot)
                    
                sitemeta.delete_site_meta(domain)
                success = True
                message = f"Deleted {domain}."
                
            elif action == "get_vhost":
                if os.path.isfile(conf_path):
                    with open(conf_path) as f:
                        config_content = f.read()
                    success = True
                    message = config_content
                else:
                    raise Exception("Config file not found.")
                    
            elif action == "update_vhost":
                new_config = data.get("config", "")
                if os.path.isfile(conf_path):
                    with open(conf_path, "w") as f:
                        f.write(new_config)
                    if server == "apache":
                        apache.reload_apache()
                    else:
                        nginx.reload_nginx()
                    success = True
                    message = f"Updated vhost configuration for {domain}."
                else:
                    raise Exception("Config file not found.")
                    
            elif action == "update_docroot":
                new_docroot = data.get("docroot")
                if not new_docroot:
                    raise Exception("New document root cannot be empty.")
                meta = sitemeta.get_site_meta(domain) or {}
                meta["docroot"] = new_docroot
                
                with open(conf_path) as f:
                    content = f.read()
                if server == "apache":
                    content = re.sub(r'DocumentRoot\s+.*', f'DocumentRoot {new_docroot}', content)
                    content = re.sub(r'<Directory\s+[^>]+>', f'<Directory {new_docroot}>', content)
                else:
                    content = re.sub(r'root\s+[^;]+;', f'root {new_docroot};', content)
                with open(conf_path, "w") as f:
                    f.write(content)
                    
                Path(new_docroot).mkdir(parents=True, exist_ok=True)
                
                with open(f"{core.META_DIR}/{domain}.json", "w") as f:
                    json.dump(meta, f, indent=4)
                    
                if server == "apache":
                    apache.reload_apache()
                else:
                    nginx.reload_nginx()
                success = True
                message = f"Updated DocumentRoot to {new_docroot}."
                
            elif action == "update_db_pass":
                new_pass = data.get("db_pass")
                if not isinstance(new_pass, str) or not new_pass:
                    raise Exception("New password cannot be empty.")
                if _UNSAFE_DB_PASS_RE.search(new_pass):
                    raise Exception("Password cannot contain quotes, backslashes, $ or control characters.")
                meta = sitemeta.get_site_meta(domain)
                if not meta or meta.get("type") not in ["lamp", "lemp", "wordpress"]:
                    raise Exception("Site does not have an active database.")
                db_user = meta.get("db_user")
                if not db_user:
                    raise Exception("No DB user recorded for this site.")
                    
                # Update mariaDB
                sql = f"ALTER USER '{db_user}'@'localhost' IDENTIFIED BY '{new_pass}'; FLUSH PRIVILEGES;"
                res = core.run(["mysql", "-e", sql])
                if res.returncode != 0:
                    raise Exception(f"MariaDB error: {res.stderr}")
                    
                # Update wp-config.php or index.php
                docroot = meta.get("docroot", f"/var/www/{domain}")
                wp_cfg = f"{docroot}/wp-config.php"
                idx_php = f"{docroot}/index.php"
                
                if os.path.exists(wp_cfg):
                    with open(wp_cfg) as f: content = f.read()
                    content = re.sub(r"define\(\s*'DB_PASSWORD'\s*,\s*'.*?'\s*\);", f"define( 'DB_PASSWORD', '{new_pass}' );", content)
                    with open(wp_cfg, "w") as f: f.write(content)
                elif os.path.exists(idx_php):
                    with open(idx_php) as f: content = f.read()
                    content = re.sub(r'\$password\s*=\s*".*?";', f'$password = "{new_pass}";', content)
                    content = re.sub(r"\$password\s*=\s*'.*?';", f"$password = '{new_pass}';", content)
                    with open(idx_php, "w") as f: f.write(content)
                    
                success = True
                message = "Database password updated successfully."
                
            else:
                raise Exception("Unknown action.")
                
        except Exception as e:
            success = False
            message = str(e)
            import traceback
            traceback.print_exc()
            
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"success": success, "message": message}).encode("utf-8"))

    def _setup_stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        import sys, io
        
        class StreamingLogger:
            def __init__(self, wfile):
                self.wfile = wfile
            def write(self, text):
                if not text: return
                # text = re.sub(r'\x1b\[[0-9;]*m', '', text) # Preserved for frontend parsing
                try:
                    self.wfile.write(text.encode('utf-8'))
                    self.wfile.flush()
                except Exception:
                    pass
            def flush(self):
                with contextlib.suppress(Exception):
                    self.wfile.flush()
            def isatty(self): return False
            def fileno(self): raise io.UnsupportedOperation()
            
        _STREAM_LOCK.acquire()
        old_stdout = sys.stdout
        old_stdin = sys.stdin
        sys.stdout = StreamingLogger(self.wfile)
        return old_stdout, old_stdin

    def _teardown_stream(self, old_stdout, old_stdin, success, domain=None):
        import sys, json
        sys.stdout = old_stdout
        sys.stdin = old_stdin
        _STREAM_LOCK.release()
        result = {"success": success}
        if domain:
            result["domain"] = domain
        try:
            self.wfile.write(f"\n===RESULT===\n{json.dumps(result)}\n".encode())
            self.wfile.flush()
        except Exception:
            pass

    def handle_features_post(self):
        length = int(self.headers.get('Content-Length', 0))
        data = json.loads(self.rfile.read(length) or b'{}')
        old_stdout, old_stdin = self._setup_stream()
        success = False
        try:
            success = webfeatures.run_action(data)
        except Exception as e:
            print(f"Error: {e}")
        finally:
            self._teardown_stream(old_stdout, old_stdin, success)

    def handle_manage_docker_post(self, path):
        content_length = int(self.headers.get('Content-Length', 0))
        post_data = self.rfile.read(content_length) if content_length > 0 else b'{}'
        data = json.loads(post_data.decode('utf-8'))
        
        old_stdout, old_stdin = self._setup_stream()
        import sys
        
        success = False
        try:
            action = data.get("action")
            if action == "install":
                docker.install_docker()
            elif action == "prune":
                sys.stdin = terminal.MockStdin(["y"])
                docker.docker_system_cleanup()
            elif action == "list":
                res = core.run(["docker", "ps", "-a", "--format", "{{.Names}}|{{.Image}}|{{.Status}}"])
                if res.returncode == 0:
                    print(res.stdout)
            elif action in ["start", "stop", "restart", "rm"]:
                target = data.get("target")
                if target:
                    if action == "rm":
                        core.run(["docker", "rm", "-f", target])
                        core.ok(f"Removed {target}")
                    else:
                        core.run(["docker", action, target])
                        core.ok(f"Successfully executed {action} on {target}")
            elif action == "oneclick":
                service = data.get("service")
                if service == "1":
                    domain = data.get("domain", "")
                    dns_choice = "y" if domain else "n"
                    inputs = ["1", dns_choice]
                    if domain: inputs.append(domain)
                    inputs.append("0")
                    sys.stdin = terminal.MockStdin(inputs)
                    docker.docker_oneclick_menu()
                elif service == "2":
                    sys.stdin = terminal.MockStdin(["2", "0"])
                    docker.docker_oneclick_menu()
                elif service == "3":
                    pw = data.get("password", "")
                    sys.stdin = terminal.MockStdin(["3", pw, "0"])
                    docker.docker_oneclick_menu()
            success = True
        except Exception as e:
            import traceback
            print(f"Error: {e}")
            traceback.print_exc()
        finally:
            self._teardown_stream(old_stdout, old_stdin, success)

    def handle_manage_post(self, path):
        content_length = int(self.headers.get('Content-Length', 0))
        post_data = self.rfile.read(content_length) if content_length > 0 else b'{}'
        data = json.loads(post_data.decode('utf-8'))
        
        if path == "/api/manage/network":
            error = _network_validation_error(data)
            if error:
                body = json.dumps({"success": False, "error": error}).encode()
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

        old_stdout, old_stdin = self._setup_stream()
        import sys
        
        success = False
        try:
            if path == "/api/manage/reload":
                system.reload_all_services()
                success = True
            elif path == "/api/manage/mariadb":
                typ = data.get("type")
                action = data.get("action")
                if typ == "database":
                    dbname = data.get("db_name", "")
                    fpath = data.get("file_path", "")
                    confirm = "yes" if data.get("confirm") else "no"
                    if action == "list":
                        mariadb.mariadb_list_databases()
                    elif action == "create":
                        sys.stdin = terminal.MockStdin([dbname])
                        mariadb.mariadb_create_database()
                    elif action == "drop":
                        sys.stdin = terminal.MockStdin([dbname, confirm])
                        mariadb.mariadb_drop_database()
                    elif action == "inspect":
                        sys.stdin = terminal.MockStdin([dbname])
                        mariadb.mariadb_inspect_database()
                    elif action == "backup":
                        sys.stdin = terminal.MockStdin([dbname, fpath])
                        mariadb.mariadb_backup()
                    elif action == "restore":
                        sys.stdin = terminal.MockStdin([fpath, dbname, confirm])
                        mariadb.mariadb_restore()
                elif typ == "user":
                    uname = data.get("username", "")
                    upass = data.get("password", "")
                    dbname = data.get("db_name", "")
                    if action == "list":
                        mariadb.mariadb_list_users()
                    elif action == "create":
                        sys.stdin = terminal.MockStdin([uname, upass])
                        mariadb.mariadb_create_user()
                    elif action == "drop":
                        sys.stdin = terminal.MockStdin([uname, "yes"])
                        mariadb.mariadb_drop_user()
                    elif action == "password":
                        sys.stdin = terminal.MockStdin([uname, upass])
                        mariadb.mariadb_change_password()
                    elif action == "grant":
                        sys.stdin = terminal.MockStdin([uname, dbname, "1"])
                        mariadb.mariadb_grant_privileges()
                    elif action == "revoke":
                        sys.stdin = terminal.MockStdin([uname, dbname])
                        mariadb.mariadb_revoke_privileges()
                success = True
            elif path == "/api/manage/service":
                svc = data.get("service")
                action = data.get("action")
                if action in ["start", "stop", "restart", "enable", "disable"] and svc and not str(svc).startswith("-"):
                    success = _run_reported(["systemctl", action, svc],
                                            f"Successfully executed {action} on {svc}")
            elif path == "/api/manage/firewall":
                action = data.get("action")
                port = str(data.get("port", "")).strip()
                if port.startswith("-"):
                    raise ValueError("Invalid port.")
                if action == "enable":
                    success = _run_reported(["ufw", "--force", "enable"], "UFW Firewall Enabled")
                elif action == "disable":
                    success = _run_reported(["ufw", "disable"], "UFW Firewall Disabled")
                elif action == "allow" and port:
                    success = _run_reported(["ufw", "allow", port], f"Port {port} allowed")
                elif action == "deny" and port:
                    core.run(["ufw", "delete", "allow", port])
                    success = _run_reported(["ufw", "deny", port], f"Port {port} denied")
                elif action == "list":
                    core.show(["ufw", "status", "numbered"])
                    success = True
            elif path == "/api/manage/dns":
                action = data.get("action")
                domain = data.get("domain", "")
                if action == "create":
                    ztype = data.get("type", "forward")
                    ip = data.get("ip", "")
                    responses = [domain]
                    if ztype != "forward": responses.append(ip)
                    sys.stdin = terminal.MockStdin(responses)
                    if ztype == "forward": apache_sites.create_forward_zone()
                    elif ztype == "reverse": apache_sites.create_reverse_zone()
                    elif ztype == "both": apache_sites.create_both_zones()
                elif action == "delete":
                    # Directly delete the zone by name, bypassing the interactive
                    # pick_zones() selector which expects a numeric index, not a domain name.
                    if "/" in domain or domain.startswith("."):
                        raise ValueError("Invalid domain name.")
                    if domain:
                        dns_mod.remove_zone_from_conf(domain)
                        zonefile = f"{core.BIND_DIR}/db.{domain}"
                        if os.path.isfile(zonefile):
                            os.remove(zonefile)
                        core.ok(f"{domain} removed.")
                        ok_b, msg_b = dns_mod.validate_bind9()
                        if not ok_b:
                            core.err(msg_b)
                            raise RuntimeError(msg_b)
                        dns_mod.reload_bind9()
                        core.apply_reloads()
                elif action == "test":
                    if not domain:
                        ok_b, msg_b = dns_mod.validate_bind9()
                        if ok_b: core.ok("BIND9 Configuration is valid.")
                        else: core.err(msg_b)
                    else:
                        sys.stdin = terminal.MockStdin([domain, "127.0.0.1", ""])
                        apache_sites.test_dns()
                elif action == "mx_list":
                    sys.stdin = terminal.MockStdin([domain])
                    apache_sites.list_mx_records()
                elif action == "mx_add":
                    mail_host = data.get("mail_host", "")
                    priority = data.get("priority", "10")
                    sys.stdin = terminal.MockStdin([domain, priority, mail_host])
                    apache_sites.add_mx_record()
                elif action == "mx_remove":
                    sys.stdin = terminal.MockStdin([domain, "yes"])
                    apache_sites.remove_mx_record()
                success = True
            elif path == "/api/manage/network":
                success = network.web_action(data)
            elif path == "/api/manage/os":
                if data.get("action") == "fix_dpkg":
                    system.fix_dpkg()
                success = True
            elif path == "/api/manage/mail":
                action = data.get("action")
                if action == "add_user":
                    success = mail.create_mail_user(data.get("mail_user", ""), data.get("mail_pass", ""))
                elif action == "delete_user":
                    success = mail.delete_mail_user_account(data.get("mail_user", ""))
        except Exception as e:
            print(f"\n[!] Server Error: {e}")
            import traceback
            traceback.print_exc(file=sys.stdout)
            success = False
        finally:
            self._teardown_stream(old_stdout, old_stdin, success)

    def handle_install_post(self, path):
        content_length = int(self.headers.get('Content-Length', 0))
        post_data = self.rfile.read(content_length) if content_length > 0 else b'{}'
        data = json.loads(post_data.decode('utf-8'))
        
        old_stdout, old_stdin = self._setup_stream()
        import sys
        
        success = False
        try:
            if path == "/api/install/mail":
                domain = data.get("domain", "")
                ip = data.get("ip") or core.detect_server_ip() or "127.0.0.1"
                sys.stdin = terminal.MockStdin([domain, ip])
                mail.setup_mail_server()
                success = True
            elif path == "/api/install/mail-check":
                mail.diagnose_mail()
                success = True
            elif path == "/api/install/mail-repair":
                success = mail.repair_mail()
            elif path == "/api/install/ftp":
                services.setup_ftp_server()
                success = True
            elif path == "/api/install/ftp_user":
                uname = data.get("username", "")
                upass = data.get("password", "")
                if uname and upass:
                    core.run_live(["useradd", "-m", "-s", "/bin/bash", uname])
                    proc = subprocess.Popen(["chpasswd"], stdin=subprocess.PIPE, stdout=sys.stdout, stderr=sys.stdout, text=True)
                    proc.communicate(input=f"{uname}:{upass}\n")
                    core.ok(f"FTP user '{uname}' created.")
                    success = True
            elif path == "/api/install/pma":
                services.setup_phpmyadmin()
                success = True
            elif path == "/api/install/samba":
                share = data.get("share_name", "shared")
                spath = data.get("path", f"/srv/samba/{share}")
                sys.stdin = terminal.MockStdin([share, spath, "yes"])
                services.setup_samba()
                success = True
            elif path == "/api/install/samba_share":
                share = data.get("share_name", "shared")
                spath = data.get("path", f"/srv/samba/{share}")
                user = data.get("user", "")
                sys.stdin = terminal.MockStdin([share, spath, "no" if user else "yes"])
                services.setup_samba()
                if user:
                    core.ok(f"Samba share '{share}' created. Make sure to run 'smbpasswd -a {user}' via SSH.")
                success = True
            elif path == "/api/uninstall/mail":
                sys.stdin = terminal.MockStdin(["yes"])
                mail.delete_mail_services()
                success = True
            elif path == "/api/uninstall/ftp":
                sys.stdin = terminal.MockStdin(["yes"])
                services.delete_ftp_server()
                success = True
            elif path == "/api/uninstall/pma":
                sys.stdin = terminal.MockStdin(["yes"])
                services.delete_phpmyadmin()
                success = True
            elif path == "/api/uninstall/samba":
                sys.stdin = terminal.MockStdin(["yes"])
                services.delete_samba()
                success = True
        except Exception as e:
            print(f"\n[!] Server Error: {e}")
            import traceback
            traceback.print_exc(file=sys.stdout)
            success = False
        finally:
            self._teardown_stream(old_stdout, old_stdin, success)

    def handle_makesite_post(self, path):
        content_length = int(self.headers.get('Content-Length', 0))
        post_data = self.rfile.read(content_length) if content_length > 0 else b'{}'
        data = json.loads(post_data.decode('utf-8'))
        
        old_stdout, old_stdin = self._setup_stream()
        import sys
        
        # MockStdin is defined at module level (shared by every handler)
        
        site_type = path.split("/")[-1]
        success = False
        
        try:
            domain = data.get("domain", "")
            if "create_dns" in data:
                dns_enabled = bool(data.get("create_dns"))
            else:
                import re
                is_ip = bool(re.match(r"^\d{1,3}(\.\d{1,3}){3}$", domain))
                dns_enabled = bool(domain and not is_ip)
            ip = data.get("ip", "")
            db_pass = data.get("db_pass", "")
            
            if site_type == "lamp":
                # create_lamp_site() input sequence:
                #  1. ask_domain()           -> domain
                #  2. "Create DNS zones?"     -> "y"/"n"
                #  3. prompt_for_ip()         -> ip  (ONLY if dns="y")
                #  4. ask_db_name()           -> db_name or "" (accept default)
                #  5. ask_db_user()           -> db_user or "" (accept default)
                #  6. "Database password:"    -> db_pass
                #  7. "SSL Choice [1]:"       -> ssl ("1" or "2")
                #  8. ask_docroot()           -> docroot or "" (accept default)
                #  9. prompt_confirm (custom files) -> "y"/"n"
                # 10. path to site files       -> site_files_path (ONLY if use_site_files="y")
                # 11. prompt_confirm (db import)    -> "y"/"n"
                # 12. sql file path            -> sql_path (ONLY if import_sql="y")
                db_name = data.get("db_name", "")
                db_user = data.get("db_user", "")
                ssl_choice = data.get("ssl", "1")
                le_email = data.get("le_email", "")
                actual_ssl = "1" if ssl_choice == "4" else ssl_choice
                docroot = data.get("docroot", "")
                use_site_files = bool(data.get("use_site_files"))
                site_files_path = data.get("site_files_path", "")
                import_sql = bool(data.get("import_sql"))
                sql_path = data.get("sql_path", "")
                responses = [domain]
                if dns_enabled:
                    responses += ["y", ip]
                else:
                    responses += ["n"]
                responses += [db_name, db_user, db_pass, actual_ssl, docroot]
                # custom site files
                if use_site_files and site_files_path:
                    responses += ["y", site_files_path]
                else:
                    responses += ["n"]
                # db import
                if import_sql and sql_path:
                    responses += ["y", sql_path]
                else:
                    responses += ["n"]
                sys.stdin = terminal.MockStdin(responses)
                apache_sites.create_lamp_site()
                if ssl_choice == "4":
                    certs.issue_certificate(domain, le_email, "apache")
                success = True
                
            elif site_type == "lemp":
                # create_lemp_site() — same pattern as LAMP but with Nginx/PHP-FPM
                #  1-12 same sequence as LAMP
                db_name = data.get("db_name", "")
                db_user = data.get("db_user", "")
                ssl_choice = data.get("ssl", "1")
                le_email = data.get("le_email", "")
                actual_ssl = "1" if ssl_choice == "4" else ssl_choice
                docroot = data.get("docroot", "")
                use_site_files = bool(data.get("use_site_files"))
                site_files_path = data.get("site_files_path", "")
                import_sql = bool(data.get("import_sql"))
                sql_path = data.get("sql_path", "")
                responses = [domain]
                if dns_enabled:
                    responses += ["y", ip]
                else:
                    responses += ["n"]
                responses += [db_name, db_user, db_pass, actual_ssl, docroot]
                # custom site files
                if use_site_files and site_files_path:
                    responses += ["y", site_files_path]
                else:
                    responses += ["n"]
                # db import
                if import_sql and sql_path:
                    responses += ["y", sql_path]
                else:
                    responses += ["n"]
                sys.stdin = terminal.MockStdin(responses)
                nginx_sites.create_lemp_site()
                if ssl_choice == "4":
                    certs.issue_certificate(domain, le_email, "nginx")
                success = True
                
            elif site_type == "wordpress":
                # create_apache/nginx_wordpress_site() input sequence:
                #  1. ask_domain()           -> domain
                #  2. "Create DNS zones?"     -> "y"/"n"
                #  3. prompt_for_ip()         -> ip  (ONLY if dns="y")
                #  4. ask_db_name()           -> "" (accept default)
                #  5. ask_db_user()           -> "" (accept default)
                #  6. "Database password:"    -> db_pass
                server = data.get("server", "apache")
                responses = [domain]
                if dns_enabled:
                    responses += ["y", ip]
                else:
                    responses += ["n"]
                responses += ["", "", db_pass]  # db_name, db_user, pass
                responses += [""]  # press enter at end
                sys.stdin = terminal.MockStdin(responses)
                if server == "apache":
                    wordpress.create_apache_wordpress_site()
                else:
                    wordpress.create_nginx_wordpress_site()
                success = True
                
            elif site_type == "static":
                # create_full_site() / create_nginx_full_site() input sequence:
                #  1. ask_domain()           -> domain
                #  2. "Create DNS zones?"     -> "y"/"n"
                #  3. prompt_for_ip()         -> ip  (ONLY if dns="y")
                #  4. SSL Choice             -> ssl
                #  5. cert path (if ssl=3)   -> cert_path
                #  6. key path (if ssl=3)    -> key_path
                #  7. ask_docroot()          -> docroot (or "")
                #  8. custom site files?     -> "n"
                #  9. input("Press Enter")   -> "" (at end)
                server = data.get("server", "apache")
                ssl_choice = data.get("ssl", "1")
                le_email = data.get("le_email", "")
                actual_ssl = "1" if ssl_choice == "4" else ssl_choice
                docroot = data.get("docroot", "")
                use_site_files = bool(data.get("use_site_files"))
                site_files_path = data.get("site_files_path", "")
                
                responses = [domain]
                if dns_enabled:
                    responses += ["y", ip]
                else:
                    responses += ["n"]
                
                responses.append(actual_ssl)
                responses.append(docroot)
                
                if actual_ssl == "3":
                    responses += [data.get("cert_path", ""), data.get("key_path", "")]
                
                if use_site_files and site_files_path:
                    responses += ["y", site_files_path]
                else:
                    responses.append("n")
                responses.append("")
                
                sys.stdin = terminal.MockStdin(responses)
                if server == "apache":
                    apache_sites.create_full_site()
                else:
                    nginx_sites.create_nginx_full_site()

                if ssl_choice == "4":
                    certs.issue_certificate(domain, le_email, server)
                    
                success = True
                
            elif site_type == "proxy":
                # create_apache/nginx_reverse_proxy() input sequence:
                #  1. ask_domain()           -> domain
                #  2. "Create DNS zones?"     -> "y"/"n"
                #  3. prompt_for_ip()         -> ip  (ONLY if dns="y")
                #  4. "Proxy target:"         -> backend
                #  5. input("Press Enter")    -> ""
                server = data.get("server", "apache")
                backend = data.get("backend", "")
                responses = [domain]
                if dns_enabled:
                    responses += ["y", ip]
                else:
                    responses += ["n"]
                responses += [backend, ""]  # target, press enter
                sys.stdin = terminal.MockStdin(responses)
                if server == "apache":
                    proxy_sites.create_apache_reverse_proxy()
                else:
                    proxy_sites.create_nginx_reverse_proxy()
                success = True

            elif site_type == "docker":
                # create_container_site() input sequence:
                #  1. ask_domain()           -> domain
                #  2. image                  -> image
                #  3. internal port          -> port
                #  4. "Create DNS zones?"    -> "y"/"n"
                #  5. prompt_for_ip()        -> ip  (ONLY if dns="y")
                image = data.get("image", "")
                port = data.get("port", "80")
                dns = "y" if data.get("dns") else "n"
                ip = data.get("ip", "")
                responses = [domain, image, str(port), dns]
                if dns == "y":
                    responses.append(ip)
                responses.append("")  # press enter
                sys.stdin = terminal.MockStdin(responses)
                docker.create_container_site()
                success = True

        except Exception as e:
            print(f"\n[!] Server Error: {e}")
            import traceback
            traceback.print_exc(file=sys.stdout)
            success = False
        finally:
            self._teardown_stream(old_stdout, old_stdin, success, data.get("domain", ""))
