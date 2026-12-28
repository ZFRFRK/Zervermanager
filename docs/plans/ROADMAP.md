# Zervermanager Roadmap

**Status:** Proposed roadmap based on the published `main` branch (README version 2.3.0).

**Project direction:** Make Zervermanager a dependable, self-hosted server-management tool for Debian and Ubuntu, with a consistent web UI and terminal interface. Prioritise safe administration and recoverability over adding features for their own sake. Keep the lightweight, no-`pip` installation approach as a product constraint.

This is a sequence of priorities, not a release-date promise. Complete the earlier priorities before moving to the later ones.

---

## 1. Security and operational reliability — highest priority

The existing project already has password hashing, backups, snapshots, safe mode, audit logging, dry-run support, and a transaction/rollback framework. The goal here is to make those protections apply consistently across the entire application.

### 1.1 Make web access secure by default

- [ ] Require an administrator password during initial setup before exposing the management interface, or keep the interface bound to `127.0.0.1` until one is configured.
- [ ] Make every API route pass through the same authentication and authorization checks. Do not assign an administrator identity to requests that have not authenticated.
- [ ] Consolidate the HTTP Basic authentication path and the older session/login code into one clearly documented authentication design.
- [ ] Consolidate request-forgery protection for browser actions: retain the existing Origin/Host check, define when a CSRF token is required, and reject missing or invalid protection where appropriate.
- [ ] Add a supported secure-access path: loopback behind a trusted HTTPS reverse proxy, or a clearly documented private VPN such as Tailscale. Never imply that plain HTTP is safe on an untrusted network.
- [ ] Revoke cached credentials and active sessions when the administrator password changes.
- [ ] Keep rate limiting bounded and predictable; return consistent error responses for rejected requests.
- [ ] Add upload size limits and validate ZIP contents before extracting uploaded site files.

**Completion criteria:** The web interface cannot be used without deliberate authentication or an explicitly configured local-only setup. Every state-changing API route is covered by automated authorization and CSRF tests.

### 1.2 Make server changes predictable and recoverable

- [ ] Audit every configuration-changing operation and route it through the existing transaction/safety system where appropriate.
- [ ] Standardise the sequence: preflight → snapshot → apply → validate → reload → verify → commit; roll back when a reversible step fails.
- [ ] Make interrupted operations visible after a crash or restart, with a safe recovery path.
- [ ] Ensure `--dry-run` never changes files, services, packages, or network settings.
- [ ] Add failure-injection tests for partial writes, invalid configurations, failed service reloads, and failed rollback.
- [ ] Standardise operation locking so two management actions cannot make conflicting changes at the same time.
- [ ] Make destructive actions explicit, with a clear impact summary and a second confirmation where recovery is not guaranteed.

**Completion criteria:** Important management operations either finish successfully or leave the server in a known, diagnosable state. Recovery behaviour is tested, not just documented.

---

## 2. Complete and polish the core management experience

Finish the most useful existing management workflows before expanding into unrelated feature areas.

### 2.1 Complete firewall management

- [ ] Add the firewall rules table already listed in the README roadmap.
- [ ] Show rule direction, action, protocol, port or range, source/destination, and enabled state.
- [ ] Support adding, editing, deleting, and reviewing rules.
- [ ] Validate rules before applying them and show the exact change that will be made.
- [ ] Protect the current administrative connection: warn about rules that could lock the administrator out and provide a recovery route.
- [ ] Keep firewall state consistent between the web UI and terminal menu.

### 2.2 Improve consistency across the interfaces

- [ ] Keep common actions and terminology consistent between the web UI and terminal menu.
- [ ] Give long-running operations clear progress, completion, and failure states.
- [ ] Improve validation and error messages so users know what failed and what to do next.
- [ ] Review destructive-action confirmations, keyboard navigation, accessibility, and mobile layouts.
- [ ] Clarify the browser terminal's current single shared PTY behaviour. Before supporting multiple administrators, isolate terminal sessions and enforce per-session authorization.
- [ ] Review the API paths and response formats for consistency; document stable API behaviour before encouraging third-party integrations.

### 2.3 Strengthen backups and maintenance workflows

- [ ] Clearly show what each backup includes and excludes, especially Docker application data and files stored in shares.
- [ ] Add a guided restore review: list contents, show affected services and paths, validate the archive, then require confirmation before applying it.
- [ ] Improve backup verification and report incomplete or failed backups clearly.
- [ ] Consider a configurable off-server backup destination after local backup and restore behaviour is reliable.

**Completion criteria:** The core server-management tasks can be completed from either interface with clear feedback, safe defaults, and predictable recovery behaviour.

---

## 3. Platform support and release maturity

Expand compatibility only after the existing supported platforms have repeatable tests and reliable installation/update behaviour.

### 3.1 Establish a dependable support matrix

- [ ] Make Debian 12 and Ubuntu Server 24.04 the primary release-validation targets.
- [ ] Add automated or repeatable install, upgrade, smoke, and uninstall tests for the primary targets.
- [ ] Test the currently listed less-tested versions: Debian 11/13 and Ubuntu Server 22.04/26.04.
- [ ] Publish exactly which features are supported on each OS version; do not imply equal support where testing differs.
- [ ] Keep desktop editions outside the supported scope unless there is a concrete reason to change that decision.

### 3.2 Improve installation and upgrades

- [ ] Make updates staged and recoverable so a failed copy or interrupted update cannot leave a partially replaced application.
- [ ] Back up the current application version before updating and provide a straightforward rollback path.
- [ ] Test fresh install, repeat install/update, upgrade from the previous release, and uninstall while preserving user data.
- [ ] Validate permissions and ownership of application files, configuration, secrets, logs, and backups.
- [ ] Publish release notes with compatibility changes, migrations, fixes, and known limitations.

### 3.3 Consider RHEL-family support

- [ ] Keep Rocky Linux and AlmaLinux support as a later milestone, as already indicated in the README.
- [ ] First separate distribution-specific package, firewall, network, and service configuration behind clear platform helpers.
- [ ] Add a tested compatibility layer for the target RHEL-family releases before advertising support.
- [ ] Verify install, update, core services, backups, and recovery on real test systems.

**Completion criteria:** Every advertised OS has a documented test level, and releases can be installed and upgraded without risking user data.

---

## Explicitly deferred

These are not immediate priorities. Revisit them only when the core single-administrator experience is secure and stable.

- Multi-user accounts, roles, and permissions. This requires isolated terminal sessions and a complete authorization model first.
- A plugin or third-party extension system.
- Large new service categories that substantially increase maintenance and testing costs.
- RHEL-family support before the platform compatibility work above is complete.

## Suggested development order

1. Secure-by-default web access and API authorization.
2. Automated tests for authentication, API permissions, CSRF, and dangerous operations.
3. Transaction/recovery coverage for all important configuration changes.
4. Firewall rules table and safe rule management.
5. Web/terminal consistency, backup clarity, and interface polish.
6. Installation/update reliability and an OS test matrix.
7. RHEL-family support, only after the compatibility layer is ready.

## Project constraints to preserve

- Keep the no-`pip` installation approach unless a future decision explicitly changes it.
- Keep Debian and Ubuntu as the primary supported platforms.
- Keep the tool focused on self-hosted server administration rather than turning it into a general hosting platform.
- Prefer safe, reversible, well-tested features over a larger feature count.
