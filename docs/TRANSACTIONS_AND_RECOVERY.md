# Transactions, snapshots and recovery

Zervermanager contains several layers for reducing the risk of configuration changes. This document explains what each layer does and where its limits are.

## 1. Change transactions

The transaction implementation is in `zm/safety.py`. A transaction records its description, scope, actor and dry-run setting, and writes a journal under:

```text
/var/lib/zervermanager/journal/<transaction-id>/
```

The journal contains:

- `manifest.json` — transaction ID, description, declared scope, actor, start time and current state.
- `steps.jsonl` — a JSON-lines record of operations and their recorded undo descriptions/results.

### State sequence

The transaction state machine defines these states:

```text
planned
  -> snapshotting
  -> applying
  -> validating
  -> reloading
  -> verifying
  -> committed
```

On an exception, the failure path moves through `rolling_back` and ends in either `rolled_back` or `rollback_failed`.

The exact states written depend on the transaction path used by the calling feature. The state names are a journal model, not a promise that every transaction performs every phase in the same way.

### What can be rolled back

The transaction helper provides primitives for:

- Saving the original contents of a file before writing it.
- Atomically replacing a file using a temporary file and `os.replace()`.
- Saving and restoring symlink targets.
- Running a command with an optional explicit undo command.
- Registering subsystem validators and functional probes.
- Deferring selected service reloads until the success path.

Undo functions are executed in reverse registration order. If an undo action fails, the transaction is marked `rollback_failed` and a critical incident is raised.

A command that has no undo action is not automatically reversible. Features must identify irreversible work and provide an appropriate recovery strategy; the transaction wrapper cannot reverse arbitrary external side effects by itself.

### Concurrency control

Mutating operations use an operation lock so two operations do not intentionally modify managed state at the same time. A separate instance lock prevents another Zervermanager process from starting its Web UI while one instance already owns the lock.

## 2. Configuration snapshots

Configuration snapshots are stored under:

```text
/var/lib/zervermanager/snapshots/<snapshot-id>/
```

The snapshot archive uses zstd when available and gzip otherwise. A manifest records metadata such as ID, creation time, trigger, transaction, label, scope, selected service states and archive size. The implementation also writes a SHA-256 checksum file when creating the archive.

### Current snapshot scope

The default scope in `zm/safety.py` currently contains:

```text
/etc/nginx
/etc/apache2
/etc/bind
/etc/postfix
/etc/dovecot
/etc/roundcube
/etc/mailname
/etc/ufw
/etc/vsftpd.conf
/etc/samba/smb.conf
/etc/servermanager
```

This is a configuration snapshot, not a full server backup. It does not include website content, database data, home directories, Samba/NFS share contents, Docker volumes or arbitrary application files.

### Snapshot types and retention

Snapshots may carry trigger labels such as `manual`, `auto`, `pre-change` or `post-change`. The current automatic-snapshot pruning policy keeps up to 30 snapshots in those automatic categories and avoids deleting a snapshot marked as the last known good (LKG) snapshot.

On the transaction success path, the implementation attempts to create a `post-change` snapshot. Failure to create that post-commit snapshot is suppressed and does not change the committed transaction result.

## 3. Snapshot commands

```bash
# List snapshots
sudo zervermanager snapshot list

# Create a manual snapshot
sudo zervermanager snapshot create "before changing DNS"

# Compare a snapshot with current files
sudo zervermanager snapshot diff SNAPSHOT_ID

# Preview a restore without writing the files
sudo zervermanager snapshot restore SNAPSHOT_ID --dry-run

# Restore the selected snapshot
sudo zervermanager snapshot restore SNAPSHOT_ID
```

Review the diff before restoring. Restoring a snapshot writes files from the selected archive back to their original absolute paths. The implementation verifies the checksum when the checksum file is present and refuses a detected mismatch.

Snapshot restore is not a full-machine image restore. It copies the archived configuration files; it does not restore website content, databases, Docker volumes or other data excluded from the snapshot scope. The restore code should not be treated as a complete atomic recovery of every affected service. Verify service configuration and state after restoring.

