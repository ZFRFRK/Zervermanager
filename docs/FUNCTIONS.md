# Function reference

Full notes for each documented function and class, by module.

## zm/apache_sites.py

### `pick_sites`

```text
Show numbered list of Apache sites. Returns list of selected domains.
type_filter: None = all, 'lamp' = LAMP only, 'static' = static only
```

### `pick_zones`

```text
Show numbered list of BIND9 zones. Returns list of selected zone names.
```

### `pick_zones_forward`

```text
Numbered picker — forward zones only (no in-addr.arpa).
```

### `get_zone_file`

```text
Return the zone file path for a domain from named.conf.local.
```

### `update_serial`

```text
Increment the serial number in a zone file content string.
```

### `copy_existing_site_files`

```text
Copy contents from source directory to destination.
If clear_dest is True, deletes existing files in destination before copying.
Returns True on success, False on failure.
```

### `ask_for_custom_site_files`

```text
Ask user if they want to copy existing site files.
Returns True if custom files were copied or if files already exist in docroot, False otherwise.
```

### `modify_full_site`

```text
Edit an existing full-site Apache vhost interactively, including domain rename.
```

### `modify_lamp_site`

```text
Edit an existing LAMP site's vhost and optionally DB credentials.
```

## zm/auth.py

### `_ensure_zm_dirs`

```text
Create all runtime directories with strict permissions.
```

### `_load_auth_config`

```text
Load auth.json, return {} if missing or corrupt.
```

### `_hash_password`

```text
Hash a password with scrypt via stdlib hashlib.
```

### `auth_init`

```text
Initialise auth config with a single admin account.
```

### `auth_reset`

```text
CLI: reset the admin password.
```

### `auth_login`

```text
Attempt login. Returns (success, session_id_or_error).
```

### `auth_session`

```text
Return session dict if valid, else None.
```

### `web_require_auth`

```text
Decorator for WebUIHandler methods: enforce session + CSRF for mutating routes.
```

### `web_require_csrf`

```text
Decorator: additionally enforce the X-ZM-CSRF header on POST routes.
```

### `acquire_instance_lock`

```text
Try to acquire the instance-level flock. Returns False if another instance is running.
```

### `operation_lock`

```text
Context manager: hold the operation flock for the duration of a mutation.
Raises RuntimeError(409) if another mutation is already running.
```

### `audit`

```text
Append one JSON line to the audit log.
```

### `_check_protected_account`

```text
Raise ValueError if username is a protected system account.
```

### `plan_create`

```text
Register a pending plan and return a one-time plan_id.
```

### `plan_consume`

```text
Mark a plan as used and return it, or None if invalid/expired/already used.
```

### `validate_domain_input`

```text
Validate and normalise a domain name. Returns lowercased domain or raises ValueError.
```

### `_run_validator`

```text
Run an external validator command; return ValidatorResult.
```

### `run_preflights`

```text
Run a list of preflight checks; return list of failures (empty = all good).
```

## zm/backups.py

### `list_backups`

```text
Names of completed backups, newest first.
```

### `run_backup`

```text
Archive sites, configs and databases, then prune old backups.
```

### `backup_units`

```text
Return (service, timer) unit text. Raises ValueError on bad input.
```

## zm/cli.py

### `entry`

```text
Run main() with friendly handling of Ctrl+C and crashes.
```

## zm/core.py

### `detect_server_ip`

```text
Return the primary non‑loopback IPv4 address of the server, or None.
Uses a UDP socket to an external address to discover the outbound interface.
```

### `backup_config`

```text
Creates a timestamped .bak copy of a config file before it is overwritten.
Does nothing if the file does not exist yet (new file creation).
Respects DRY_RUN mode.
```

### `prompt_confirm`

```text
Ask a yes/no question via input() and return True/False.
```

### `menu_header`

```text
Print a standardized bold menu header with a separator.
```

### `menu_separator`

```text
Print a separator line matching the current menu width.
```

### `run`

```text
Silent subprocess wrapper.  In --dry-run mode prints the command instead.
```

### `run_live`

```text
Run a command and stream its output in real time.
Returns (returncode, stderr_string).
Only shows meaningful lines — filters apt/dpkg noise.
In --dry-run mode prints the command and returns success immediately.
```

