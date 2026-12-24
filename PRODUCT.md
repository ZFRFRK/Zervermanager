# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Primary: a solo self-hoster or small-office operator administering a personal, home, or small-office Debian server on a trusted local network. They run Zervermanager as root on the server and use the browser interface from another device on the same LAN, or use the terminal menu directly.

Secondary: less-experienced administrators who need guided, readable workflows, and technical operators who want dense controls and keyboard access. The same person may move between the browser UI and the CLI for the same tasks.

## Product Purpose

Zervermanager is a self-hosted Debian server management application with two interfaces over one backend: a browser-based administration UI and a classic terminal menu. It centralizes server monitoring and metrics, Apache and Nginx site and reverse-proxy management, DNS, mail, MariaDB, Docker, system services, networking and firewall control, backups and configuration snapshots, and a real browser terminal.

It exists so one operator can set up and run a Debian server without assembling a separate panel stack. Success means real server work can be completed end-to-end from either interface, with live command output and truthful state at every step.

## Positioning

A zero-install, framework-free Debian control panel. Copy the repository to the server and run `sudo python3 zervermanager.py`, then choose the browser UI or CLI. The backend is Python 3 using the standard library plus system tools, with no pip dependencies; the frontend is plain HTML, CSS, and vanilla JavaScript served from `web_config/`, with no frontend framework or npm build step. Both interfaces ship together and preserve the same underlying operations.

## Operating Context

- Officially targets Debian 11 (bullseye), 12 (bookworm), and 13 (trixie). Other Debian releases, Ubuntu, and Raspbian/Raspberry Pi OS are classified by the code as uncertain or experimental (Ubuntu is explicitly warned as experimental/unsupported); any other OS is unsupported and requires an override. Arch, RHEL, and Alpine are not supported.
- Started with `sudo python3 zervermanager.py`. On first run the interactive terms gate in `zm/terms.py` requires typing `I AGREE`; acceptance is stored under `/etc/zervermanager/`.
- Startup offers the Web Configuration UI (default/recommended) or the CLI menu. The Web UI defaults to `http://<server>:8090`; `--listen 127.0.0.1` restricts access to loopback, and `ZM_PORT` can override the port (reserved ports excluded).
- The Web UI is currently unauthenticated and includes a real shell. The README instructs operators to allow only trusted addresses through their firewall. It is intended for trusted LAN environments, never public internet exposure.
- Optional Tailscale setup is offered at Web UI startup when not bound to loopback. The phone/Tailscale QR access flow is marked WIP and explicitly not verified from phones.
- Source layout: `zervermanager.py` is the entry point and forwards top-level names to modules in `zm/` (30 Python files: 29 feature modules plus `__init__.py`). `web_config/` is the complete frontend. `docs/` contains architecture, function, and Web API references.
- Development verification: `python3 tests/run_tests.py` runs the Python `unittest` suite. Node.js frontend safety tests live in `tests/frontend_safety.test.mjs`; headless browser portions require Chrome/Chromium and skip when unavailable.

## Capabilities and Constraints

Confirmed capabilities:

- Monitoring and metrics: dashboard with uptime, CPU, RAM, disk usage (CLI), load, and service states for Apache2, Nginx, BIND9, MariaDB, Postfix, Dovecot, and UFW; `/api/status` and `/api/health`.
- Web servers and sites: Apache2 and Nginx service/site management; LAMP, LEMP, static, reverse proxy, WordPress, and Docker-backed site creation; self-signed and Let's Encrypt/certbot TLS; vhost create, modify, enable, disable, delete, toggle, and site file upload; site metadata records.
- DNS: BIND9 forward and reverse zones, MX record management, zone listing/creating/deleting, DNS testing, validation, and reload.
- Mail: Postfix, Dovecot, Roundcube setup and configuration; mail user management; mail diagnostics and repair; mail DNS/MX handling; phpMyAdmin exposure where applicable.
- MariaDB: ensure installation, databases and users create/drop, grants and revokes, password changes, backup and restore, database inspection.
- Docker: install, container listing and management, logs, container-backed sites, one-click Portainer/Redis/PostgreSQL, prune and cleanup.
- System and networking: package dependency checks and installs, service control, reload all, UFW firewall management, package repair, static/DHCP network configuration for ifupdown with netplan detection.
- Additional services: FTP (vsftpd), phpMyAdmin, and Samba share install/delete flows.
- Backups and recovery: manual and systemd-timer scheduled backups to `/var/backups/zervermanager` (sites/config tarball plus `mysqldump --all-databases`, keep newest 7, optional `pigz`); configuration snapshots with diff and checksum-verified restore; trash archive-before-delete; incidents; watchdog checks with rate-limited autoheal; dead-man switch; background jobs with logs; safe mode; plan/apply confirmation tokens; audit log with secret redaction; single-instance and operation locks.
- Browser terminal: shared PTY login shell with colors, scrollback, history, paste, `^C`, clear, restart, and window-driven resize; runs as the user running Zervermanager, normally root.
- CLI commands and flags: `--dry-run`, `snapshot list|create|diff ID|restore ID`, `audit`, `doctor [--fix]`, `safe-mode on|off`, `--scheduled-backup`, and `--listen ADDR`. The README specifies that a command must come first, before options.
- Web UI: dashboard and pages for Dashboard, Create site, Sites, DNS zones, MariaDB, Install services, Server control, Terminal, Network, Docker, and Help; persistent sidebar, Waybar-inspired top bar with service status and clock, command palette (`Ctrl+K`), `g`-prefixed keyboard shortcuts, `r` reload, `?` shortcut overlay, Simple view toggle, flat-dark default theme with optional glass alternate, responsive layout, and tutorial video.

Durable constraints:

- Backend remains Python 3 standard-library code using system tools (`apt`/`dpkg`, `systemctl`, `apache2ctl`, `nginx`, `named-checkconf`, `mysql`/`mysqldump`, `docker`, `ufw`, `tar`, `certbot`, and similar) at runtime. `zm/qrcodegen.py` is a vendored QR library. No pip dependencies.
- Frontend remains framework-free HTML, CSS, and vanilla JavaScript in `web_config/` (`index.html`, `style.css`, `app.js`, `fx.js`, `makesite.js`, `motion.js`, `qr.js`, `term.js`) served by the Python backend. No React, Vue, TypeScript, npm build pipeline, or frontend framework. Self-hosted WOFF2 fonts live in `web_config/fonts/`.
- Preserve all existing functionality, CLI and web behavior, backend integrations, and API contracts (inventory in `docs/WEB_API.md`). Do not replace real behavior with placeholders, migrate to another framework, or introduce unnecessary dependencies.
- `zervermanager.py` is a forwarding entry point; modules live in `zm/` and must keep cross-module references resolvable as tested by `tests/test_modules.py`.
- No login or authentication is enforced on the Web UI. `zm/webserver.py` grants every request a guest-admin session; `zm/webapi.py` legacy login endpoints return success without credentials. `zm/auth.py` contains session, scrypt, CSRF, login, and auth-reset scaffolding, but it is not an enforced gate. The Web UI includes a real administrative shell. Do not describe the product as safe for public internet exposure, do not invent authentication systems, and do not claim security features exist when they are not implemented.
- `--dry-run` previews commands without running them where implemented; shared helpers respect it for file writes.
- License: GNU AGPL v3 with additional terms in `LICENSE` (including attribution protection and commercial-use restrictions).

Open decisions:

- Whether and when to enforce authentication. Scaffolding exists in `zm/auth.py` and `/api/auth/reset`, but login is disabled and the product is currently an open control panel; the brief forbids inventing auth systems.
- Whether to finish the paused phone/Tailscale access flow and officially support reaching the UI from phones; it is marked WIP and not phone-verified.
- Whether to extend official support beyond Debian 11/12/13. Ubuntu paths exist but are experimental; other Debian releases and Raspbian are treated as uncertain.
- Whether all destructive mutations should be wrapped in the existing transaction/safety layer, and whether snapshots, incidents, trash, jobs, and related recovery endpoints should be surfaced in the Web UI. They are currently present in backend/CLI/API code, but not every module uses the transaction wrapper and the Web UI does not expose all of these endpoints.

