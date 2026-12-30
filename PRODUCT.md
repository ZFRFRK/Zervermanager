# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Existing codebase (not greenfield), recorded because future work must preserve it:

- Backend: Python 3. Entry point is `zervermanager.py`. The `zm/` package contains 41 Python files: 40 modules listed in `_MODULES` in `zervermanager.py`, plus `zm/__init__.py`. Uses the Python standard library only; there are no external pip dependencies in the current project. README badge states Python 3.10+.
- Frontend: framework-free HTML, CSS and vanilla JavaScript in `web_config/`, served by the Python backend. No React, Vue, TypeScript, npm build pipeline or frontend framework. Self-hosted JetBrainsMono Nerd Font WOFF2 files (Regular, Medium, Bold, Italic) are in `web_config/fonts/`.
- Testing: Python `unittest` suite run with `python3 tests/run_tests.py`; Node.js frontend tests in `tests/frontend_safety.test.mjs` and `tests/operator_desktop.test.mjs`, using `tests/browser_harness.mjs`. The tests do not require npm packages or a build step.
- Installer: `install.sh` copies `zervermanager.py`, `zm/` and `web_config/` to `/opt/zervermanager/app`, writes the `/usr/local/bin/zervermanager` launcher and installs Bash completion. `completions/zervermanager.bash` is included.
- Experimental: `experiments/zm-status` is a small Go JSON status tool; nothing in the application depends on it.

## Users

Primary users are self-hosters and personal or small-office server administrators operating Debian/Ubuntu servers as root via `sudo`, usually in local, trusted-LAN or private-overlay (for example Tailscale) environments. Their job is to configure, monitor, operate, protect and recover a single server through the browser administration interface, the terminal menu or the CLI.

Secondary users are maintainers and contributors extending the Python modules, static frontend, tests and documentation.

## Product Purpose

Zervermanager is a self-hosted Debian/Ubuntu server management application with a browser-based administration interface, an interactive terminal menu and direct CLI commands. It centralizes server monitoring, Apache/Nginx and site/reverse-proxy management, DNS, mail, MariaDB, Docker and one-click apps, system services, networking/firewall, storage/NAS, backups, configuration snapshots, recovery tooling and a browser terminal.

It exists to make Linux server administration available from one lightweight tool without a hosted control plane or pip dependency installs. Success means the existing management tasks remain complete from both CLI and web interfaces, with truthful state, recoverable changes, preserved backend integrations and API contracts, and no unnecessary dependencies.

## Positioning

Self-hosted, single-server-first Debian/Ubuntu administration that combines a CLI, a terminal menu and a browser UI over one stdlib-only Python backend and a framework-free static frontend. Its documented direction is deliberately not a cloud service, hosting provider or orchestration platform. Compatibility and security claims must match what is actually implemented and tested.

## Operating Context

- Runs on Linux server systems, normally as root through `sudo`. First run requires reading the terms and typing `I AGREE`; the record lives at `/etc/zervermanager/terms_accepted.json`. `version` and `terms` are exempt, and pre-agreed scheduled backup/health timers run without prompting.
- Startup offers the Web Configuration UI (default) or the terminal menu. The web UI defaults to `http://<server-ip>:8090`, binds `0.0.0.0` unless `--listen` is given, and accepts a preferred `ZM_PORT`. Other options include `--no-color`, `--dry-run`, `--scheduled-backup`, `status` and `version`.
- Web UI pages: Dashboard; Create site; Sites; DNS zones; MariaDB; Install services (Mail server, FTP server, phpMyAdmin, Samba); Server control (Services control, Firewall (UFW), Reload all, OS maintenance, Recovery, Storage, Server care, Backups, Certificates); Terminal; Network; Docker (Containers, Minecraft, Apps, Images, Create); Help. Keyboard support includes a `Ctrl+K` command palette, `g` + letter page shortcuts, `r`, `?`, and a "Simple view" toggle.
- Terminal menu groups: make a site, manage MariaDB, set up services, manage server, reload services, help, Docker, backups, App Store, server care, settings, Minecraft, storage/NAS. Typing a word searches destinations; `/` lists them.
- The browser terminal is a single long-lived PTY shared by all connected web clients; it starts a login shell with the server process's privileges (normally root) and retains up to 300,000 bytes of scrollback.
- Tailscale is offered at startup unless the UI listens on `127.0.0.1`. The phone-access helper is explicitly marked WIP; do not assume phone reachability works.
- Persisted locations used by the app include `/etc/zervermanager` (terms, web auth, local CA), `/var/lib/zervermanager` (snapshots, journal, trash, lock files), `/var/log/zervermanager/audit.jsonl`, `/var/backups/zervermanager` (server backups), `/srv/shares` (Samba/NFS data), `/opt/zervermanager/stacks` (App Store stacks) and `/root/zervermanager-restore` (manual backup extraction target).
- Development and operations reference: `README.md`, `CHANGELOG.md`, `docs/` (architecture, function reference, security model, backups, transactions/recovery, monitoring/incidents, web API/terminal, development workflow and guides), `tests/`, and the `.impeccable/critique` reports.

