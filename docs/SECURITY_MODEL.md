# Security model and access boundaries

This document describes the current web access and security behaviour visible in `main`. It is not a security certification or a claim that the web panel is safe to expose to the public internet.

## 1. Privilege model

Zervermanager is designed to manage system services and configuration files. The normal launch path requires root privileges (`sudo`), and the browser terminal starts a shell inside the Zervermanager process. On a typical installation, that shell therefore has root-level authority.

Treat access to the web interface as administrative access to the server. A person who can use the panel can potentially change services, networking, websites, DNS, mail, databases, Docker resources and files through the terminal.

## 2. Network binding

The web interface uses port `8090` by default and binds to `0.0.0.0` unless a different address is supplied with `--listen`. Binding to `0.0.0.0` makes the service listen on all IPv4 interfaces available to the host; it does not mean the service is automatically safe to reach from the internet.

Examples:

```bash
# Default listener: all IPv4 interfaces
sudo python3 zervermanager.py

# Restrict the listener to the local machine
sudo python3 zervermanager.py --listen 127.0.0.1
```

`ZM_PORT` can select a preferred port. If that port is unavailable, the program may select another free port in the configured search range. Check the startup output rather than assuming that the UI is still using `8090`.

## 3. Actual web authentication behaviour

There are two different authentication mechanisms in the source. They must not be confused.

### 3.1 HTTP Basic Auth is the active outer request gate

`WebUIHandler.parse_request()` calls `webauth.check()` before handling the request, including requests for static web files and `/api/` routes.

The current behaviour is:

1. Zervermanager reads the administrator password hash from `/etc/zervermanager/auth.json`.
2. **If no hash is present, `webauth.check()` returns success.** The panel is therefore open without a password by default.
3. If a hash exists, the request must provide HTTP Basic credentials for the `admin` user.
4. Password verification uses the scrypt helper in `zm/auth.py`.
5. Failed Basic Auth attempts are rate-limited by client IP: 10 failures in a five-minute window produce a `429` response.

Set the web password from the server terminal:

```bash
sudo zervermanager passwd
```

The README also documents the equivalent Python invocation. Keep the password long and unique. Do not use `passwd --remove` on a network-accessible instance.

### 3.2 The session and role helpers are not the active API authorization boundary

`zm/auth.py` contains session storage, CSRF token helpers and decorators such as `web_require_auth()` and `web_require_csrf()`. However, the current `WebUIHandler` request flow does not apply those decorators to its API handler methods.

Instead, the API request handlers assign a synthetic context equivalent to:

```python
{"actor": "web", "role": "admin", "csrf": ""}
```

The `/api/session` response also reports the synthetic `web` administrator. The legacy login helper in `zm/webapi.py` describes login as disabled and returns a guest administrator result.

Consequences:

- The current web UI is not a multi-user session-based system.
- The `role` value is not evidence of enforced role-based access control.
- The session and CSRF helpers should not be assumed to protect API endpoints unless the request handlers are changed to invoke them.
- The HTTP Basic password is a shared outer gate, not an individual user identity system.

### 3.3 CSRF and origin checks

The POST handler checks the `Origin` header against the request `Host`. A mismatched origin is rejected. This is useful defence-in-depth, but it is not equivalent to verifying a per-session CSRF token. The current request flow does not enforce the `X-ZM-CSRF` header through `web_require_csrf()`.

Do not document the existing origin check as complete CSRF protection.

## 4. Transport encryption

The built-in web server uses plain HTTP. HTTP Basic credentials are Base64-encoded, not encrypted. Anyone able to observe the network traffic can recover the credentials and request contents.

Use one of these restricted access patterns:

- Bind to `127.0.0.1` and access it through an SSH tunnel.
- Keep the service on a private LAN or private overlay network such as a properly secured Tailscale network.
- Put a properly configured HTTPS reverse proxy in front of a loopback-bound instance.

Do not forward the Zervermanager port directly from the public internet. Do not treat a configured Basic Auth password as a substitute for HTTPS or network restrictions.

The README notes that Tailscale is optional. The source currently labels the connect-from-phone experience as work in progress, so do not rely on that UI helper as proof that a phone can reach the panel.

## 5. Audit logging and local state

The source defines these security-related paths:

| Path | Purpose |
|---|---|
| `/etc/zervermanager/auth.json` | Stored administrator password hash and auth configuration; written with mode `0600` |
| `/var/log/zervermanager/audit.jsonl` | JSON-lines audit log |
| `/var/lib/zervermanager/` | Application state root, normally created with restrictive directory permissions |
| `/var/lib/zervermanager/lock/` | Instance and operation lock files |

Audit entries may include actor, source, action, resource, transaction and snapshot identifiers, result, duration, validators and probes. The redactor masks some common password/secret/token assignment patterns.

The audit writer deliberately suppresses write errors so an audit failure does not crash the application. This means the audit file is useful operational evidence, but it is not a tamper-proof security ledger and should not be the only record relied on during an incident.

## 6. Current limitations to keep visible

The following are implementation facts, not intended security guarantees:

- No password hash means no web password prompt.
- The web server binds to all IPv4 interfaces by default.
- The built-in server uses HTTP rather than HTTPS.
- API handlers construct a synthetic administrator context after the outer request gate.
- Session and CSRF helper functions exist but are not the active API enforcement path.
- The browser terminal is one shared PTY session for all connected web clients, not one shell per user.
- The audit log is best-effort and locally writable by the privileged process.

## 7. Operator checklist

Before using the web panel on a real server:

- [ ] Set a strong administrator password with `sudo zervermanager passwd`.
- [ ] Do not expose port `8090` directly to the public internet.
- [ ] Prefer a loopback listener plus SSH tunnel or a private overlay network.
- [ ] Use HTTPS when browser traffic crosses an untrusted network.
- [ ] Limit who can reach the host and its management port at the firewall.
- [ ] Keep independent backups before risky maintenance.
- [ ] Review the current authentication implementation before adding users, roles or external API clients.

## 8. Related source files

- `zm/webauth.py` — optional HTTP Basic Auth check.
- `zm/auth.py` — password hashing, sessions, CSRF helpers, locks and audit logging.
- `zm/webserver.py` — request gate and API request flow.
- `zm/webapi.py` — newer API helpers and legacy auth helper.
- `zm/netaccess.py` — listener address, port selection and web UI startup.
- `zm/terminal.py` — shared browser terminal PTY.

## Terms agreement

The program asks for `I AGREE` before any command runs and exits otherwise. The record is `/etc/zervermanager/terms_accepted.json` and holds a fingerprint of the text, so editing `zm/terms.py` asks everyone again. `zervermanager terms` shows the text without agreeing.

Exceptions: `version` and `terms` need no agreement. The backup and health timers run without a prompt if someone agreed before. The web UI does not ask separately; it can only be started by someone who has agreed.
