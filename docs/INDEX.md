# Zervermanager documentation index

This index supplements the documentation already linked from the project README. It separates operator guidance and implementation notes by subject rather than expanding the function reference into a second general manual.

> **Implementation baseline:** These documents were prepared from the public `main` branch as inspected on 2026-12-27. They describe the observed implementation, including limitations and incomplete behaviour. Re-check the code before treating them as a release contract.

## Existing documentation

| Document | Subject |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Python module layout and editing rules |
| [WEB_API.md](WEB_API.md) | Existing web API route inventory |
| [FUNCTIONS.md](FUNCTIONS.md) | Function and class reference |

## Additional documentation

| Document | Subject | Intended reader |
|---|---|---|
| [FIXES.md](FIXES.md) | Recent safety fixes and limitations | Maintainers |
| [PLAN.md](PLAN.md) | Build plan for the roadmap | Maintainers |
| [SECURITY_MODEL.md](SECURITY_MODEL.md) | Web access, authentication behaviour, transport and security limitations | Operators and maintainers |
| [BACKUPS.md](BACKUPS.md) | Backup types, contents, exclusions, scheduling and restore workflow | Server operators |
| [TRANSACTIONS_AND_RECOVERY.md](TRANSACTIONS_AND_RECOVERY.md) | Change transactions, snapshots, rollback, trash and safe mode | Operators and maintainers |
| [MONITORING_AND_INCIDENTS.md](MONITORING_AND_INCIDENTS.md) | Watchdog checks, incident records and auto-recovery behaviour | Server operators |
| [WEB_API_GUIDE.md](WEB_API_GUIDE.md) | API conventions, newer endpoints, request bodies and current limitations | Frontend and API developers |
| [WEB_TERMINAL.md](WEB_TERMINAL.md) | Browser terminal lifecycle, stream protocol and shared-session constraints | Operators and frontend developers |
| [DEVELOPMENT_WORKFLOW.md](DEVELOPMENT_WORKFLOW.md) | Module registration, safe changes, dry-run and testing workflow | Contributors |

## Guides

| Document | Subject |
|---|---|
| [INSTALL.md](INSTALL.md) | Install, update, file locations |
| [SSL_AND_MAIL.md](SSL_AND_MAIL.md) | Let's Encrypt, local certificates, DKIM |
| [DOCKER_AND_APPS.md](DOCKER_AND_APPS.md) | Apps, Minecraft, images |
| [STORAGE.md](STORAGE.md) | File shares, NFS, disks |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | Common failures |

## Plans

| Document | Subject |
|---|---|
| [plans/TODO.md](plans/TODO.md) | Todo list with finish dates |
| [plans/ROADMAP.md](plans/ROADMAP.md) | Near-term plan |
| [plans/LONG_TERM_ROADMAP.md](plans/LONG_TERM_ROADMAP.md) | Long-term plan |

## Recommended reading order

- **New operator:** `SECURITY_MODEL.md` → `BACKUPS.md` → `TRANSACTIONS_AND_RECOVERY.md` → `MONITORING_AND_INCIDENTS.md`.
- **Frontend/API contributor:** `SECURITY_MODEL.md` → `WEB_API.md` → `WEB_API_GUIDE.md` → `WEB_TERMINAL.md`.
- **Backend contributor:** `ARCHITECTURE.md` → `DEVELOPMENT_WORKFLOW.md` → `FUNCTIONS.md` → the relevant subject guide.

## Documentation rules

- Treat the source code as authoritative when a document and implementation disagree.
- Describe current behaviour separately from planned or recommended behaviour.
- Do not describe an endpoint as secure merely because an authentication helper exists; verify that the request handler actually invokes it.
- When adding or changing an API route, update both `WEB_API.md` and `WEB_API_GUIDE.md`.
- When changing persisted paths, backup coverage, transaction behaviour, or recovery rules, update the corresponding subject document.
- Keep examples safe to copy. Mark destructive commands and commands that overwrite live data clearly.