### `service_statuses`

```text
Map each unit to "running"/"stopped" using a single systemctl call.
```

### `write_file`

```text
Write a text file, or only say so in dry-run mode.
```

### `is_installed`

```text
True only if fully installed (removed-but-configured doesn't count).
```

## zm/mail.py

### `apache_on_backend_port`

```text
True once Apache has been moved to 8080 (so nginx owns port 80).
```

### `_nginx_default_server_file`

```text
Config file holding nginx's catch-all (default_server) block, or None.
```

### `expose_phpmyadmin_via_nginx`

```text
Make http://<ip>/phpmyadmin work when nginx owns :80 and Apache sits on :8080.
Returns True if phpMyAdmin is reachable on port 80.
```

### `unexpose_phpmyadmin_nginx`

```text
Undo expose_phpmyadmin_via_nginx() (include line first, then the snippet).
```

### `_remove_webmail_vhosts`

```text
Remove the nginx front door + Apache vhost that setup_mail_server() created.
```

### `ensure_mail_dns`

```text
Make sure `domain` can receive mail: an A record for the mail host and an MX record
pointing at it. Creates the forward/reverse zones when missing; if the zone already
exists, edits the file named.conf.local actually points to and never duplicates a
record. Returns (forward_zone_file, reverse_zone_file).
```

### `setup_mail_server`

```text
Installs and configures Postfix, Dovecot, Roundcube (+ nginx front door and DNS/MX).

Deferred service reloads are applied no matter how the install ends: it used to
`return` early (e.g. when Dovecot failed to restart) and silently skip them.
```

### `configure_postfix_domain`

```text
Tell Postfix that `domain` is a LOCAL domain.

If it isn't in mydestination, mail to user@domain is treated as remote: Postfix looks the
domain up in DNS (using the system resolver, which usually isn't this server's BIND) or
bounces it with "mail for <domain> loops back to myself". That is exactly what happens when
Postfix was installed earlier under a different name — debconf preseeding is then ignored.
```

### `_roundcube_db`

```text
Which database Roundcube uses, from Debian's dbconfig file (default: the sqlite file).
```

### `_rc_identities`

```text
Count (fix=False) or repair (fix=True) Roundcube identities that carry the IMAP host
(127.0.0.1 / localhost) instead of the mail domain. Returns the number of rows.
```

### `fix_roundcube_identities`

```text
Roundcube stores each user's From address the first time they log in. Anything created
while mail_domain was unset is stored as user@127.0.0.1 — repair those.
```

### `check_mail_services`

```text
Quick sanity checks so a broken mail setup is reported at install time, not at first send.
```

### `write_roundcube_settings`

```text
Point Roundcube at the local Postfix/Dovecot and give it the mail domain.
```

### `restart_mail_services`

```text
Restart Postfix + Dovecot. If Dovecot rejects the optional full-address-login line,
retry without it, so that line can never leave Dovecot (and therefore webmail) down.
```

### `diagnose_mail`

```text
Check every link of the chain  webmail → SMTP → Postfix → mailbox  and say what is wrong.
Read-only: it opens an SMTP conversation but never sends a message. Returns #problems.
```

### `repair_mail`

```text
Re-apply every mail setting WITHOUT reinstalling packages: Postfix local domain, Dovecot,
Roundcube SMTP/mail_domain and stored sender addresses — then run the check.
```

### `get_mail_domain`

```text
The primary mail domain written by the installer (/etc/mailname), or '' if none.
```

### `create_mail_user`

```text
Create a mail account: a system user in the 'mailuser' group, with a Maildir.

Non-interactive on purpose. add_mail_user() runs the interactive `passwd`, which needs a
terminal and so silently never set the password when called from the web UI.
```

### `delete_mail_user_account`

```text
Delete a mail account. Only members of the 'mailuser' group can be removed this way, so the
web API can never be used to delete a real system account (root, your admin user, ...).
```

## zm/mariadb.py

### `ensure_mariadb`

```text
Install MariaDB if missing and ensure it is running.
```

## zm/menus.py

### `show_loading_screen`

```text
Show initialization screen, verify OS compatibility, and prompt for missing packages.
```

### `ensure_ufw`

