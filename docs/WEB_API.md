# Web API paths

Listed by the handler that mentions them. A trailing `/` is a prefix.

## `do_GET` (zm/webserver.py)

- `/api/session`
- `/api/terminal/`

## `handle_api_get` (zm/webserver.py)

- `/api/access`
- `/api/docker_containers`
- `/api/manage/dns`
- `/api/manage/mail`
- `/api/sites`
- `/api/status`

## `do_POST` (zm/webserver.py)

- `/api/auth/reset`
- `/api/changes`
- `/api/confirm`
- `/api/doctor`
- `/api/incidents`
- `/api/install/`
- `/api/makesite/`
- `/api/makesite/docker`
- `/api/makesite_docker`
- `/api/manage/`
- `/api/manage/docker`
- `/api/manage/site_action`
- `/api/safe-mode`
- `/api/snapshots`
- `/api/terminal/`
- `/api/uninstall/`
- `/api/upload_site`

## `handle_manage_post` (zm/webserver.py)

- `/api/manage/dns`
- `/api/manage/firewall`
- `/api/manage/mail`
- `/api/manage/mariadb`
- `/api/manage/network`
- `/api/manage/os`
- `/api/manage/reload`
- `/api/manage/service`

## `handle_install_post` (zm/webserver.py)

- `/api/install/ftp`
- `/api/install/ftp_user`
- `/api/install/mail`
- `/api/install/mail-check`
- `/api/install/mail-repair`
- `/api/install/pma`
- `/api/install/samba`
- `/api/install/samba_share`
- `/api/uninstall/ftp`
- `/api/uninstall/mail`
- `/api/uninstall/pma`
- `/api/uninstall/samba`

## `web_handle_auth` (zm/webapi.py)

- `/api/login`
- `/api/logout`
- `/api/session`

## `web_handle_new_api` (zm/webapi.py)

- `/api/apply`
- `/api/auth/reset`
- `/api/changes`
- `/api/health`
- `/api/incidents`
- `/api/incidents/`
- `/api/plan`
- `/api/snapshots`
- `/api/trash`

## `_handle_terminal_get` (zm/terminal.py)

- `/api/terminal/state`
- `/api/terminal/stream`

## `_handle_terminal_post` (zm/terminal.py)

- `/api/terminal/input`
- `/api/terminal/size`
- `/api/terminal/start`
- `/api/terminal/stop`

## Feature actions (zm/webfeatures.py)

`GET /api/features` returns the state for the newer tabs. `POST /api/features` takes `{"action": ...}` with one of:

`alerts`, `app_backup`, `app_install`, `app_logs`, `app_publish`, `app_remove`, `app_update`, `audit`, `auto_updates`, `backup_extract`, `backup_now`, `backup_schedule`, `backup_unschedule`, `banner`, `big_files`, `cert_issue`, `cert_renew`, `disk_health`, `disks`, `dkim_setup`, `doctor`, `fail2ban`, `health`, `image_prune`, `image_pull`, `image_remove`, `local_cert`, `mc_backup`, `mc_command`, `mc_create`, `mc_list`, `mc_logs`, `mc_power`, `mc_remove`, `nfs_add`, `nfs_remove`, `password`, `recycle_empty`, `safe_mode`, `security`, `share_add`, `share_remove`, `snapshot_create`, `snapshot_diff`, `snapshot_restore`, `stats`, `swap`

## Network (2.5.0)

`GET /api/interfaces` lists network cards with their address. `POST /api/manage/network` takes `action` (`show`, `static`, `dhcp`, `restore`) and `iface`; changes also need `confirm: "on"`.
