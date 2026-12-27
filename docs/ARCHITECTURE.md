# Code layout

`zervermanager.py` is the entry point. All other code is in `zm/`.

| Module | Holds |
|---|---|
| `cli` | Startup and command-line arguments |
| `constants, core` | Shared values, prompts, running commands, file helpers |
| `ui, menus, terms` | Screen drawing, menus, terms gate |
| `apache, apache_sites` | Apache service and Apache sites |
| `nginx, nginx_sites` | Nginx service and Nginx sites |
| `proxy_sites` | Static sites and the BIND9 menu |
| `wordpress, sitemeta` | WordPress, certificates, site records |
| `dns, network` | BIND9 zones and network interfaces |
| `mariadb, mail, services, docker` | Databases, mail, FTP/phpMyAdmin/Samba, containers |
| `system, metrics` | Services, packages, CPU/RAM/uptime |
| `backups, safety` | Backups; transactions, snapshots, trash, incidents, jobs |
| `auth` | Version, audit log, login code (not enforced), validators |
| `certs, webauth` | Let's Encrypt; web UI password |
| `webserver, webapi, terminal, netaccess` | Web UI server, extra API, web shell, remote access |
| `qrcodegen` | Third-party QR code library |
| `apps` | App Store (Compose projects) |
| `care` | Security, health alerts, updates, fail2ban, swap |
| `prefs` | Settings menu and menu search |
| `webfeatures` | Actions behind the newer web tabs |
| `localssl` | Local certificate authority |
| `dkim` | OpenDKIM setup |
| `minecraft` | Minecraft servers |
| `storage` | NAS features |
| `dryrun` | Blocks file changes and commands during `--dry-run` |

## Rules when editing

- Call other modules through the module name, such as `core.run(...)`, so tests can replace them.
- `zervermanager.<name>` forwards to whichever module owns the name. Keep top-level names unique.
- Write files with `core.write_file` or `core.write_json`, which respect dry-run.
- Check packages with `core.is_installed`.
- New modules are loaded from the list in `zervermanager.py`.
