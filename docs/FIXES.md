# Fixes: what was wrong and what changed

> **Baseline:** published `main` (`f75110c`), checked on 2027-01-01. A targeted pass, not a full audit.

**Correction:** an earlier version of this document said cross-site POST requests were not rejected. That was wrong. The original code already checked `Origin`. The duplicate check added by mistake has been removed.

| What was wrong | What happens now |
|---|---|
| Network requests were not validated before streaming | Invalid requests get `400` with a message the UI shows |
| Streamed actions shared `stdin`/`stdout` | One runs at a time; others wait |
| Failed `systemctl` and `ufw` commands reported success | Success follows the exit code |
| Names or ports starting with `-` became command options; zone names accepted `/` | Rejected |
| Invalid JSON dropped the connection; body size was unlimited | `400`; `413` above 10 MB (uploads 512 MB) |
| Predictable `/tmp` paths; no extracted-size limit | Private directories; 1 GB limit |
| Apps and backups panel crashed on an error reply | Shape is checked first |
| Toasts, upload text and several dialogs parsed values as HTML; app dialogs showed "undefined" | Shown as text; errors stay until dismissed |
| Form labels, tabs and service buttons lacked names or keyboard support; the Modify dialog could switch another page's tab | Wired up and scoped |
| The offline banner's Retry button did nothing and the banner was hidden on Help | Retry checks again and reports; banner shows on Help |
| Site and container values reached click handlers unescaped | Escaped |
| Network mixed read-only and risky actions | Two forms |
| Dim text, a password field and a tooltip had accessibility faults | Fixed; 80% page zoom removed |
| Fonts were not explicitly cached | Cached for a week |

## Test results

- Python: 166 tests, all pass.
- JavaScript: 31 pass, 7 fail. Sites, Docker, apps and backups, and Network interfaces have loading, error and retry states. See [PLAN.md](PLAN.md).

## Known limitations

- The web password is optional.
- No test covers the lock, the WordPress change or the zone-name check.
- `job_submit` also redirects output without the lock; nothing in `zm/` calls it.
- On phones, the layout is briefly too wide during page transitions.
- The Network change field accepts a typed interface name; the server checks it.
