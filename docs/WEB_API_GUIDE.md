# Web API guide

This document expands the route inventory in [WEB_API.md](WEB_API.md). It records the observable request and response conventions for the API handlers currently implemented in `zm/webserver.py`, `zm/webapi.py` and `zm/terminal.py`.

> **Security warning:** the current API is not protected by per-user sessions or role-based authorization. See [SECURITY_MODEL.md](SECURITY_MODEL.md) before using or extending it.

## 1. Base URL and request format

The Web UI defaults to:

```text
http://SERVER_ADDRESS:8090
```

The actual port and listener address are printed at startup. The default port may change if it is occupied, and `ZM_PORT` can set another preferred port.

The newer API helpers use JSON request bodies and JSON responses. A request body is read using `Content-Length`; a missing body is treated as an empty object by the helper.

Example:

```http
POST /api/snapshots HTTP/1.1
Content-Type: application/json

{"label":"before DNS change"}
```

Most responses use `application/json`. The older GET handler writes JSON directly and includes an `X-ZM-API-Version` header. The newer `_web_json()` helper sets `Content-Type` and `Content-Length` but does not add that version header. Do not assume every endpoint has identical headers or a single common response envelope.

## 2. Request gate and error behaviour

All requests pass through `WebUIHandler.parse_request()` before static content or API routing. That function calls the optional HTTP Basic Auth checker.

- No configured administrator hash: request passes without credentials.
- Configured administrator hash: a valid Basic Auth header for `admin` is required.
- Failed password attempts are rate-limited by client IP.

The API then creates a synthetic `web` administrator context. The session login/logout helper functions are not the active authorization boundary for API routes. POST requests also receive an Origin/Host comparison, but the current handler does not enforce a per-session CSRF token.

Some notable responses:

| Status | Meaning |
|---:|---|
| `200` | Request handled; inspect the JSON body for operation success |
| `400` | Invalid or expired plan ID, or invalid input where explicitly checked |
| `401` | HTTP Basic Auth required or failed |
| `403` | Origin/Host check rejected the request |
| `429` | Too many failed Basic Auth attempts from the client IP |
| `503` | A POST route is blocked by active safe mode |

Not every handler uses the same error structure. Some failures return `{"ok": false}`, some return an `error` field, and older handlers may use `send_error()`.

## 3. Status and discovery endpoints

### `GET /api/status`

Returns the dashboard status object. Current fields include OS name, service status entries, Docker installed state, application version, API version, safe-mode state, incident counts, uptime, CPU and RAM information.

### `GET /api/health`

Returns a compact health summary:

```json
{
  "ok": true,
  "open_incidents": 0,
  "high_severity": 0,
  "safe_mode": false,
  "api_version": "2.0.0",
  "backend_version": "2.3.0"
}
```

Values above are an example shape, not a promise that a server has no incidents.

### `GET /api/access`

Returns the current access-host scan result used by the connection display. The connect-from-phone experience is explicitly marked work in progress in `zm/netaccess.py`; do not treat the response as proof that a particular phone can route to the host.

### `GET /api/features`

Returns the feature-state object supplied by `webfeatures.state()`.

### `GET /api/sites`

Returns the site inventory assembled from Apache and Nginx available-site configuration files and Zervermanager site metadata. Each entry may include `domain`, `server`, `type`, `docroot`, `container_name`, `host_port` and `enabled`.

### `GET /api/docker_containers`

Returns a list of Docker containers in the shape `{name, image, status}` when Docker is installed. Otherwise the response is an empty list.

### DNS and mail information

- `GET /api/manage/dns?action=list` — lists zones parsed from BIND's `named.conf.local`, with `domain` and `type` fields.
- `GET /api/manage/mail?action=info` — returns mail installation state, mail domain and users.
- `GET /api/manage/mail?action=list` — returns the mail-user list.

## 4. Snapshots and changes

### `GET /api/snapshots`

Returns the snapshot manifest list, newest first.

### `POST /api/snapshots`

Request:

```json
{"label":"before changing mail configuration"}
```

Response:

```json
{"id":"snap_..."}
```

