# Backups and restore procedures

Zervermanager has several separate protection mechanisms. They do not all contain the same data and should not be treated as interchangeable.

## 1. Backup mechanisms at a glance

| Mechanism | Main purpose | Default location | What it is not |
|---|---|---|---|
| Manual/scheduled backup | Copy selected server files and database dumps | `/var/backups/zervermanager/` | A full disk image or complete server clone |
| Configuration snapshot | Capture selected service configuration for comparison/restore | `/var/lib/zervermanager/snapshots/` | A website, mailbox, Docker-volume or user-file backup |
| App-specific backup | Back up data for one App Store application | Managed by the app backup implementation | Included automatically in the scheduled server backup |
| Trash archive | Keep selected files/database data before a destructive removal | `/var/lib/zervermanager/trash/` | A substitute for a tested independent backup |
| Per-file `.bak` | Save an earlier copy before some configuration writes | Beside the original file | A centrally managed backup set |

Read [TRANSACTIONS_AND_RECOVERY.md](TRANSACTIONS_AND_RECOVERY.md) for configuration snapshots, rollback and safe mode.

## 2. Manual and scheduled server backups

The current `zm/backups.py` implementation writes backups to:

```text
/var/backups/zervermanager/
```

The backup directory is created with restrictive permissions (`0700`). Completed backups use a timestamped name in `YYYYMMDD-HHMMSS` form. Work is first written to a `.partial` directory and renamed to its completed name only after the backup operation succeeds.

### Included file paths

The implementation's `BACKUP_PATHS` list currently contains:

```text
/var/www
/etc/apache2
/etc/nginx
/etc/bind
/etc/postfix
/etc/dovecot
/etc/servermanager
/opt/zervermanager/stacks
```

Only paths that exist on the host are added to the archive.

### Database dump

When `mysqldump` is installed, Zervermanager runs an all-databases dump using `--single-transaction` and writes it as:

```text
databases.sql
```

The file archive is named `files.tar.gz`. If `pigz` is available it is used as the compression program; otherwise the implementation uses gzip compression.

### Retention

The current implementation retains the newest seven completed backup directories and removes older completed entries from the local backup directory.

The README documents daily or weekly scheduling (weekly backups run on Sunday). The scheduled command is invoked with `--scheduled-backup` by the generated systemd timer/service units.

## 3. Important exclusions and separate backup tasks

The scheduled server backup is intentionally selective. The current source list does **not** include every path on the server.

In particular:

- `/srv/shares` is not included. The README explicitly warns that scheduled backups do not include Samba/NFS share files.
- App settings may be part of the saved stack configuration, but App Store application data requires the app-specific **Back up data** action or `sudo zervermanager app backup NAME`.
- The README explicitly says scheduled backups save app settings, not app data.
- Docker volumes and other application data should not be assumed protected unless they are included by the app-specific backup process.
- Mail configuration is included, but the listed paths do not include general user home directories or Maildir paths. Do not assume mailbox contents are backed up by this archive.
- The list is not a complete operating-system image: it does not include all packages, `/home`, `/srv`, arbitrary data mounts, or the entire root filesystem.

Before depending on a backup, inspect its contents and compare them with the actual data locations used by the server.

## 4. Commands

Run commands with `sudo`:

```bash
# Create a backup now
sudo zervermanager backup

# List completed backups
sudo zervermanager backup list

# Extract a backup for review
sudo zervermanager backup restore YYYYMMDD-HHMMSS
```

The restore command extracts the selected backup into:

```text
/root/zervermanager-restore/<backup-name>/
```

It does not directly overwrite the live server files. Inspect the extracted files and copy back only what is needed.

For a manual restore, the README documents this general sequence from inside an extracted backup directory:

```bash
# Inspect the file archive first
tar -tzf files.tar.gz

# Extract files into a separate review directory
mkdir ~/restore
sudo tar -xzpf files.tar.gz -C ~/restore

# Importing this dump overwrites current database contents
sudo mysql < databases.sql
```

**Warning:** importing `databases.sql` changes live database contents. Check the dump and create a fresh backup before doing this. Prefer a controlled database-by-database recovery when only one database needs to be restored.

## 5. Configuration snapshots are different

Snapshots created through `snapshot create` or the Recovery interface cover a separate configuration scope. They are useful for comparing and restoring service configuration, but they do not replace the backup archive.

The current snapshot scope includes selected configuration paths such as `/etc/nginx`, `/etc/apache2`, `/etc/bind`, `/etc/postfix`, `/etc/dovecot`, `/etc/roundcube`, `/etc/mailname`, `/etc/ufw`, `/etc/vsftpd.conf`, `/etc/samba/smb.conf` and `/etc/servermanager`.

See [TRANSACTIONS_AND_RECOVERY.md](TRANSACTIONS_AND_RECOVERY.md) for snapshot retention, checksum validation and restore behaviour.

## 6. App Store application data

For an installed App Store application, use the app-specific backup control:

```bash
sudo zervermanager app backup APP_NAME
```

The app list and application-specific behaviour can change as the catalogue evolves. Verify that the selected app's data archive exists and that its documented restore procedure is available before performing an upgrade or removal.

Do not assume that a successful server backup means every running container's persistent data has been copied.

## 7. Copy backups off the server

The built-in backup directory is local to the machine. Hardware failure, filesystem corruption, ransomware or loss of the host can destroy both the live data and the backup directory.

Copy important backups to a separate machine or storage system. Keep at least one copy outside the server's normal administrative credentials and test restoration periodically.

## 8. Suggested backup verification routine

- [ ] Confirm the backup command completed successfully.
- [ ] Confirm a new timestamped directory exists and no abandoned `.partial` directory remains.
- [ ] List the contents of `files.tar.gz`.
- [ ] Confirm `databases.sql` exists when a database server is in use.
- [ ] Verify separate app-data backups for stateful containers.
- [ ] Copy the backup off-host.
- [ ] Perform a test extraction in a temporary location.
- [ ] Perform a controlled restore test on a disposable server or VM.

A backup is not proven usable until a restore has been tested.