## Capabilities and Constraints

### Confirmed capabilities

- Server monitoring and metrics: dashboard uptime, RAM, CPU and service states; top-bar status pips for Apache, Nginx, BIND, MariaDB, Postfix and UFW; health checks, watchdog/incident records and optional Discord, Slack or ntfy alerts.
- Apache and Nginx management, including site creation flows for Apache + PHP + DB (LAMP), Nginx + PHP + DB (LEMP), WordPress, static HTML and reverse proxy; site inventory, docroot, database password and vhost editing; enabling/disabling sites.
- DNS management through BIND9 zones, records (including MX), zone creation and DNS testing.
- Mail server management: Postfix/Dovecot setup, domains and accounts, install/repair/uninstall flows, and DKIM signing with OpenDKIM.
- MariaDB management: databases, users and backups.
- Docker management: containers, images, one-click App Store apps (Uptime Kuma, Gitea, Vaultwarden, Nextcloud, Jellyfin, PostgreSQL), app publish/update/logs/backup/remove, and Minecraft Java servers.
- System services, package/OS maintenance, UFW firewall controls, service reloads and network configuration (ifupdown and netplan).
- Server care: security check, health check, webhook alerts, automatic security updates, fail2ban and swap setup.
- Storage and NAS: Samba file shares with recycle bin and Time Machine support, NFS exports, disk usage, SMART health, large-file finder and SSH login summary. Disks are not formatted or partitioned by the program.
- Backups and recovery: manual and scheduled daily/weekly server backups to `/var/backups/zervermanager` (newest 7 kept), configuration snapshots with diff/restore and checksums, change transactions with journal/rollback, safe mode, trash, doctor checks, audit log and password management. Scheduled backups cover selected files and all-database dumps; they do not include `/srv/shares`, application data, volumes or general home/Maildir data.
- Browser terminal with streamed PTY output and resize support.
- CLI commands: `snapshot`, `audit`, `doctor`, `passwd`, `cert`, `backup`, `version`/`--version`, `status`, `dkim`, `minecraft`, `storage`, `share`, `nfs`, `app`, `security`, `health`, `safe-mode`, `terms` and `--scheduled-backup`.
- Experimental `experiments/zm-status` Go status tool, with no runtime dependency from the main app.

### Technical and preservation constraints

- Preserve all existing functionality, CLI and web behavior, backend integrations and API contracts. Do not replace real functionality with placeholders.
- Do not migrate the project to another framework or introduce unnecessary dependencies. Keep the stdlib-only Python backend and framework-free frontend unless explicitly decided otherwise.
- Call modules through their module names (`core.run(...)`, etc.) so tests can replace them; new `zm/` modules must be added to `_MODULES` in `zervermanager.py`; keep top-level names unique.
- Respect `--dry-run` and route commands/writes through `core`/`safety` wrappers. Dry-run coverage is partial: it does not intercept every low-level call, so do not claim the whole app is side-effect-free.
- Current version is 2.4.0 (README, `zm/constants.py`, CHANGELOG). License is GNU AGPLv3 with additional custom terms, including restrictions on commercial use without written permission, mandatory attribution and an extended warranty/liability disclaimer; see `LICENSE`.
- Firewall rules table and RHEL-family support are listed as roadmap items, not completed features.