## Brand Commitments

- Name: Zervermanager.
- Binding visual direction: a professional, premium Linux desktop-inspired administration tool. Use Hyprland as inspiration, not imitation: a persistent desktop-style sidebar, organized navigation, a Waybar-inspired top navigation and status area, precise panel layouts, and smooth, restrained interactions. It should be recognizable as Zervermanager, not a desktop screenshot or game skin.
- Typography: JetBrainsMono Nerd Font is the primary typeface, self-hosted as WOFF2 files in `web_config/fonts/`, with readable fallbacks and a consistent hierarchy.
- Aesthetic: sophisticated dark interface; professional and understated; restrained accent colors; clean surfaces and precise borders; smooth, purposeful interactions. Existing `web_config` functionality includes the default flat-dark theme, optional glass alternate, Simple view, splash/loading assets, and tutorial video; preserve that functionality.
- Avoid: generic AI dashboard aesthetics, excessive gradients and glowing effects, unnecessary glassmorphism, excessive cards and rounded containers, game-themed styling, and Arknights: Endfield branding.
- Existing visual record: `DESIGN.md` holds the detailed design system; this PRODUCT.md records product truth and constraints, not visual recipes.
- License and attribution: preserve the GNU AGPL v3 additional terms in `LICENSE`.

## Evidence on Hand

- `README.md`: install flow, CLI command table, Web UI no-login warning, backups, test instructions, and links to docs.
- `docs/ARCHITECTURE.md`: module map and editing rules; `docs/FUNCTIONS.md`: function reference; `docs/WEB_API.md`: Web API path inventory.
- Backend source: `zervermanager.py` and `zm/` (30 Python files, including `auth.py`, `safety.py`, `webserver.py`, `webapi.py`, `terminal.py`, `netaccess.py`, and the feature modules).
- Frontend source and assets: `web_config/index.html`, `app.js`, `fx.js`, `makesite.js`, `motion.js`, `qr.js`, `term.js`, `style.css`; `web_config/fonts/` (JetBrainsMonoNerdFont Regular, Medium, Italic, Bold WOFF2); existing `loading1.jpg`, `loading2.jpg`, `loading3.jpg`, and `video.mp4`.
- Tests: `tests/run_tests.py`, `tests/test_helpers.py`, `tests/test_helpers_io.py`, `tests/test_modules.py`, `tests/test_optimizations.py`, `tests/test_performance.py`, `tests/test_startup.py`, `tests/test_frontend_safety.py`, and the Node.js `tests/frontend_safety.test.mjs` headless browser suite.
- `DESIGN.md`: existing design-system record.
- No user testimonials, benchmarks, pricing, press assets, user counts, or deployment claims exist in the repository; do not fabricate them.

## Product Principles

1. Keep deployment zero-install and dependency-light: copy the folder, run `sudo python3 zervermanager.py`, and avoid adding pip/npm build requirements.
2. Do real server work with honest output: use actual system commands and truthful loading, success, error, and state feedback; never simulate results.
3. Keep browser and CLI in parity: both are first-class interfaces and must retain the same operational capabilities and API/backend contracts.
4. Respect the trusted-LAN security reality: never present the unauthenticated admin shell as public-internet safe, and never claim unimplemented security.
5. Optimize for the operator's next action with predictable navigation, clear controls, and dense but readable information.
6. Preserve working behavior and integrations while refining the interface; do not migrate frameworks, add unnecessary dependencies, or replace real functionality with placeholders.

## Accessibility & Inclusion

No formal accessibility standard or conformance claim is established. Confirmed expectations from the source and tests: keyboard-first operation (command palette `Ctrl+K`, `?` shortcut help, `g` page sequences, `r` reload), accessible dialog semantics (`role`, `aria-modal`, labelled titles), focus trapping and focus restoration, Escape-to-close behavior, global shortcuts suppressed behind overlays and inside editable targets, reduced-motion preference support, ARIA labels on key controls, and layouts for desktop, tablet, and phone. The interface must remain approachable for less-experienced administrators while staying dense and precise enough for technical work.