## 4. Trash archives

Some destructive operations use `trash_archive()` to archive selected paths before removal. The archive metadata records the item ID, kind, name, creation time and source paths. A caller may also attach an extra function, for example to create a database dump.

Trash items are stored under:

```text
/var/lib/zervermanager/trash/
```

The current retention constant is 14 days. The Web UI startup path calls the purge routine to remove older items.

Trash is a convenience recovery layer for selected destructive operations. It is not a substitute for a verified off-host backup. Whether an object is protected by trash depends on whether the feature that removes it calls the trash helper and supplies the correct paths.

## 5. Safe mode

Safe mode can be enabled manually and is also activated by startup journal recovery when it finds a transaction manifest in a non-terminal state.

The persistent flag is:

```text
/var/lib/zervermanager/safe-mode
```

Commands:

```bash
sudo zervermanager safe-mode on
sudo zervermanager safe-mode off
```

When the Web UI starts, it scans transaction journals. If an interrupted transaction is found, it raises a critical incident and sets safe mode in memory.

### Current HTTP behaviour

The Web UI POST handler permits only a recovery-oriented allowlist while safe mode is active. The allowlist currently includes paths beginning with:

```text
/api/snapshots
/api/changes
/api/incidents
/api/doctor
/api/auth/reset
/api/confirm
/api/safe-mode
/api/features
```

Other POST routes return HTTP `503` with a safe-mode error. `/api/features` is allowed through, but while safe mode is on it runs only recovery actions (safe mode switch, snapshots, audit, doctor, password).

**Important limitation:** this check is in the Web UI POST handler. It is not a network firewall, does not block the Web UI listener, and does not by itself prove that every possible mutation path (including CLI operations or GET handlers) is disabled. Treat safe mode as a recovery guard in the current web request flow, not as a universal read-only security boundary.

## 6. Recovering after an interrupted change

Use the server console or SSH rather than relying only on the Web UI if the panel is in a degraded state.

1. Inspect recent transactions in the Recovery page or with `sudo zervermanager`'s Recovery interface.
2. Inspect the transaction journal and identify the operation and state recorded in `manifest.json`.
3. List available configuration snapshots:

   ```bash
   sudo zervermanager snapshot list
   ```

4. Compare a candidate snapshot before restoring it:

   ```bash
   sudo zervermanager snapshot diff SNAPSHOT_ID
   ```

5. Preview a restore:

   ```bash
   sudo zervermanager snapshot restore SNAPSHOT_ID --dry-run
   ```

6. Restore only after confirming the snapshot is appropriate.
7. Validate affected services and inspect their logs. The `doctor` command checks the default managed service set; for example:

   ```bash
   sudo zervermanager doctor
   sudo systemctl --failed
   ```

8. Turn safe mode off only after the interrupted change has been investigated and the server is stable:

   ```bash
   sudo zervermanager safe-mode off
   ```

Do not turn safe mode off merely to make a blocked action work. First resolve the reason it was enabled.

## 7. Audit trail

Transactions append audit records to:

```text
/var/log/zervermanager/audit.jsonl
```

The CLI can show recent entries:

```bash
sudo zervermanager audit
sudo zervermanager audit tail 100
```

The audit writer is best-effort. Preserve copies of relevant logs when investigating a serious incident.

## 8. Related paths

| Path | Purpose |
|---|---|
| `/var/lib/zervermanager/journal/` | Transaction manifests and step journals |
| `/var/lib/zervermanager/snapshots/` | Configuration snapshots |
| `/var/lib/zervermanager/trash/` | Archive-before-delete data |
| `/var/lib/zervermanager/lock/` | Instance and operation locks |
| `/var/lib/zervermanager/state.json` | Desired-state registry used by monitoring |
| `/var/lib/zervermanager/incidents.jsonl` | Appended incident records |
| `/var/log/zervermanager/audit.jsonl` | Audit records |