```text
Ensure UFW is installed.
```

### `get_os_version`

```text
Return the pretty OS name from /etc/os-release.
```

### `show_help`

```text
Print a concise reference for every top-level menu item.
```

### `display_main_menu`

```text
Render the dashboard and menu; return the choice with shortcuts resolved.
```

### `_shutdown`

```text
Centralised graceful shutdown — add cleanup tasks here as needed.
```

## zm/metrics.py

### `get_system_uptime`

```text
Return system uptime in seconds, formatted duration string, and boot timestamp.
```

### `get_ram_usage`

```text
Return RAM usage: percent, used_gb, total_gb, free_gb, formatted string.
```

### `get_cpu_usage`

```text
Return CPU usage: percent, cores count, load average, and load string.
```

## zm/netaccess.py

### `_WebServer`

```text
Multi-threaded TCP server. SO_REUSEPORT intentionally removed (Phase 0):
a stale instance must not silently share the port with a new one.
```

### `_find_free_port`

```text
Return *preferred* if available, else the next free port up to preferred+max_tries.
Ports reserved for Apache are never returned.
```

### `_port_owner`

```text
(name, pid) of every process listening on *port* — via ss, else lsof.
ss -p only shows other users' processes as root, which is how this app runs.
Returns [] when nothing listens or the platform has neither tool.
```

### `_kill_port_owners`

```text
SIGTERM the listeners, escalate to SIGKILL, then verify the port is free.
```

### `_warn_if_apache_port_blocked`

```text
Apache is configured to Listen on 8080. If some other process already owns that
port, Apache fails with "(98)Address already in use" — say so, and say who it is.
```

### `_ensure_ufw_allows_port`

```text
If UFW is active, make sure the Web UI port is open. Without this a LAN
phone gets ERR_CONNECTION_REFUSED even though the server bound 0.0.0.0 —
the firewall answers before the listener ever sees the packet. Also covers
the fallback-port case: 8090 may be allowed while a busy-8090 run moves to
8091, which nothing else ever opens.
```

### `_iter_iface_ipv4s`

```text
Yield (iface_name, 'a.b.c.d') for every IPv4 address of this machine.
Order tried: SIOCGIFCONF ioctl (Linux, stdlib fcntl) -> `ip` -> `ipconfig`
(Windows dev boxes) -> the single default-route address.
```

### `_classify_addr`

```text
Return an access kind for (interface, ip), or None to hide it.
```

### `_tailscale_magic_dns`

```text
The MagicDNS name (host.tailnet.ts.net), if the tailscale CLI is around.
```

### `enumerate_access_hosts`

```text
Every way a phone could currently reach the Web UI.
```

### `_ascii_qr`

```text
QR as terminal text, half-block rendered with explicit ANSI colours —
light modules get a white background and dark modules a black one, so the
symbol is true dark-on-light on every terminal theme and phone cameras
always decode it. No external dependencies.
```

### `_print_phone_access`

```text
Console 'connect from your phone' block, with two scannable QRs:
one for the LAN address, one for the tailnet (works from anywhere).
```

### `_tailscale_self_info`

```text
(tailnet_ipv4, magic_dns) of this node, from `tailscale status --json`.
```

### `_tailscale_auth_qr`

```text
Show the tailscale login URL as text + scannable QR, so the approval
can be done straight from a phone camera at the console.
```

### `_offer_tailscale_setup`

```text
WIP-PHONE-ACCESS: when the user picks the Web UI, offer to install
Tailscale (official install script) and connect the node, so the UI is
reachable from anywhere via the tailnet — not just on the LAN.
```

## zm/network.py

### `_parse_interfaces`

```text
Return list of dicts: {name, method, options{}}.
```

### `_replace_iface_block`

```text
Replace the auto + iface block for iface_name with new_block.
```

### `_pick_interface`

```text
Numbered picker; returns selected interface dict or None.
```

### `set_interface_static`

```text
Interactively set (or update) an interface to a static IP.
```

### `set_interface_dhcp`

```text
Switch an interface to DHCP.
```

### `restore_interfaces_backup`

```text
Restore /etc/network/interfaces from the .bak file.
```

## zm/nginx.py

### `ensure_nginx`

