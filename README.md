# Zervermanager

Server setup and management for Debian 11, 12, and 13. Use the terminal menu or the browser-based interface.

## Run

From the project directory:

```bash
sudo python3 zervermanager.py
```

On first run, review the terms and enter `I AGREE` to continue. The terms are defined in `zm/terms.py`.

At startup, choose the Web Configuration UI or the command-line interface. Keep `web_config/` beside `zervermanager.py` to use the Web UI.

## Web UI

The Web UI uses port `8090` by default. Open `http://<server-ip>:8090` in a browser.

> **Security:** The Web UI has no login and includes a server shell. It runs with the permissions of the Zervermanager process, usually root. Do not expose it to the public internet or untrusted networks. Restrict access with your firewall, or bind it to the local machine:

```bash
sudo python3 zervermanager.py --listen 127.0.0.1
```

## CLI commands

Run these commands from the project directory with `sudo`.

### Configuration snapshots

```bash
sudo python3 zervermanager.py snapshot list
sudo python3 zervermanager.py snapshot create "before changes"
sudo python3 zervermanager.py snapshot diff <snapshot-id>
sudo python3 zervermanager.py snapshot restore <snapshot-id> --dry-run
```

Use `snapshot restore <snapshot-id>` without `--dry-run` to perform the restore. The `--dry-run` option previews the operation without applying it.

### Maintenance

```bash
sudo python3 zervermanager.py audit
sudo python3 zervermanager.py doctor
sudo python3 zervermanager.py safe-mode on
sudo python3 zervermanager.py safe-mode off
```

`audit` shows the latest 50 audit entries. `doctor` checks supported service configurations. `safe-mode on` and `safe-mode off` enable or disable safe mode.

## Backups

In the main menu, choose **8 (Backups)** or press **b**. You can create a backup, schedule daily or weekly backups, disable the schedule, or list saved backups.

Backups are stored in `/var/backups/zervermanager`. The application keeps the seven newest backup sets. A backup can contain `files.tar.gz` and, when `mysqldump` is available, `databases.sql`. Copy backups off the server and verify them before relying on them for recovery. `pigz` is optional and is used for compression when installed.

## Tests

Run the test suite from the project directory:

```bash
python3 tests/run_tests.py
```

The browser test also requires Node.js.

## Documentation

[Architecture](docs/ARCHITECTURE.md) · [Web API](docs/WEB_API.md) · [Function reference](docs/FUNCTIONS.md) · [License](LICENSE)
