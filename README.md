<div align="center">

# Zervermanager

**A Debian server manager with a browser UI and a terminal menu: sites, DNS, mail, databases, Docker and a live shell.**

[![Version](https://img.shields.io/badge/Version-1.5.0-informational.svg)](#)
[![License: AGPL v3 + Additional Terms](https://img.shields.io/badge/License-AGPLv3%20%2B%20Additional%20Terms-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue?logo=python&logoColor=white)](https://www.python.org/)
[![Platform: Debian 12](https://img.shields.io/badge/Platform-Debian%2012-A81D33?logo=debian&logoColor=white)](https://www.debian.org/)

No `pip` installs.

</div>

> **Security:** the web UI has **no login** and includes a shell, usually as root. Use it only on a trusted network, and restrict the port with your firewall.

## Quick start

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
| `--dry-run` | Preview without running commands | `sudo python3 zervermanager.py --dry-run` |
| `--listen ADDRESS` | Web UI listen address (default `0.0.0.0`) | `sudo python3 zervermanager.py --listen 127.0.0.1` |
| `ZM_PORT=PORT` | Preferred web UI port (default `8090`) | `sudo ZM_PORT=9000 python3 zervermanager.py` |

If the port is busy, you can free it or use the next available one.

## Commands

Run as `sudo python3 zervermanager.py <command>`. The command must come before any option.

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
| `safe-mode on` / `safe-mode off` | Turn recovery-only mode on or off |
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
| `0`, `q` | Exit |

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

Press `g` then a letter to move between pages. In the terminal, paste with `Ctrl+V`, right-click or **Paste**.

**Tailscale** is offered at startup unless you listen on `127.0.0.1`. It is optional. If you accept, devices on your tailnet can reach the UI.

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

| Status | OS |
|---|---|
| Supported | Debian 12 (Bookworm) |
| Probably OK | Debian 11 and 13, Ubuntu, Raspberry Pi OS |
| Not supported | Arch, RHEL, Alpine |

## Development

```bash
python3 tests/run_tests.py
```

- Work happens on the [`dev`](https://github.com/ZFRFRK/Zervermanager/tree/dev) branch.
- Backend code is in `zm/`, frontend files in `web_config/`.
- More: [code layout](docs/ARCHITECTURE.md), [API paths](docs/WEB_API.md), [function reference](docs/FUNCTIONS.md).

## Roadmap

- [ ] Login for the web UI
- [ ] Firewall rules table
- [ ] `--version` option
- [ ] Broader Ubuntu support

---

## License

This project is licensed under the **GNU Affero General Public License v3.0**, with **additional custom terms** imposed by the original author — including, but not limited to, restrictions on commercial use, mandatory attribution, and an extended disclaimer of warranty and liability. See the full text in [`LICENSE`](LICENSE) for details.

**Use of this software constitutes acceptance of these terms in full.**

> **⚠️ License Notice:** This project is licensed under the **GNU AGPLv3 with additional restrictive terms** (including a no-commercial-use clause without written permission — see [`LICENSE`](LICENSE)). **By downloading, installing, or running this software, you confirm that you have read, understood, and agree to be bound by all terms of the license.** If you do not agree, do not use this software.