```text
Check Nginx is installed; auto-install if missing. Also ensures directories exist.
```

### `detect_webserver_php_socket`

```text
Probe /run/php/ for active php-fpm sockets.
```

### `find_php_fpm_socket`

```text
Locate the PHP-FPM unix socket, falling back to TCP.
```

### `get_php_version`

```text
Return the installed PHP MAJOR.MINOR version string (e.g. '8.5'), or None.
Used by build_php_packages() to construct versioned package names on Ubuntu.
```

### `build_php_packages`

```text
Return a list of apt package names for PHP extensions.

On Ubuntu: rewrites generic names to versioned names using the detected PHP
version (e.g. 'php-imap' -> 'php8.5-imap', 'php' -> 'php8.5').
If PHP is not yet installed (version undetectable), returns base_names unchanged
so apt can resolve the correct version itself.

On Debian 12 / 11 / 13 and all other OS: always returns base_names unchanged.
Generic unversioned names are correct on Debian and must not be modified.
```

### `pick_nginx_sites`

```text
Numbered picker for Nginx sites. Returns list of selected domains.
```

## zm/safety.py

### `_Transaction`

```text
Implements the snapshot→apply→validate→reload→verify→commit state machine.
```

### `_snapshot_file`

```text
Record the pre-change content of a file so we can restore it on rollback.
```

### `preflight`

```text
Run preflight checks and raise on failure (before anything is touched).
```

### `write`

```text
Atomically write a file; snapshot the original first.
```

### `symlink`

```text
Create or replace a symlink; snapshot original.
```

### `remove_symlink`

```text
Remove a symlink if it exists; snapshot first.
```

### `run_cmd`

```text
Run a subprocess command with an optional undo command.
```

### `irreversible`

```text
Declare the next step as irreversible (cannot be undone).
```

### `validate`

```text
Run validators for the given subsystems; raise on failure.
```

### `reload`

```text
Mark services for reload (deferred until commit or explicit call).
```

### `verify`

```text
Run functional probes; raise on failure.
```

### `add_probe`

```text
Add a lazy probe (called only on commit-verify).
```

### `change`

```text
Entry-point: use `with change(...) as tx:` to wrap any mutation.
```

### `_snapshot_create`

```text
Create a snapshot of the config scope. Returns snap_id.
```

### `snapshot_list`

```text
List all snapshots, newest first.
```

### `snapshot_diff`

```text
Return a unified diff of snapshot vs live configs.
```

### `snapshot_restore`

```text
Restore a snapshot (transactionally). Returns True on success.
```

### `_snapshot_prune`

```text
Prune old auto-snapshots according to retention policy.
```

### `trash_archive`

```text
Archive paths into trash before destructive deletion. Returns trash_id.
```

### `trash_mysqldump`

```text
Dump a MySQL/MariaDB database into dest_dir (used as trash extra_fn).
```

### `_raise_incident`

```text
Create or merge an incident. Returns incident_id.
```

### `_Watchdog`

```text
Background daemon that checks service health, drift, port conflicts, and resources.
```

### `_autoheal_service`

```text
Restart a stopped managed service if its config validates (max 3/hr).
```

### `_check_config_drift`

```text
Detect files managed by the tool that have been edited externally.
```

### `deadman_arm`

```text
Arm a dead-man's switch for a risky change. Call deadman_confirm() to cancel.
```

### `deadman_confirm`

```text
Confirm a risky change, cancelling the dead-man's timer. Returns True if was armed.
```

### `job_submit`

```text
Submit a function to run in a background thread. Returns job_id.
```

### `job_log_tail`

```text
Return (new_log_text, new_offset) for incremental streaming.
```

### `_startup_journal_recovery`

```text
Scan journal for non-terminal transactions and raise critical incidents.
```

### `cli_doctor`

```text
Generalised check/repair.
```

### `startup_selfcheck`

```text
Verify that all functions referenced in the handler table actually exist.
Prints a warning for each missing function but does not abort.
```

## zm/system.py

### `service_control_menu`

```text
Interactive menu to start/stop/restart/enable/disable system services with multi‑select.
```

### `fix_dpkg`

```text
Run dpkg --configure -a and apt --fix-broken install to repair any interrupted package installs.
```

