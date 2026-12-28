# Docker, apps and Minecraft

Install Docker first: Docker menu, option 1.

## Web layout

| Tab | Holds |
|---|---|
| Containers | Running and stopped containers |
| Create site | Reverse proxy to a container |
| Apps | Ready-made apps, and single containers under a fold |
| Minecraft | One row per server, a console box and a create form |
| Images | Pull, remove, clean up, resource usage |

## Apps

`app list`, `app install NAME`, `app update NAME`, `app backup NAME`, `app remove NAME`. Apps listen on `127.0.0.1` only; use **Publish on a domain** to reach them.

## Minecraft

```bash
sudo zervermanager minecraft create survival --accept-eula --memory=4
sudo zervermanager minecraft command survival whitelist on
```

The game port is open to the network and Docker bypasses ufw, so use a whitelist.

## Data

App and world data live in Docker volumes. Scheduled backups include the Compose files and passwords, **not** the volumes. Use **Back up** per app or server.
