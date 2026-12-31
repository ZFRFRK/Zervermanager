# Troubleshooting

## nginx does not start

Another program usually holds port 80 or 443.

```bash
sudo ss -ltnp | grep -E ':(80|443) '
sudo nginx -t
sudo journalctl -xeu nginx
```

If Apache is listed, check that `/etc/apache2/ports.conf` says `Listen 8080` and `Listen 8443`, then restart both services. A Docker container publishing port 80 or 443 causes the same error.

## Browser warns about a local certificate

Import `ca.crt` on that device, and use exactly the name or address the certificate was made for.

## A `.local` name does not resolve

Add it to the device's hosts file, or set up mDNS. The server creating a certificate does not create the name.

## Web UI asks for a password you do not know

```bash
sudo zervermanager passwd
```

## Web UI says recovery actions only

Safe mode is on: `sudo zervermanager safe-mode off`.

## Preview before changing anything

Add `--dry-run` to any command.

## OpenDKIM does not start

```bash
sudo journalctl -u opendkim -n 30 --no-pager
grep PidFile /etc/opendkim.conf
```

The config needs `PidFile /run/opendkim/opendkim.pid`. Versions before 2.5.0 left it out; run `sudo zervermanager dkim yourdomain` again.

## Changing the network address

Do it from the server console where you can. A wrong static address cuts off SSH and the web UI.