### `ensure_dependencies`

```text
Check Apache2 and BIND9 are installed; auto-install any that are missing.
```

### `detect_codename`

```text
Extract and return the OS codename (e.g. 'bullseye', 'bookworm', 'trixie').
```

### `check_os_compatibility`

```text
Return a 3-tier compatibility status for the running OS.

Returns:
    (status, os_name)  where status is one of:
      'supported'   – Debian 11/12/13 (green)
      'uncertain'   – Debian (other version), Ubuntu, or Raspbian  (yellow)
      'unsupported' – anything else  (red)
```

## zm/terminal.py

### `MockStdin`

```text
Stdin replacement that feeds pre-defined answers to input() calls.

The web handlers drive the interactive CLI menus by swapping sys.stdin for
one of these. After all answers are consumed it returns empty lines, which
accepts defaults / skips optional prompts.

Lives at module level on purpose: it used to be defined *inside*
handle_makesite_post(), so every other handler (install, uninstall, docker,
database, DNS, network, ...) crashed with ``NameError: name 'MockStdin' is not defined``.
```

### `_TermSession`

```text
One long-lived PTY shell shared by all Web UI clients.
```

### `_reader`

```text
Drain the pty into the shared buffer until the shell exits.
```

### `_append_locked`

```text
Add shell output, trimming old scrollback. Caller holds self.cond.
```

### `read_new`

```text
Wait up to `timeout` for output past absolute stream offset `after`.

A negative `after` returns the last -after bytes without waiting.
```

### `_handle_terminal_get`

```text
GET routes for the web terminal (streaming, so it bypasses handle_api_get).
```

## zm/terms.py

### `require_terms`

```text
Return only if the current terms are agreed to; otherwise exit.
```

## zm/ui.py

### `ui_box`

```text
Print `lines` in a rounded box. ANSI colours don't count toward width.
```

### `usage_bar`

```text
A coloured meter: green below 70%, yellow below 90%, then red.
```

### `show_splash`

```text
Startup banner.
```

### `show_mai_easter_egg`

```text
Hidden tribute screen — triggered by typing 0831 at the main menu.
```

## zm/webapi.py

### `web_handle_auth`

```text
Legacy auth endpoints. Login is disabled: every request is a guest admin.
```

### `web_handle_new_api`

```text
Handle new Phase 2–6 API endpoints. Returns True if handled.
```

## zm/webserver.py

### `_list_sites`

```text
Describe every *.conf vhost in `available_dir` for /api/sites.
```

### `_origin_allowed`

```text
True when there is no Origin, or it names exactly this Host.
```

## zm/wordpress.py

### `_install_wordpress`

```text
Download and configure WordPress into docroot.
```

## Added since 2.0.0

### From zm/apache.py
- `move_listen_ports`: Apache gives 80 and 443 to nginx. The lines are often indented inside <IfModule>.

### From zm/apps.py
- `backup_app`: Stop the app, archive its volumes, start it again.
- `publish_app`: Serve an installed app on a domain through nginx, with HTTPS if an email is given.

### From zm/backups.py
- `extract_backup`: Unpack a backup into RESTORE_DIR for review. Live files are not touched.

### From zm/care.py
- `security_report`: Return (passed, finding) pairs. Read-only.
- `set_alerts`: Save the webhook and check every 15 minutes.

### From zm/certs.py
- `_prepare_front_door`: Make sure an nginx server block on port 80 answers for `domain`.
- `issue_certificate`: Get a certificate for an existing site and redirect it to HTTPS.

### From zm/cli.py
- `run_command`: passwd, cert and backup. Returns the exit status.

### From zm/dkim.py
- `set_line`: Replace the line starting with `key`, or add it, keeping every other domain.
- `record_value`: Join the quoted pieces of an opendkim-genkey .txt file.
- `add_to_zone`: Publish the key in a local BIND zone, bumping its serial. Rolls back on error.

### From zm/dryrun.py
- `_scratch`: Temporary files are ours to use.
- `install`: Turn the guard on. Safe to call twice.

### From zm/localssl.py
- `is_local`: True when no public certificate authority could verify `name`.
- `make_certificate`: Create a CA-signed certificate. Returns (crt, key) or None.
- `vhost`: A port 443 front end that forwards to the site already served on port 80.

