from __future__ import annotations

import os
import shutil
import socket
import subprocess

from . import apps
from . import core
from . import dns
from . import nginx
from . import sitemeta
from .constants import C


#  Docker Sites & Services

def is_docker_installed():
    return shutil.which("docker") is not None

def _os_release(path: str = "/etc/os-release") -> dict:
    try:
        with open(path) as f:
            return dict(line.strip().replace('"', "").split("=", 1) for line in f if "=" in line)
    except OSError:
        return {}


def install_docker():
    core.menu_header("Install Docker")
    if is_docker_installed():
        core.ok("Docker is already installed.")
        input("\n  Press Enter to continue...")
        return True

    core.step("Checking dependencies...")
    r, err_msg = core.run_live(["apt-get", "install", "-y", "ca-certificates", "curl", "gnupg"])
    if r != 0:
        core.err(f"Dependency install failed:\n{err_msg}")
        return False

    release = _os_release()
    distro = "ubuntu" if release.get("ID") == "ubuntu" else "debian"
    arch = core.run(["dpkg", "--print-architecture"]).stdout.strip() or "amd64"

    core.step("Adding Docker's official GPG key...")
    core.run(["install", "-m", "0755", "-d", "/etc/apt/keyrings"])
    
    dl = core.run(["curl", "-fsSL", f"https://download.docker.com/linux/{distro}/gpg"])
    if dl.returncode != 0:
        core.err(f"Failed to download Docker GPG key:\n{dl.stderr}")
        return False
        
    core.run(["rm", "-f", "/etc/apt/keyrings/docker.gpg"])
    if not core.DRY_RUN:
        subprocess.run(["gpg", "--dearmor", "-o", "/etc/apt/keyrings/docker.gpg"], input=dl.stdout, text=True, capture_output=True)
    core.run(["chmod", "a+r", "/etc/apt/keyrings/docker.gpg"])

    core.step("Setting up Docker apt repository...")
    codename = release.get("VERSION_CODENAME", "bookworm")
    repo_line = (f"deb [arch={arch} signed-by=/etc/apt/keyrings/docker.gpg] "
                 f"https://download.docker.com/linux/{distro} {codename} stable")
    core.safe_write("/etc/apt/sources.list.d/docker.list", repo_line + "\n")

    core.step("Updating apt package index...")
    core.run_live(["apt-get", "update"])

    core.step("Installing Docker CE...")
    r, err_msg = core.run_live(["apt-get", "install", "-y", "docker-ce", "docker-ce-cli", "containerd.io", "docker-compose-plugin"])
    if r != 0:
        core.err(f"Docker installation failed:\n{err_msg}")
        return False
        
    core.step("Enabling Docker service...")
    core.run(["systemctl", "enable", "--now", "docker"])
    
    sudo_user = os.environ.get("SUDO_USER")
    if sudo_user:
        core.run(["usermod", "-aG", "docker", sudo_user])
        core.info(f"Added user {sudo_user} to docker group. Please log out and log back in for this to take effect.")
        
    core.ok("Docker installed successfully.")
    input("\n  Press Enter to continue...")
    return True

def _find_free_docker_port(start=8080, max_tries=200):
    for port in range(start, start + max_tries):
        if port in core.APACHE_BACKEND_PORTS:
            continue          # Apache lives here; a container on 8080 would stop it from ever starting
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", port))
                return port
        except OSError:
            continue
    return None

