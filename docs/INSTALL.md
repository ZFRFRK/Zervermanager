# Installation

Supported: Debian 12 and Ubuntu Server 24.04 LTS. Debian 11 and 13 and Ubuntu 22.04 and 26.04 are less tested. RHEL-family systems are not supported yet.

```bash
git clone https://github.com/ZFRFRK/Zervermanager.git
cd Zervermanager
sudo bash install.sh
sudo zervermanager
```

| Path | Holds |
|---|---|
| `/opt/zervermanager/app` | Program files |
| `/opt/zervermanager/stacks` | App Store and Minecraft Compose projects |
| `/etc/zervermanager` | Settings, agreement, local certificate authority |
| `/var/lib/zervermanager` | Snapshots, safe mode flag |
| `/var/backups/zervermanager` | Backups |

After installing, set a web password: `sudo zervermanager passwd`.

Update by running `install.sh` again from a newer copy. `sudo bash install.sh --uninstall` removes the program and keeps data.