### Security constraints (current implementation facts, not guarantees)

- The web interface includes an administrative shell and normally runs as root. Treat access to the panel as administrative access to the server.
- There is no per-user account system and no login requirement by default: when no admin password hash exists, requests pass. An optional single shared HTTP Basic Auth password for user `admin` can be set from the server terminal with `sudo zervermanager passwd` (or removed with `passwd --remove`); the first password must be set from the terminal. Failed attempts are rate-limited by client IP (10 failures per five-minute window).
- Session ownership, roles, RBAC and CSRF helpers exist in code but are not the active API authorization boundary; API handlers use a synthetic `web` administrator context. POST requests receive an Origin/Host check, which is not complete per-session CSRF protection.
- The built-in web server uses plain HTTP. HTTP Basic credentials are only Base64-encoded. The default listener is all IPv4 interfaces on port 8090.
- All browser clients share one PTY session. There is no per-user terminal isolation, separate command history or session ownership.
- The audit log is best-effort local evidence, not a tamper-proof ledger.
- Intended access context is a trusted LAN, a private overlay such as Tailscale, loopback plus an SSH tunnel, or a properly configured HTTPS reverse proxy in front of a loopback-bound instance. Do not describe the web interface as safe for public internet exposure. Do not invent authentication systems or claim security features that are not implemented.

### Open decisions

- **OS support matrix:** the project brief names Debian 11, 12 and 13. The current `README.md` lists Debian 12 and Ubuntu Server 24.04 LTS as supported, Debian 11/13 and Ubuntu Server 22.04/26.04 LTS as supported but less tested, RHEL-family as planned, and desktop editions as unsupported. Whether Ubuntu Server remains in scope and how support tiers should be stated is not confirmed.
- **Mobile/phone surface:** whether phone widths are a first-class supported interface is unresolved. The phone-access helper is marked WIP, and prior critique reports document broken split layouts at narrow widths.
- **Accessibility baseline:** no formal conformance standard (for example WCAG level) has been confirmed.
- **Redesign scope:** the binding visual direction conflicts with some incumbent details (glow-heavy Hyprland "ricing" styling and the Arknights: Endfield trivia ticker in `web_config/makesite.js`). How much incumbent visual detail changes is not yet decided; all product functionality must be preserved.
- **Multi-user accounts/roles/permissions:** explicitly deferred in `docs/plans/ROADMAP.md`; the current product is a shared-administrator panel, and adding accounts is not an approved current feature.

## Brand Commitments

- Name: Zervermanager. Repository/author handle: ZFRFRK. Version 2.4.0. License: AGPLv3 plus additional terms in `LICENSE`.
- Voice and behavior: honest, understated and operator-focused. Status and progress must be truthful; errors must say what failed and what to do; never imply a security capability or completion state that is not real. The product brief explicitly forbids game-themed styling or Arknights: Endfield branding.
- Binding visual direction from the project brief: a professional, premium Linux desktop-inspired administration tool. Use Hyprland as visual inspiration, especially a persistent desktop-style sidebar, organized navigation, Waybar-inspired top navigation and status area, precise panel layouts and smooth, restrained interactions. Typography: JetBrainsMono Nerd Font as the primary typeface (self-hosted WOFF2 files already exist in `web_config/fonts/`). Aesthetic: sophisticated dark interface, professional and understated, restrained accent colors, clean surfaces, precise borders, smooth purposeful interactions.
- Explicitly avoid: generic AI dashboard aesthetics, excessive gradients and glowing effects, unnecessary glassmorphism, excessive cards and rounded containers, game-themed styling and Arknights: Endfield branding.
- Incumbent implementation note: `web_config/style.css` currently carries a "HYPRLAND RICING DESIGN SYSTEM — Catppuccin / Wayland" header with glow/glass tokens and `--ui-zoom: .8`, and `web_config/makesite.js` currently contains an Arknights/Endfield lore ticker shown during site creation. These are existing code facts that conflict in part with the stated brand constraints; they are not approved brand commitments.