### From zm/mail.py
- `dovecot_is_24`: 2.4 changed the config syntax. Debian 13 and Ubuntu 26.04 ship it; older releases ship 2.3.

### From zm/menus.py
- `show_dashboard`: Usage bars and service states.

### From zm/minecraft.py
- `status`: Name, port and running state of each server.
- `power`: action is "start", "stop" or "restart".
- `command`: Send a console command such as `op Steve` or `whitelist add Alex`.

### From zm/network.py
- `netplan_yaml`: DHCP when `address` is empty. Every value is validated before it reaches the YAML.
- `apply_netplan`: Write (or remove, if None) our netplan file; roll back if netplan rejects it.
- `web_netplan`: The web network form on netplan systems.

### From zm/nginx.py
- `free_web_ports`: Move Apache off 80 and 443 so nginx can use them, keeping its sites reachable.
- `start_nginx`: Start or restart nginx now, and say why if it cannot.

### From zm/prefs.py
- `search`: Actions whose title or keywords contain every word of `query`.

### From zm/qrcodegen.py
- `QrCode`: A QR Code symbol, which is a type of two-dimension barcode. Invented by Denso Wave and described in the ISO/IEC 18004 standard. Instances of this class represent an immutable square grid of dark and light cells. The class provides static factory functions to create a QR Code from text or binary data. The class covers the QR Code Model 2 specification, supporting all versions (sizes) from 1 to 40, all 4 error correction levels, and 4 character encoding modes. Ways to create a QR Code object: - High level: Take the payload data and call QrCode.encode_text() or QrCode.encode_binary(). - Mid level: Custom-make the list of segments and call QrCode.encode_segments(). - Low level: Custom-make the array of data codeword bytes (including segment headers and final padding, excluding error correction codewords), supply the appropriate version number, and call the QrCode() constructor. (Note that all ways require supplying the desired error correction level.)
- `QrSegment`: A segment of character/binary/control data in a QR Code symbol. Instances of this class are immutable. The mid-level way to create a segment is to take the payload data and call a static factory function such as QrSegment.make_numeric(). The low-level way to create a segment is to custom-make the bit buffer and call the QrSegment() constructor with appropriate values. This segment class imposes no length restrictions, but QR Codes have restrictions. Even in the most favorable conditions, a QR Code can only hold 7089 characters of data. Any segment longer than this is meaningless for the purpose of generating QR Codes.
- `_BitBuffer`: An appendable sequence of bits (0s and 1s). Mainly used by QrSegment.
- `_get_bit`: Returns true iff the i'th bit of x is set to 1.
- `DataTooLongError`: Raised when the supplied data does not fit any QR Code version. Ways to handle this exception include: - Decrease the error correction level if it was greater than Ecc.LOW. - If the encode_segments() function was called with a maxversion argument, then increase it if it was less than QrCode.MAX_VERSION. (This advice does not apply to the other factory functions because they search all versions up to QrCode.MAX_VERSION.) - Split the text data into better or optimal segments in order to reduce the number of bits required. - Change the text or binary data to be shorter. - Change the text to fit the character set of a particular segment mode (e.g. alphanumeric). - Propagate the error upward to the caller/user.

### From zm/safety.py
- `_unpack`: Extract a snapshot into `target`. False if it is missing, damaged or empty.
- `safe_mode_on`: Stays on across restarts until turned off.

### From zm/storage.py
- `mounts`: (mount point, percent used, free) for every real filesystem.
- `failing_disks`: Disks whose own SMART self-assessment says FAILED. Needs smartmontools.
- `problems`: Extra findings for the health check: full data disks and failing drives.
- `_apply_samba`: Write our share file, keep it only if Samba accepts it.
- `empty_recycle`: Delete recycled files older than `days`.
- `add_export`: Share SHARE_ROOT/name over NFS with one private network.

### From zm/system.py
- `is_ubuntu_lts`: The Ubuntu Server LTS releases this program targets.

### From zm/webauth.py
- `check`: Return 200 (allowed), 401 (ask for password) or 429 (too many attempts).

### From zm/webfeatures.py
- `state`: Everything the new tabs display. Read-only.
