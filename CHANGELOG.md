# Changelog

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