def create_container_site():
    core.menu_header("Create Container Site (Nginx Proxy)")
    
    if not is_docker_installed():
        core.err("Docker is not installed. Please install it first.")
        input("\n  Press Enter to continue...")
        return
        
    if not nginx.ensure_nginx():
        return
        
    domain = core.ask_domain()
    if not domain: return
    
    image = input("  Container image [e.g. nginx:alpine]: ").strip()
    if not image: return
    
    int_port_str = input("  Internal port [80]: ").strip() or "80"
    if not int_port_str.isdigit():
        core.err("Port must be a number.")
        return
    internal_port = int(int_port_str)
    
    host_port = _find_free_docker_port()
    if not host_port:
        core.err("Could not find a free host port.")
        return
        
    net_chk = core.run(["docker", "network", "inspect", "zervermanager_net"])
    if net_chk.returncode != 0:
        core.step("Creating Docker network 'zervermanager_net'...")
        core.run(["docker", "network", "create", "zervermanager_net"])
        
    container_name = "site-" + domain.replace(".", "-")
    
    core.step(f"Starting container {container_name} on port {host_port}...")
    cmd = [
        "docker", "run", "-d", "--name", container_name,
        "--network", "zervermanager_net",
        "-p", f"127.0.0.1:{host_port}:{internal_port}",
        "--restart", "unless-stopped",
        image
    ]
    r, e = core.run_live(cmd)
    if r != 0:
        core.err(f"Container failed to start:\n{e}")
        return
        
    target = f"http://127.0.0.1:{host_port}"
    
    dns_choice = input("  Create DNS zones for this site? (y/N): ").strip().lower()
    create_dns = (dns_choice == "y")
    ip = None
    if create_dns:
        ip = core.prompt_for_ip("Server IP")
        if not ip:
            create_dns = False

    vhost = f"""server {{
    listen 80;
    server_name {domain} www.{domain};

    location / {{
        proxy_pass {target};
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }}

    access_log /var/log/nginx/{domain}-access.log;
    error_log  /var/log/nginx/{domain}-error.log;
}}
"""
    core.step("Writing Nginx vhost config...")
    nginx.write_nginx_vhost(domain, vhost)
    nginx.nginx_enable_site(domain)
    
    ok_n, msg_n = nginx.validate_nginx()
    if not ok_n:
        core.err(f"Nginx config error: {msg_n}")
        nginx.nginx_disable_site(domain)
        core.run(["docker", "stop", container_name])
        core.run(["docker", "rm", container_name])
        return
        
    nginx.reload_nginx()
    sitemeta.save_site_meta(domain, "docker", f"container:{image}", web_server="nginx", dns=create_dns, container_name=container_name, host_port=host_port)
    
    if create_dns:
        rev_zone = dns.reverse_zone_name(ip)
        fwd_file = f"{core.BIND_DIR}/db.{domain}"
        rev_file = dns.reverse_zone_file(ip)

        if not dns.zone_exists(domain):
            core.step("Writing forward zone...")
            dns.write_forward_zone(domain, ip, fwd_file)
            ok_z, msg_z = dns.validate_zone(domain, fwd_file)
            if ok_z:
                dns.add_zone_to_conf(domain, fwd_file)
                core.ok("Forward zone created.")
            else:
                os.remove(fwd_file)
                core.err(msg_z)

        if not dns.zone_exists(rev_zone):
            core.step("Writing reverse zone...")
            dns.write_reverse_zone(domain, ip, rev_file)
            ok_r, msg_r = dns.validate_zone(rev_zone, rev_file)
            if ok_r:
                dns.add_zone_to_conf(rev_zone, rev_file)
                core.ok("Reverse zone created.")
            else:
                os.remove(rev_file)
                dns.remove_zone_from_conf(domain)
                core.err(msg_r)
        
        ok_b, msg_b = dns.validate_bind9()
        if not ok_b:
            core.err(msg_b)
        else:
            dns.reload_bind9()
            
    core.apply_reloads()
    core.ok(f"Container site created: http://{domain} -> {image}")
    input("\n  Press Enter to continue...")

def parse_multi_select(raw, count):
    if not raw: return []
    if raw == "all": return list(range(count))
    selected = []
    for part in raw.split(","):
        try:
            if "-" in part:
                s, e = part.split("-")
                for idx in range(int(s.strip()) - 1, int(e.strip())):
                    if 0 <= idx < count: selected.append(idx)
            else:
                idx = int(part.strip()) - 1
                if 0 <= idx < count: selected.append(idx)
        except ValueError:
            pass
    return list(set(selected))

