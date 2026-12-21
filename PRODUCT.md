# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Primary: a solo self-hoster running a personal, home, or small-office Debian server on a trusted LAN. They want to configure and monitor the box from a browser instead of memorizing CLI commands, often from a laptop or phone on the same network.

The interface must also stay approachable for people who are not experienced system administrators, while remaining dense and precise enough for technical work.

## Product Purpose

Zervermanager is a server management application for Debian: sites, DNS, mail, databases, Docker, system services, networking, and a real terminal in one interface. It exists so a single person can stand up and operate a server without assembling a panel stack or living in the shell.

Success means the operator can complete real server work end-to-end from the browser, see honest output at every step, and still fall back to a classic CLI menu for the same tasks.

## Positioning

One Python file, zero installs, no `pip` dependencies: clone the repo, run it with `sudo`, and open a browser. Neighboring panels require an installer, a package ecosystem, or a container; Zervermanager's deployment story is the differentiator.

## Operating Context

- Target OS: Debian 12 (Bookworm); Debian 11/13, Ubuntu, and Raspberry Pi OS are best-effort.
- Runs as the invoking user, usually root, and serves the UI on port 8090.
- `web_config/` ships next to the script and is the entire frontend (plain HTML, CSS, JS).
- Used over a trusted LAN; no login screen today. Tailscale is optional and asked about at startup.
- A classic CLI menu offers the same capabilities for operators who prefer typing.
- Development verification: `python3 -m py_compile zervermanager.py` and `python3 tests/run_tests.py`.

## Capabilities and Constraints

Confirmed capabilities: dashboard (uptime, RAM, CPU, service states); site create/manage (LAMP, LEMP, static, reverse proxy, WordPress, Docker-backed); SSL via self-signed certs or Let's Encrypt/certbot; BIND9 forward and reverse DNS zones with MX records; mail (Postfix, Dovecot, Roundcube, mail users); MariaDB create/drop, users, grants, backup/restore; package and service management, UFW, systemd; network view/change; Docker containers and one-click apps; browser terminal with colors, scrollback, history, paste, `^C`, clear, restart, and window-driven resize; phpMyAdmin, FTP, Samba extras; two themes, `g`-prefixed keyboard shortcuts, command palette, responsive layout.

Durable constraints:

- `zervermanager.py` stays a single self-contained Python file using the standard library plus system tools; no `pip` installs.
- `web_config/` stays framework-free HTML/CSS/JS with no build step.
- CLI menu parity: features remain usable from the classic menu, not only the web UI.
- Existing backend communication, integrations, and application logic are preserved; no invented features or placeholder replacements.
- No authentication gate is present; a login gate is a roadmap item, not a current requirement.
- Arch, RHEL, and Alpine are explicitly unsupported.

Undecided: broader Ubuntu support, a firewall rules table, and a `--version` flag remain roadmap items.

## Brand Commitments

- Name: Zervermanager.
- Binding aesthetic brief: a Hyprland-inspired Linux desktop environment adapted into a server manager, recognizable without copying Hyprland or looking like a desktop screenshot.
- Typography: JetBrainsMono Nerd Font as the primary identity, with suitable fallbacks and tabular numbers for metrics.
- Palette: cohesive dark interface, neutral surfaces, restrained accents, clear semantic colors; avoid gradients, glow, and decorative color.
- Feel: professional, premium developer tool with the information density of infrastructure monitoring software; not a generic SaaS dashboard and not a visual mockup.
- Explicit anti-references: card-everything layouts, glassmorphism, oversized headings, excessive rounding/shadows, emoji as icons, mixed icon styles, decorative animation.
- License: AGPL v3 with additional restrictive terms (no commercial use without written permission, mandatory attribution).

## Evidence on Hand

- `README.md`: feature table, quick start, terminal behavior, OS support, CLI reference, roadmap.
- `web_config/index.html`, `app.js`, `fx.js`, `motion.js`, `makesite.js`, `qr.js`, `term.js`, `style.css`: the working frontend.
- `web_config/loading1.jpg`, `loading2.jpg`, `loading3.jpg`, `video.mp4`: existing brand/loading assets.
- `tests/run_tests.py`, `tests/test_helpers.py`: verification harness.
- No user testimonials, benchmarks, pricing, or press assets exist; do not fabricate them.

## Product Principles

1. Deploy by cloning and running — every change must preserve the one-file, zero-install promise.
2. Show real work honestly: live command output, truthful loading/success/error states, and no simulated results.
3. Keep the browser and the CLI in parity; the UI is an addition, never a replacement for existing capability.
4. Optimize for the operator's next action: predictable navigation, clear controls, and dense but readable information.
5. Preserve working behavior; refine the interface without breaking backend contracts or inventing features.

## Accessibility & Inclusion

No formal standard is established. The interface must remain usable by less-experienced administrators, work across desktop, tablet, and phone, and retain keyboard navigation (shortcuts, command palette) as a first-class path.
