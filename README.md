<div align="center">

# Zervermanager

A server setup and management tool for Debian, with a terminal menu and a browser-based interface.

## Run

From the project directory, run:

```bash
sudo python3 zervermanager.py
```

On first run, review the terms and type `I AGREE` to continue. The terms template is in `zm/terms.py`.

At startup, choose the Web Configuration UI or the command-line interface. Keep `web_config/` beside `zervermanager.py` for the Web UI.

## Web UI

The Web UI uses port `8090` by default. Open `http://<server-ip>:8090` in a browser.

**Security:** The Web UI has no login and includes a server shell. It runs with the permissions of the Zervermanager process, usually root. By default, it listens on all network interfaces. Do not expose it to the public internet or untrusted networks. Restrict access with your firewall, or bind it to the local machine only:

```bash
sudo python3 zervermanager.py --listen 127.0.0.1
```

## CLI commands

Run commands as root with `sudo`. Put the command immediately after the script name; place options after the command.

```bash
sudo python3 zervermanager.py snapshot list
sudo python3 zervermanager.py snapshot create "before changes"
sudo python3 zervermanager.py snapshot diff <snapshot-id>
sudo python3 zervermanager.py snapshot restore <snapshot-id> --dry-run
sudo python3 zervermanager.py audit
sudo python3 zervermanager.py doctor
sudo python3 zervermanager.py safe-mode on
sudo python3 zervermanager.py safe-mode off
```

- `snapshot list` lists saved configuration snapshots. `snapshot create` creates one; `diff` compares a snapshot; `restore` restores it. Add `--dry-run` to preview a restore.
- `audit` displays the latest 50 audit entries.
- `doctor` checks the supported service configurations.
- `safe-mode on|off` enables or disables safe mode.

## Backups

In the CLI main menu, choose **8 (Backups)**. From there you can create a backup, schedule daily or weekly backups, turn the schedule off, or list saved backups.

Backups are stored in `/var/backups/zervermanager`. The application keeps the newest seven backup sets. They may contain `files.tar.gz` and, when `mysqldump` is available, `databases.sql`. Copy backups off the server and verify them before relying on them for recovery. `pigz` is optional; it is used for compression when installed.

## Tests

Run the test suite from the project directory:

```bash
python3 tests/run_tests.py
```

Check the entry-point file for syntax errors with:

```bash
python3 -m py_compile zervermanager.py
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Web API](docs/WEB_API.md)
- [Function reference](docs/FUNCTIONS.md)
- [License](LICENSE)