### `GET /api/snapshots/{snapshot_id}/diff`

Returns a JSON object with a `diff` string containing a unified diff between the snapshot files and the current files.

### `POST /api/snapshots/{snapshot_id}/restore`

Optional request fields:

```json
{
  "dry_run": true,
  "only": ["/etc/nginx"]
}
```

The response has an `ok` boolean. `dry_run` requests a preview. `only` limits the restore to paths beginning with one of the supplied prefixes.

A snapshot is a selected configuration archive, not a full server backup. Review [TRANSACTIONS_AND_RECOVERY.md](TRANSACTIONS_AND_RECOVERY.md) before using restore.

### `GET /api/changes`

Returns up to the 20 newest transaction manifests that can be read from the transaction journal. The current handler also handles this path when reached through POST; clients should use GET for retrieval.

## 5. Incidents and trash

### `GET /api/incidents`

Returns the currently available in-memory incident list.

### `/api/incidents/{incident_id}/ack` and `/api/incidents/{incident_id}/snooze`

Both suffixes currently call the same incident acknowledgement function. They do not implement distinct acknowledgement and timed-snooze semantics.

### `GET /api/trash`

Returns the available trash archive metadata list.

### `POST /api/trash/{trash_id}/restore`

Attempts to extract the matching `archive.tar.gz` back to `/` while preserving directory symlinks. Use this only after reviewing the archive and understanding which paths it will replace.

## 6. Jobs

The newer API has handlers for:

- `/api/jobs/{job_id}` — job state.
- `/api/jobs/{job_id}/log?from=BYTE_OFFSET` — log text from a byte offset, plus the next offset.

The current job registry is in memory. A process restart does not provide a durable job-history service.

## 7. Plan and apply endpoints: current limitation

### `POST /api/plan`

The handler accepts fields including `action`, `data`, `tier` and `impact`, then creates a plan ID with a 120-second lifetime.

### `POST /api/apply`

The handler consumes a plan ID once and returns the stored plan data. The current implementation explicitly states that actual execution is handled by existing operation handlers after confirmation; this endpoint itself does not perform the requested system change.

Do not build a client that assumes `/api/apply` currently executes arbitrary planned operations.

## 8. Doctor endpoint: current limitation

The route shape is:

```text
/api/doctor/{subsystem}/check
/api/doctor/{subsystem}/repair
```

Both branches currently call `auth.validate_subsystem(subsystem)` and return `{ok, msg}`. The `repair` branch does not invoke a distinct repair operation in the inspected implementation. Treat it as a validation response until the backend is changed.

## 9. Password reset endpoint

`POST /api/auth/reset` accepts:

```json
{"password":"a-new-password"}
```

The endpoint rejects values shorter than eight characters and calls `auth.auth_reset()` for the administrator password hash. Access is subject to the outer request gate described above. Because the default configuration has no stored hash, an unconfigured panel allows this endpoint to be reached without prior authentication; configure network restrictions before first use.

## 10. Legacy management routes

The existing route inventory in `WEB_API.md` covers the older site, DNS, mail, MariaDB, network, firewall, service, Docker, install/uninstall, upload and terminal route families.

Those handlers are not all implemented through the newer `webapi.py` helper. Some stream interactive CLI output and accept feature-specific request payloads. Check the matching branch in `zm/webserver.py` before calling them; do not assume that every POST body follows the same schema.

## 11. API versioning

`zm/safety.py` currently defines `API_VERSION = "2.0.0"`. The backend's application version is separate (`constants.SCRIPT_VERSION`, shown as `2.3.0` in the inspected README). Increment the API version when the API surface changes incompatibly, and keep `WEB_API.md` and this guide in sync with the route handlers.

## 12. Related files

- `docs/WEB_API.md` — concise route inventory.
- `zm/webserver.py` — older and newer request routing.
- `zm/webapi.py` — JSON helpers and newer API endpoints.
- `zm/auth.py` — auth helpers, password hashing, plan IDs and validators.
- `zm/terminal.py` — browser terminal endpoints.
- `zm/safety.py` — API version, snapshots, incidents, jobs and recovery behaviour.
