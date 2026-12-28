# Monitoring and incident handling

Zervermanager includes a background watchdog for selected managed services and server conditions. This document describes the checks currently implemented in `zm/safety.py` and the way the Web UI starts the worker.

## 1. When the watchdog runs

`zm/netaccess.py:start_web_ui()` starts the watchdog when the Web UI starts and stops it when the Web UI exits through its normal Ctrl+C shutdown path.

The normal CLI menu path does not start this watchdog in the same way. Do not assume that the background checks are running merely because the package is installed; confirm that the Web UI process is active.

The worker is a daemon thread. It wakes periodically and schedules each check according to its own interval.

## 2. Implemented checks

The current check schedule is:

| Check | Interval | What it examines |
|---|---:|---|
| Service health | 10 seconds | Services registered as managed and expected to be active |
| Port conflicts | 60 seconds | Listening TCP ports compared with protected/registered ports |
| Config drift | 300 seconds | Managed configuration files changed outside Zervermanager |
| Disk pressure | 60 seconds | Available space on `/`, `/var` and `/etc` |
| Certificate expiry | 24 hours | HTTPS certificate expiry for registered vhosts |
| Log patterns | 60 seconds | Recent Nginx, Apache and mail error log tails |
| Front door | 120 seconds | Local HTTP probes for up to five registered vhosts |
| DNS health | 300 seconds | DNS probes for up to five registered zones |
| Mail health | 300 seconds | SMTP port 25 and IMAP port 143 reachability when Postfix is installed |
| Failed systemd units | 60 seconds | Output from `systemctl --failed` |

The checks rely on the desired-state registry in `/var/lib/zervermanager/state.json`. A service, virtual host or zone that has not been registered there may not be covered by the corresponding managed-state check.

## 3. Thresholds and automatic actions

### Disk pressure

The watchdog checks `/`, `/var` and `/etc`:

- 80% or more used: medium-severity warning incident.
- 90% or more used: high-severity incident recommending immediate space recovery.

These are watchdog thresholds, not a general disk-capacity guarantee. Filesystems not covered by the three checked paths are not represented by these checks.

### TLS certificate expiry

For registered vhosts, the watchdog probes HTTPS and reports:

- 30 days or fewer remaining: medium severity.
- 7 days or fewer remaining: high severity.

The probe uses the domain's reachable HTTPS endpoint. It is not a complete inventory of every certificate file on disk.

### Service auto-heal

When a registered service expected to be active is found stopped, the watchdog raises a high-severity incident and attempts a restart. A per-service circuit breaker limits attempts to three within a rolling hour. After the limit is reached, it raises a separate high-severity incident rather than continuing repeated restarts.

The current implementation should not be described as a full repair engine. A restart does not prove that the underlying problem is fixed, and the current auto-heal path does not provide a general rollback of the failed service's configuration.

## 4. Incidents

Incidents are created with fields such as:

- `id` — incident identifier.
- `severity` — for example `medium`, `high` or `critical`.
- `source` — stable condition/category identifier.
- `first_seen` and `last_seen` — timestamps.
- `count` — number of repeated observations merged into the open incident.
- `evidence` — observed condition or diagnostic text.
- `suggested_action` — optional operator guidance.
- `tx` — associated transaction ID when available.
- `status` — initially `open`.

An open incident with the same source and severity is updated rather than duplicated each time the same condition is detected. This updates its last-seen time and count.

### Acknowledge and snooze

The current API route handler maps both `.../ack` and `.../snooze` suffixes to the same `incident_ack()` function. That function changes the incident status to `ack`; the inspected implementation does not show a separate timed snooze schedule.

Do not document the current `/snooze` route as a fully implemented time-based snooze feature.

## 5. Persistence caveat

Incident events are appended to:

```text
/var/lib/zervermanager/incidents.jsonl
```

However, the current incident listing implementation reads from the process's in-memory incident dictionary. The inspected source does not reconstruct that dictionary from the JSON-lines file during startup. Therefore, do not assume that the Web UI's current incident list is a durable historical incident database across process restarts.

The append-only file can still be useful as local evidence. Preserve it when investigating an issue, and use system logs and service status as corroborating information.

## 6. Health endpoints

The API exposes two useful summary views:

- `GET /api/health` — overall `ok` flag, open incident count, high-severity count, safe-mode status, API version and backend version.
- `GET /api/status` — OS/version, managed service states, Docker installation state, uptime, CPU and RAM metrics, and incident counts.

See [WEB_API_GUIDE.md](WEB_API_GUIDE.md) for the response fields and API caveats.

## 7. Operational response procedure

When an incident appears:

1. Read the source, severity and evidence. Do not act on the title alone.
2. Confirm the current condition independently (`systemctl status`, service-specific config checks, disk usage, DNS lookup or TLS inspection as appropriate).
3. Check whether Zervermanager recently changed the affected configuration by reviewing the transaction journal and audit log.
4. If a service was restarted automatically, verify that it is stable and that its application-level function works.
5. Correct the underlying fault rather than repeatedly restarting a failing service.
6. Preserve the incident log and relevant service logs before clearing or acknowledging the condition.
7. Acknowledge the incident only after an operator has reviewed it. Acknowledgement is not remediation.

## 8. Monitoring limitations

- Checks are best-effort and suppress many individual exceptions so one failed probe does not terminate the watchdog thread.
- The watchdog covers only the explicitly implemented checks and registered desired-state entries.
- Some probes inspect a limited number of registered vhosts/zones.
- A service being `active` does not prove that the application is healthy.
- Auto-restart can restore availability temporarily while leaving the root cause unresolved.
- The current incident list is in-memory; the log file is not yet a fully reloaded incident database.
- External monitoring is still recommended for host reachability, network outages and alert delivery independent of the managed server.
