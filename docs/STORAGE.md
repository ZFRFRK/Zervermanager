# Storage and NAS

Press `n`, or open **Server control > Storage**.

| Task | Command |
|---|---|
| Disk usage | `zervermanager storage` |
| Add a file share | `zervermanager share add photos alex` (`--timemachine` for macOS) |
| Remove a share | `zervermanager share remove photos` |
| Allow an NFS client network | `zervermanager nfs add media 192.168.1.0/24` |

Shares live in `/srv/shares`. Deleted files go to `.recycle` inside the share. Removing a share keeps its files.

Scheduled backups do not include shared files. The program never formats or partitions disks; mount extra drives yourself.