def manage_containers_menu():
    while True:
        core.menu_header("Manage Containers")
        print("1. List all containers")
        print("2. Start container(s)")
        print("3. Stop container(s)")
        print("4. Restart container(s)")
        print("5. Remove container(s)")
        print("6. View container logs")
        print("0. Back")
        choice = input("  \nChoice: ").strip()
        
        if choice == "0": break
        if choice not in ("1", "2", "3", "4", "5", "6"):
            core.warn("Invalid choice.")
            continue
            
        res = core.run(["docker", "ps", "-a", "--format", "{{.Names}}|{{.Image}}|{{.Status}}"])
        if res.returncode != 0:
            core.err("Failed to list containers.")
            continue
            
        containers = [line.split("|") for line in res.stdout.strip().split("\n") if line]
        if not containers:
            core.warn("No containers found.")
            continue
            
        if choice == "1":
            print()
            for c in containers:
                print(f"  {C.BOLD}{c[0]}{C.RESET} | {c[1]} | {c[2]}")
            input("\n  Press Enter to continue...")
            continue
            
        print()
        for i, c in enumerate(containers, 1):
            print(f"  {C.BOLD}{i}.{C.RESET} {c[0]} ({c[2]})")
            
        raw = input("  \nSelect (e.g. 1, 1-3, 1,2,3 or all): ").strip().lower()
        indices = parse_multi_select(raw, len(containers))
        if not indices: continue
        
        selected_names = [containers[idx][0] for idx in indices]
        
        if choice == "2":
            for name in selected_names:
                core.run(["docker", "start", name])
                core.ok(f"Started {name}")
        elif choice == "3":
            for name in selected_names:
                core.run(["docker", "stop", name])
                core.ok(f"Stopped {name}")
        elif choice == "4":
            for name in selected_names:
                core.run(["docker", "restart", name])
                core.ok(f"Restarted {name}")
        elif choice == "5":
            if core.prompt_confirm(f"{C.YELLOW}Remove selected containers?{C.RESET}"):
                for name in selected_names:
                    core.run(["docker", "rm", "-f", name])
                    core.ok(f"Removed {name}")
        elif choice == "6":
            for name in selected_names:
                follow = core.prompt_confirm(f"Follow logs for {name}?", default="no")
                cmd = ["docker", "logs", "--tail", "100"]
                if follow: cmd.append("-f")
                cmd.append(name)
                print(f"\n{C.CYAN}--- Logs for {name} ---{C.RESET}")
                if follow:          # stream straight to the terminal until Ctrl+C
                    try:
                        subprocess.run(cmd)
                    except KeyboardInterrupt:
                        print()
                else:
                    result = core.run(cmd)
                    print(result.stdout + result.stderr)
                print(f"{C.CYAN}-----------------------{C.RESET}\n")

def docker_oneclick_menu():
    while True:
        core.menu_header("Docker One-Click Services")
        print("1. Portainer (Docker Web UI)")
        print("2. Redis")
        print("3. PostgreSQL")
        print("0. Back")
        choice = input("  \nChoice: ").strip()
        
        if choice == "0": break
        
        if choice == "1":
            core.step("Starting Portainer...")
            r = core.run(["docker", "run", "-d", "-p", "127.0.0.1:9443:9443", "--name", "portainer", "--restart", "always", "-v", "/var/run/docker.sock:/var/run/docker.sock", "-v", "portainer_data:/data", "portainer/portainer-ce:latest"])
            if r.returncode == 0:
                core.ok("Portainer started. Available locally on port 9443 (https://127.0.0.1:9443)")
                if core.prompt_confirm("Create Nginx reverse proxy for Portainer?"):
                    if not nginx.ensure_nginx():
                        return
                    domain = core.ask_domain()
                    if domain:
                        vhost = f"""server {{
    listen 80;
    server_name {domain} www.{domain};
    location / {{
        proxy_pass https://127.0.0.1:9443;
        proxy_set_header Host $host;
    }}
}}"""
                        nginx.write_nginx_vhost(domain, vhost)
                        nginx.nginx_enable_site(domain)
                        nginx.reload_nginx()
                        core.apply_reloads()
                        sitemeta.save_site_meta(domain, "docker", "container:portainer", web_server="nginx", container_name="portainer", host_port=9443)
                        core.ok(f"Portainer accessible at http://{domain}")
            else:
                core.err(f"Failed to start Portainer: {r.stderr}")
                
        elif choice == "2":
            core.step("Starting Redis...")
            core.run(["docker", "network", "create", "zervermanager_net"])
            r = core.run(["docker", "run", "-d", "--name", "redis", "--network", "zervermanager_net", "-v", "redis_data:/data", "--restart", "unless-stopped", "redis:alpine"])
            if r.returncode == 0:
                core.ok("Redis started. Reachable by other containers at 'redis:6379'.")
            else:
                core.err(f"Failed to start Redis: {r.stderr}")
                
        elif choice == "3":
            pw = input("  Set PostgreSQL POSTGRES_PASSWORD: ").strip()
            if not pw:
                core.warn("Password required.")
                continue
            core.step("Starting PostgreSQL...")
            core.run(["docker", "network", "create", "zervermanager_net"])
            r = core.run(["docker", "run", "-d", "--name", "postgres", "--network", "zervermanager_net", "-e", f"POSTGRES_PASSWORD={pw}", "-v", "postgres_data:/var/lib/postgresql/data", "--restart", "unless-stopped", "postgres:17-alpine"])
            if r.returncode == 0:
                core.ok("PostgreSQL started. Reachable by other containers at 'postgres:5432'.")
            else:
                core.err(f"Failed to start PostgreSQL: {r.stderr}")
                
        input("\n  Press Enter to continue...")