## Evidence on Hand

- Product and operator documentation: `README.md`, `CHANGELOG.md`, `LICENSE`, `docs/INDEX.md`, `docs/ARCHITECTURE.md`, `docs/FUNCTIONS.md`, `docs/SECURITY_MODEL.md`, `docs/BACKUPS.md`, `docs/TRANSACTIONS_AND_RECOVERY.md`, `docs/MONITORING_AND_INCIDENTS.md`, `docs/WEB_API.md`, `docs/WEB_API_GUIDE.md`, `docs/WEB_TERMINAL.md`, `docs/DEVELOPMENT_WORKFLOW.md`, guides (`INSTALL`, `SSL_AND_MAIL`, `DOCKER_AND_APPS`, `STORAGE`, `TROUBLESHOOTING`) and plans (`ROADMAP`, `LONG_TERM_ROADMAP`).
- Source: `zervermanager.py`, `zm/` (41 Python files), `web_config/` (`index.html`, `style.css`, `app.js`, `features.js`, `fx.js`, `makesite.js`, `motion.js`, `qr.js`, `term.js`, `fonts/*.woff2`, `video.mp4`), `install.sh`, `completions/zervermanager.bash`, `experiments/zm-status`.
- Tests: Python unittest modules under `tests/` with `tests/run_tests.py`; Node tests `tests/frontend_safety.test.mjs`, `tests/operator_desktop.test.mjs` and shared `tests/browser_harness.mjs`.
- Prior design review evidence: `.impeccable/critique/2026-12-22T05-02-29Z__web-config-index-html.md` and `.impeccable/critique/2026-12-25T02-09-08Z__web-config-index-html.md` (desktop/mobile UX, accessibility and design-system findings). These are review evidence, not product commitments or a current design system record.
- Absent at initialization: no `PRODUCT.md` or `DESIGN.md` previously existed; no `package.json` or npm build pipeline; no external pip dependency manifest; no multi-user account system; no marketing site, testimonials, pricing or confirmed success metrics. Do not fabricate those assets or claims.

## Product Principles

1. **Safe by default, recoverable by design.** Prefer preflight checks, previews, dry-run, snapshots, validation, rollback and clear confirmation over risky one-click actions; make backup/restore/removal paths understandable.
2. **One coherent product across interfaces.** CLI, terminal menu, web UI and API should expose the same underlying operations and report the same server state.
3. **Self-hosted and single-server-first.** No mandatory hosted account, cloud control plane or orchestration platform; support private networks as the normal deployment context.
4. **Lightweight and dependency-light.** Preserve the no-`pip` Python/stdlib approach and framework-free frontend; avoid new dependencies or migrations without a clear, approved reason.
5. **Truthful and preservative.** Never fake functionality, hide limitations or overstate security. Preserve existing functionality, integrations and API contracts while improving the experience.

## Accessibility & Inclusion

- No formal accessibility standard or conformance target is confirmed (open decision).
- Existing interface features include keyboard shortcuts (`Ctrl+K` command palette, `g` + letter navigation, `r`, `?`), a Motion setting stored under `zm-motion`, focus trapping in modals and some ARIA labels.
- Prior critique reports in `.impeccable/critique/` document accessibility and responsive issues in the incumbent UI: a 0.8 global UI zoom that shrinks text and targets, low-contrast primary/dim text, unlabeled form fields, incomplete tab semantics, invalid OS reduced-motion media queries, color-only service indicators and broken narrow/phone layouts. Treat these as known evidence to verify and address in future UI work, not as resolved.
