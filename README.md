# Zervermanager

Server setup and management for Debian 11, 12 and 13, from a terminal menu or a web UI.

## Install

Copy the whole folder to the server. Put `web_config/` next to `zervermanager.py` for the web UI.

    sudo python3 zervermanager.py

On first run you must type `I AGREE` to the terms. Edit them in `zm/terms.py`.

## Commands

Put the command first, before any option.

| Command | What it does |
|---|---|
| `--dry-run` | Preview commands without running them |
| `snapshot list`, `create`, `diff ID`, `restore ID` | Manage configuration snapshots |
| `audit` | Show the audit log |
| `doctor [--fix]` | Check the server for problems |
| `safe-mode on`, `off` | Turn safe mode on or off |
| `--scheduled-backup` | Used by the backup timer |

## Web UI

Choose it at startup. The default port is 8090.

**The web UI has no login and includes a shell.** Allow only trusted addresses through your firewall.

## Backups

Press `b` in the main menu. Backups go to `/var/backups/zervermanager` and the newest 7 are kept.
They hold `files.tar.gz` (sites and server configs) and `databases.sql`.
Copy them off the server. Install `pigz` for faster compression.

To restore by hand, check what is in the archive first, then copy back only what you need:

    tar -tzf files.tar.gz
    mkdir restore && sudo tar -xzpf files.tar.gz -C restore
    sudo mysql < databases.sql      # overwrites databases with the backed-up copies

## Tests

    python3 tests/run_tests.py

The frontend tests need `web_config/`, and the browser test also needs Node.js.

## More

- [Code layout](docs/ARCHITECTURE.md)
- [Web API paths](docs/WEB_API.md)
- [Function reference](docs/FUNCTIONS.md)
