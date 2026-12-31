<div align="center">

# Zervermanager

**A Debian and Ubuntu Server manager with a browser UI and a terminal menu: sites, DNS, mail, databases, Docker and a live shell.**

[![Version](https://img.shields.io/badge/Version-2.5.0-informational.svg)](#)
[![License: AGPL v3 + Additional Terms](https://img.shields.io/badge/License-AGPLv3%20%2B%20Additional%20Terms-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue?logo=python&logoColor=white)](https://www.python.org/)
[![Platform: Debian and Ubuntu Server](https://img.shields.io/badge/Platform-Debian%20%7C%20Ubuntu%20Server-A81D33?logo=linux&logoColor=white)](https://www.debian.org/)

No `pip` installs.

</div>

> **Security:** the web UI includes a shell, usually as root, and has **no password until you set one** with `sudo python3 zervermanager.py passwd`. It uses plain HTTP, so use it only on a trusted network or over Tailscale.

## Install

```bash
git clone https://github.com/ZFRFRK/Zervermanager.git
cd Zervermanager
sudo bash install.sh
sudo zervermanager
```

`install.sh` copies the program to `/opt/zervermanager/app`, adds the `zervermanager` command and tab completion. Run it again to update. `sudo bash install.sh --uninstall` removes the program and keeps your data.

## Quick start

To run without installing:

```bash
git clone https://github.com/ZFRFRK/Zervermanager.git
cd Zervermanager
sudo python3 zervermanager.py
```

Keep `zm/` and `web_config/` next to `zervermanager.py`.

1. On first run, read the terms and type `I AGREE`. Anything else exits.
2. Wait for the system check, then press Enter.
3. Choose `1` for the web UI (default) or `2` for the terminal menu.
4. For the web UI, open the address shown, normally `http://<server-ip>:8090`. Press `Ctrl+C` to stop it.

## Options

Every command needs `sudo`.

| Option | Effect | Example |
|---|---|---|
| `--no-color` | Plain output (`NO_COLOR` also works) | `sudo zervermanager status --no-color` |
| `--dry-run` | Preview: no commands run and no files change | `sudo python3 zervermanager.py --dry-run` |
| `--listen ADDRESS` | Web UI listen address (default `0.0.0.0`) | `sudo python3 zervermanager.py --listen 127.0.0.1` |
| `ZM_PORT=PORT` | Preferred web UI port (default `8090`) | `sudo ZM_PORT=9000 python3 zervermanager.py` |

If the port is busy, you can free it or use the next available one.

## Commands

Run as `sudo python3 zervermanager.py <command>`. Options can go before or after the command.

| Command | Effect |
|---|---|
| `snapshot list` | List configuration snapshots |
| `snapshot create [description]` | Create a snapshot |
| `snapshot diff ID` | Compare a snapshot with the current configuration |
| `snapshot restore ID` | Restore a snapshot |
| `snapshot restore ID --dry-run` | Preview a restore |
| `audit` | Show the last 50 audit log entries |
| `audit tail N` | Show the last `N` entries |
| `doctor` | Check nginx, apache2, named, postfix and dovecot |
| `doctor NAME...` | Check only the services you name |
| `doctor --fix` | Also restart stopped services whose config is valid |
| `passwd` / `passwd --remove` | Set or remove the web UI password (user `admin`) |
| `cert DOMAIN EMAIL` | Get a Let's Encrypt certificate for an nginx site |
| `cert DOMAIN EMAIL --apache` | The same for an Apache site |
| `cert renew` | Renew all certificates |
| `backup` / `backup list` | Back up now, or list backups |
| `backup restore NAME` | Extract a backup to `/root/zervermanager-restore/` for review |
| `version` or `--version` | Show the version |
| `status` | Show usage and service states, then exit |
| `dkim DOMAIN` | Sign a domain's outgoing mail |
| `minecraft create NAME --accept-eula` | Create a server (`--port=`, `--memory=`, `--type=`, `--version=`) |
| `minecraft start`, `stop`, `restart NAME` | Control a server |
| `minecraft command NAME TEXT` | Run a console command |
| `storage` | Show disk usage and drives |
| `share add NAME USER [--timemachine]` | Create a file share |
| `share list`, `share remove NAME` | List or remove shares |
| `nfs add NAME NETWORK`, `nfs remove NAME` | Manage NFS exports |
| `app list` | List apps and which are installed |
| `app install NAME` | Install an app (needs Docker) |
| `app update NAME` / `app backup NAME` | Update an app, or back up its data |
| `app remove NAME` | Remove an app and keep its data |
| `security` | Check the server's security settings |
| `health` / `health --alert` | Check disk and services, and optionally send an alert |
| `safe-mode on` / `safe-mode off` | Turn recovery-only mode on or off. It stays on until turned off |
| `--scheduled-backup` | Run one backup without prompts (used by the timer) |

## Terminal menu

| Key | Menu |
|---|---|
| `1` | Make a site |
| `2` | Manage MariaDB |
| `3` | Set up services: mail, FTP, phpMyAdmin, Samba |
| `4` | Manage server: IP address, services, firewall |
| `5` | Reload all services |
| `6`, `h`, `?` | Help |
| `7` | Docker |
| `8`, `b` | Backups |
| `9`, `a` | App Store |
| `10`, `s` | Server care |
| `11`, `c` | Settings: colors, banner, screen clearing, start mode |
| `12`, `m` | Minecraft |
| `13`, `n` | Storage and NAS |
| `0`, `q` | Exit |

Type a word such as `ssl`, `firewall` or `backup` to jump straight there. Type `/` to list every destination.

## Web UI

| Page | Use it to |
|---|---|
| Dashboard | See uptime, RAM, CPU and service states |
| Manage sites | Edit or remove sites |
| Create site | Follow a guided setup with live output |
| DNS | Manage zones and records, including MX |
| MariaDB | Manage databases, users and backups |
| Services | Manage packages and mail accounts |
| Server control | Control services and the firewall, repair packages |
| Network | View or change IP settings |
| Docker | Manage containers and one-click apps |
| Terminal | Use a shell on the server |

The **Docker** page has App Store and Images tabs. **Server control** has Server care, Backups and Certificates tabs.

**Server control > Recovery** takes, compares and restores configuration snapshots, runs the doctor, shows the audit log and changes the web password. The first password must be set from the terminal.

Press `g` then a letter to move between pages. In the terminal, paste with `Ctrl+V`, right-click or **Paste**.

**Tailscale** is offered at startup unless you listen on `127.0.0.1`. It is optional. If you accept, devices on your tailnet can reach the UI.

## App Store

Install Docker first (menu `7`, then `1`), then press `a`.

| App | Name | Local port |
|---|---|---|
| Uptime monitoring | `uptime-kuma` | 3001 |
| Git hosting | `gitea` | 3000 |
| Password manager | `vaultwarden` | 8222 |
| Files and calendar | `nextcloud` | 8081 |
| Media server (files in `/srv/media`) | `jellyfin` | 8096 |
| Database | `postgres` | 5432 |

Apps listen only on the server itself. To open one in a browser, choose **Publish on a domain**, and add an email to get HTTPS. Use HTTPS for anything with a login; Vaultwarden requires it.

Choose **Back up data** for each app. The scheduled backup saves app settings, not app data.

## Server care

Press `s` to run a security check, set up Discord, Slack or ntfy alerts (checked every 15 minutes), turn on automatic security updates, protect SSH with fail2ban or add swap.

## HTTPS with Let's Encrypt

Before you start, point the domain's DNS record at the server's public IP and allow ports 80 and 443 through your router or cloud firewall. Then create the site and run `cert`, or pick Let's Encrypt in the menus.

To practise without hitting rate limits, get an untrusted test certificate with `sudo ZM_CERT_STAGING=1 python3 zervermanager.py cert DOMAIN EMAIL`. To replace it with a real one, run `sudo certbot delete --cert-name DOMAIN` first, then `cert` again.

## Local HTTPS for testing

`cert` also works with IP addresses and private names such as `myserver.local`. These are signed by the server's own certificate authority, because Let's Encrypt cannot verify them.

```bash
sudo zervermanager cert myserver.local you@example.com
sudo zervermanager cert 192.168.1.10 you@example.com
```

Create the site first. Import `/etc/zervermanager/ca/ca.crt` on each testing device, or the browser will warn you. A `.local` name must also resolve on that device, through mDNS or its hosts file. Certificates last 397 days; run the command again to renew.

## Mail signing (DKIM)

Install the mail server, then run `sudo zervermanager dkim example.com`, or choose option 6 in the mail menu. If this server hosts the domain's DNS zone, the record is added for you. Otherwise, add the TXT record it prints at your DNS provider. `.local` mail is signed too, but only servers that can read your DNS can verify it.

## Minecraft

Install Docker, then press `m`, or open **Docker > Minecraft** in the web UI. You must accept the Minecraft EULA. The server port is open to your network, and Docker bypasses ufw rules, so turn on a whitelist: `whitelist on`, then `whitelist add NAME`. Back up the world from the Minecraft menu.

## Storage and NAS

Press `n`, or open **Server control > Storage** in the web UI.

- **File shares** (Samba) for Windows, macOS and Linux, each with its own user. Deleted files go to a `.recycle` folder, and a share can serve as a macOS Time Machine disk.
- **NFS exports** for Linux clients on a private network.
- **Disk tools:** usage bars, SMART health and a large-file finder.
- **Login summary:** uptime, memory, disk space and failed services shown at SSH login.

Files live in `/srv/shares`. **Scheduled backups do not include them**, so copy important files to another disk or machine. Disks are never formatted or partitioned by this program.

## Backups

1. Press `b` in the terminal menu.
2. Choose **Back up now**, or schedule daily or weekly (Sunday) backups.

Backups contain sites, server configs and all databases. They are stored in `/var/backups/zervermanager`, and the newest 7 are kept. Copy them to another machine. Install `pigz` for faster compression.

To restore by hand, from inside a backup folder:

```bash
tar -tzf files.tar.gz                  # list the contents
mkdir ~/restore && sudo tar -xzpf files.tar.gz -C ~/restore
sudo mysql < databases.sql             # overwrites current databases
```

## OS support

Zervermanager targets server operating systems.

| Status | OS |
|---|---|
| Supported | Debian 12, Ubuntu Server 24.04 LTS |
| Supported, less tested | Debian 11 and 13, Ubuntu Server 22.04 and 26.04 LTS |
| Planned | RHEL and compatible servers, such as Rocky Linux and AlmaLinux |
| Not supported | Desktop editions and desktop-focused distributions |

On Ubuntu, network settings use netplan.

## Languages

| Language | Used for |
|---|---|
| Python | The program |
| JavaScript, HTML, CSS | The web UI |
| Bash | Installer and tab completion |
| Go (experimental) | `experiments/zm-status`, a small JSON status tool. Nothing depends on it: `cd experiments/zm-status && go run .` |

## Development

```bash
python3 tests/run_tests.py
```

- Backend code is in `zm/`, frontend files in `web_config/`.
- All guides: [documentation index](docs/INDEX.md).
- More: [code layout](docs/ARCHITECTURE.md), [API paths](docs/WEB_API.md), [function reference](docs/FUNCTIONS.md).

## Plans

Next up are a firewall rules table and, later, RHEL-family support. See the [near-term plan](docs/plans/ROADMAP.md), the [long-term plan](docs/plans/LONG_TERM_ROADMAP.md) and the [todo list](docs/plans/TODO.md).

---

## License

This project is licensed under the **GNU Affero General Public License v3.0**, with **additional custom terms** imposed by the original author — including, but not limited to, restrictions on commercial use, mandatory attribution, and an extended disclaimer of warranty and liability. See the full text in [`LICENSE`](LICENSE) for details.

**Use of this software constitutes acceptance of these terms in full.**

> **⚠️ License Notice:** This project is licensed under the **GNU AGPLv3 with additional restrictive terms** (including a no-commercial-use clause without written permission — see [`LICENSE`](LICENSE)). **By downloading, installing, or running this software, you confirm that you have read, understood, and agree to be bound by all terms of the license.** If you do not agree, do not use this software.
