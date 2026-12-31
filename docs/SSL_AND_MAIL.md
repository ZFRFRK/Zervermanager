# SSL certificates and mail signing

## Which certificate you get

| Name | Certificate |
|---|---|
| Public domain | Let's Encrypt |
| IP address, `.local`, `.lan`, `.test`, `.internal`, `.home.arpa`, single word | Signed by this server's own authority |

```bash
sudo zervermanager cert example.com you@example.com --apache   # Apache site
sudo zervermanager cert myserver.local you@example.com         # local testing
```

nginx owns ports 80 and 443. Apache is moved to 8080 (and 8443 for its own HTTPS sites), with nginx in front. This happens automatically the first time you request a certificate.

Apache HTTPS sites get a matching nginx entry on port 443, which forwards to Apache on 8443.

For local certificates, import `/etc/zervermanager/ca/ca.crt` on each test device. Keep `ca.key` private: anyone who has it can create certificates your devices will trust.

## DKIM

```bash
sudo zervermanager dkim example.com
```

Requires the mail server. The key is kept in `/etc/opendkim/keys/<domain>`. If this server hosts the DNS zone, the record is added. Otherwise add the printed TXT record at your DNS provider. For good delivery also publish SPF and DMARC records; this program does not create them.
