# Plan: roadmap and todo list

> **Status:** Agreed direction, 2027-01-01. Step 0 is partly done. Tick items in `TODO.md` only once tested.

## Step 0: one trustworthy baseline

- [x] Confirm the newest copy: published `main` (`f75110c`) matches the files supplied for review.
- [x] Port the reviewed fixes and remove the duplicate cross-site check.
- [x] Python tests pass with the repository's own helpers (166 tests).
- [ ] Resolve the 24 failing JavaScript tests:
  - Not built yet: loading, error and retry states (sites, Docker, features, interfaces, offline).
  - Layout and accessibility: phone overflow, clipped metric text, colour contrast.
  - Decided: keep the trivia ticker, show the offline banner on Help, cards stay non-buttons.

These groups come mostly from test names; check each test before acting on it.

## Design direction

Audience: one administrator. Job: see the server's state and change it safely. Keep the Hyprland theme and JetBrains Mono.

| Role | Colour |
|---|---|
| Background | `#090b10` |
| Text | `#e8edf5` |
| Focus and primary action | `#33a6ff` |
| Healthy | `#8bd49c` |
| Needs attention | `#f2c879` |
| Failed or destructive | `#f07885` |

Every risky change (firewall, network, restore, delete) opens a **review tile** beside the form, with a focused border. It shows the exact change, the risk and a confirm button. On phones it is a bottom sheet.

Use plain headings, status colours only for status, and motion only after an action.

## Build order

| Phase | Server | Screens | Done when |
|---|---|---|---|
| 1. Secure access | One login design, sessions, CSRF tokens; password at install, otherwise local-only | Setup, login, logout, expiry | No change without logging in |
| 2. Tests | Permission, CSRF, dangerous actions | Finish step 0 | Suites pass |
| 3. Recovery | One operation lock, snapshot, rollback | Review tile, progress, interrupted jobs | Failures leave a known state |
| 4. Firewall | Read and validate rules, auto-revert | Rules table, add and edit | No silent lockout |
| 5. Polish | Backup manifests and verification | Backup contents, restore review, phone menu | Web and terminal match |
| 6. Releases | Staged updates, rollback, Debian 12 and Ubuntu 24.04 tests | Version and update status | Repeatable upgrades |
| 7. RHEL family | Platform adapter | Unavailable features | Tested on real systems |

## Notes

- By default the web UI listens on all interfaces with login off.
- UFW has no in-place edit or per-rule disable: edit means delete and reinsert. Drop the "enabled" column unless the app stores disabled rules.
- Fold `_STREAM_LOCK` into the existing `operation_lock`.
- Long-term stages wait until phase 6, except the shared operation layer, which can start in phase 3.