def docker_system_cleanup():
    core.menu_header("Docker System Cleanup")
    res = core.run(["docker", "system", "df"])
    if res.returncode == 0:
        print(res.stdout)
        
    if core.prompt_confirm(f"{C.YELLOW}Run docker system prune (removes unused images, build cache, stopped containers)?{C.RESET}"):
        core.run_live(["docker", "system", "prune", "-f"])
        core.ok("Cleanup complete.")
    input("\n  Press Enter to continue...")

def docker_images_menu():
    while True:
        core.menu_header("Docker Images")
        print(core.run(["docker", "image", "ls"]).stdout)
        print("1. Pull an image\n2. Remove an image\n3. Remove unused images\n0. Back")
        choice = input("  \nChoice: ").strip()
        if choice == "0":
            return
        if choice in ("1", "2"):
            image = input("  Image name: ").strip()
            if not image or image.startswith("-"):
                core.warn("Enter an image name.")
                continue
            code, error = core.run_live(["docker", "pull" if choice == "1" else "rmi", image])
            if code != 0:
                core.err(error)
        elif choice == "3" and core.prompt_confirm("Remove all unused images?", default="no"):
            core.run_live(["docker", "image", "prune", "-a", "-f"])


def docker_menu():
    while True:
        installed = f"{C.GREEN}Installed{C.RESET}" if is_docker_installed() else f"{C.RED}Not Installed{C.RESET}"
        containers_count = "0"
        if is_docker_installed():
            res = core.run(["docker", "ps", "-q"])
            if res.returncode == 0:
                containers_count = str(len([l for l in res.stdout.strip().split("\n") if l]))
        
        core.menu_header(f"Docker [{installed}] (Running: {containers_count})")
        print("1. Install/Update Docker")
        print("2. Manage Containers")
        print("3. Create Container Site (proxied through Nginx)")
        print("4. One-Click Services (Portainer, Redis, PostgreSQL)")
        print("5. Docker System Cleanup (prune)")
        print("6. App Store (Nextcloud, Gitea, Jellyfin and more)")
        print("7. Images")
        print("8. Live resource usage")
        print("0. Back")
        
        choice = input("  \nChoice: ").strip()
        if choice == "0": break
        
        if choice == "1": install_docker()
        elif choice == "2": 
            if is_docker_installed(): manage_containers_menu()
            else: core.err("Docker not installed.")
        elif choice == "3": create_container_site()
        elif choice == "4": 
            if is_docker_installed(): docker_oneclick_menu()
            else: core.err("Docker not installed.")
        elif choice == "5":
            if is_docker_installed(): docker_system_cleanup()
            else: core.err("Docker not installed.")
        elif choice == "6": apps.apps_menu()
        elif choice == "7": docker_images_menu()
        elif choice == "8":
            print(core.run(["docker", "stats", "--no-stream"]).stdout)
            input("\n  Press Enter to continue...")
        else: core.warn("Invalid choice.")
