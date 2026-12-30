# Changelog

## 2.5.0

### Fixed
- Web network tab: "Show" printed nothing, and static or DHCP on Debian fed answers into the wrong prompts.
- Firewall status was blank.
- OpenDKIM failed to start because the config had no `PidFile`.
- Apache HTTPS sites were unreachable on port 443.

### Changed
- Web network tab: interfaces are detected and picked from a list.
- Removed references to the `dev` branch.

## 2.4.0

### Fixed
- Local SSL and Let's Encrypt failed with "nginx failed to start" while Apache held port 80 or 443, and local SSL still reported success.
- The terms text no longer contains placeholders.

### Changed
- Docker web page: one-click containers moved under Apps; Minecraft is a server table with one console box.

### Added
- `terms` command, and guides for installation, SSL and mail, Docker, storage and troubleshooting.

## 2.3.0

### Fixed
- `--dry-run` no longer creates site folders, snapshots or config files.
- Safe mode now stays on until you turn it off.
- Docker container logs show in the terminal menu.
- Doctor skips services that are not installed.

### Added
- Web: a safe mode switch on the Recovery tab.

## 2.2.0

### Fixed
- Snapshots were empty on systems without `zstd`, yet reported success.
- Snapshot diff compared against the whole filesystem and timed out.
- Restore no longer writes through symlinks, and fails when nothing can be restored.

### Added
- Web: Recovery tab (snapshots, doctor, audit log, password change), and Minecraft logs, backup and remove.
- Web: name suggestions, buttons disabled while a task runs, and a light entrance animation for app cards.

## 2.1.0

### Added
- Storage and NAS: Samba shares with a recycle bin and Time Machine support, NFS exports, disk usage, SMART health, large-file finder and an SSH login summary.
- Health alerts now cover full data disks and failing drives.

## 2.0.0

### Added
- Minecraft Java servers (terminal, commands and web).
- DKIM signing with OpenDKIM.
- HTTPS for IP addresses and private names through a local certificate authority.

## 1.9.0

### Added
- `install.sh` installer and Bash tab completion.
- Menu search, a Settings menu, a `status` command and `--no-color`.
- Experimental Go status tool in `experiments/zm-status`.

### Fixed
- Closed input (a dropped session) now exits cleanly.
- `--dry-run` works before or after a command.

## 1.8.0

### Added
- Ubuntu Server LTS (22.04, 24.04, 26.04) is a supported target.
- The web network form works with netplan.

### Fixed
- Dovecot syntax follows the installed version, not the distro name.
- `ifupdown` is no longer installed on netplan systems.
- PHP socket detection uses the installed PHP version.
- Rejected netplan changes are rolled back.
- Health checks watch `named`.

## 1.7.0

### Added
- Web UI: App Store and Images tabs on the Docker page; Server care, Backups and Certificates tabs on Server control.
- App Store: Uptime Kuma, Gitea, Vaultwarden, Nextcloud, Jellyfin and PostgreSQL, with update, logs, publish, backup and remove.
- Docker image management and live resource usage.
- Server care: security check, health check with webhook alerts, automatic security updates, fail2ban and swap.
- `app`, `security` and `health` commands.

### Fixed
- Docker running-container count was always 0 or 1.
- Docker install now works on arm64 and uses the Ubuntu repository on Ubuntu.
- The PostgreSQL one-click service is pinned to version 17.

## 1.6.0

### Fixed
- Let's Encrypt for Apache sites now goes through nginx, which owns port 80.
- `www.` is requested only when it has a DNS record.
- Missing DNS or a bad email is reported before Certbot runs.
- Web terminal no longer freezes after about 300 KB of output.
- `--dry-run` no longer enables or disables nginx sites.
- Removed packages with leftover config no longer count as installed.
- Stricter cross-origin, site name and database password checks.

### Added
- Optional web UI password (`passwd`).
- `cert`, `backup` and `version` commands; `doctor --fix` restarts stopped services.
- Manual and scheduled backups, and a terms agreement at startup.

### Changed
- New terminal screens. The code is split into the `zm/` package.
