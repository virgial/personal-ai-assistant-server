# Install guide

This takes about an hour, plus waiting for DNS. First want to see what you get?
[Try it locally](LOCAL.md).

Replace `yourdomain.tld` with your own domain everywhere. You need a server with
a public IP address, Debian 13 and 8 GB of memory, with ports 22, 25, 80, 443,
465, 993 and 995 open. Ask your provider whether port 25 is open; many block it
until you ask, and without it you cannot send or receive mail.

> [!CAUTION]
> The MX record decides where your mail goes. If the domain already receives mail
> elsewhere, use another domain, or that mail stops arriving there.

## 1. Point the addresses to your server

Add these at the company where you manage your domain:

| Type | Name | Value |
| --- | --- | --- |
| A | `mail` | your server's IP address |
| A | `webmail` | your server's IP address |
| A | `mcp` | your server's IP address |
| A | `manage` | your server's IP address |
| A | `auth` | your server's IP address |
| A | `docs` | your server's IP address |
| A | `search` | your server's IP address |

The mail records (MX, SPF, DKIM and DMARC) follow in step 5, because the server
has to create the DKIM keys first.

**Reverse DNS (PTR).** Set this at your *server* provider (not at your domain
provider): point the server's IP address to `mail.yourdomain.tld`. Many mail
services distrust or spam-file mail from an address without it.

Check that the addresses work before you continue; this must print your server's
IP address:

```bash
getent hosts manage.yourdomain.tld
```

## 2. Install Docker

Log in to the server and run this. The script comes from Docker itself. If `sudo`
is missing, log in as root and leave `sudo` out everywhere.

```bash
sudo apt update && sudo apt install -y curl git openssl
curl -fsSL https://get.docker.com | sudo sh
```

## 3. Prepare and start the stack

Port 80 must be free, because this also requests the TLS certificate.

```bash
git clone https://github.com/virgial/personal-ai-assistant-server.git
cd personal-ai-assistant-server
sudo ./scripts/setup.sh
sudo docker compose up -d --build
```

`setup.sh` asks for your domain, e-mail address and data directory (the path of
your block volume, e.g. `/mnt/pai-data`, or `./data` for local disk). It writes
`.env` with every secret, and prepares basic auth, the nginx config and the
certificate. If the certificate fails, fix DNS and run it again: existing values
are kept. The domain cannot be changed after the first start.

The first start builds the AI gateway from source and takes several minutes.

Show the generated passwords, which you need below:

```bash
sudo grep -E 'PASSWORD|ADMIN' .env
```

## 4. Run the wizard

Open `https://manage.yourdomain.tld/install`, log in as `admin` with
`MANAGE_PASSWORD` from `.env`, and press **Finish setup**. The wizard registers
the AI gateway in ZITADEL, stores the credentials in `.env`, restarts the
gateway and locks itself: `/install` then returns **410 Gone**. If something
fails it shows the error, and you can try again.

## 5. Set up the mail server

1. Open `https://mail.yourdomain.tld/admin` and log in as `admin` with
   `STALWART_ADMIN_SECRET` from `.env`. In Stalwart's setup wizard use:
   - hostname `mail.yourdomain.tld`, default domain `yourdomain.tld`
   - **Automatically Obtain TLS Certificate: off** (nginx owns port 443)
   - log destination: **Console**
2. Save the administrator password it shows, then run
   `sudo docker compose restart stalwart`.
3. Log in again and set:
   - **Settings > TLS > Certificates**: add one with the certificate from file
     `/certs/fullchain.pem` and the private key from file `/certs/privkey.pem`
   - **Settings > Network > HTTP**: turn on permissive CORS (the webmail needs
     it) and take the client IP address from `X-Forwarded-For` (otherwise
     auto-ban can block nginx, and everyone with it)
4. Run `sudo docker compose restart stalwart` once more, create your first
   mailbox and the address `postmaster@yourdomain.tld`.
5. Open `https://manage.yourdomain.tld/dns`. It lists the exact MX, SPF, DKIM,
   DMARC and reverse DNS records for your domain and shows which are correct.
   Add what is missing at your domain provider, and reload the page to check.

Stalwart only reads renewed certificates when it restarts. Add a weekly restart
with `sudo crontab -e`:

```
0 4 * * 1 cd /path/to/personal-ai-assistant-server && docker compose restart stalwart
```

## 6. First login everywhere

All passwords are in `.env`.

| Service | URL | Login |
| --- | --- | --- |
| Webmail | `https://webmail.yourdomain.tld` | your mailbox |
| ZITADEL | `https://auth.yourdomain.tld/ui/console` | your e-mail, `ZITADEL_ADMIN_PASSWORD` (must be changed at first login) |
| MCP gateway | `https://mcp.yourdomain.tld` | your ZITADEL account |
| Documents | `https://docs.yourdomain.tld` | `admin`, `PAPERLESS_ADMIN_PASSWORD` |
| Search | `https://search.yourdomain.tld` | `search`, `SEARCH_PASSWORD` |

Nobody can register themselves; add extra users in the ZITADEL console. Verify
that nothing on the server is readable without a login:

```bash
sudo ./scripts/check_access.sh
```

In the MCP gateway, add your IMAP/SMTP account (host `mail.yourdomain.tld`,
ports 993 and 465) and your CalDAV calendar, then hit *Test*.

## 7. Connect your AI assistant

Add a custom connector (remote MCP server) with this address and sign in with
your ZITADEL account:

```
https://mcp.yourdomain.tld/api/mcp
```

- **Vibe**: Context > Connectors > Add connector > custom
- **Claude and others**: `https://mcp.yourdomain.tld/connect` has instructions

The assistant can then read, search and send your mail and manage your calendar.
What it reads is sent to the company that runs the assistant.

## Backups

Replace `data/` if you chose another data directory:

```bash
sudo docker compose down
sudo tar czf pai-backup-$(date +%F).tgz data/ certs/ .env
sudo docker compose up -d
```

**Critical**: keep a copy of `.env`. Losing
`SERVICE_REALBASE64_32_MCPMASTER` means re-entering all mail credentials.

## Updating

Make a backup first. Then update this project, and the services with it:

```bash
git pull
sudo ./scripts/setup.sh
sudo docker compose pull --ignore-buildable
sudo docker compose up -d --build
sudo ./scripts/check_access.sh
```

`setup.sh` keeps your existing values and only adds new ones. Versions you pinned
in `.env` stay pinned.

## Problems

| Problem | What to do |
| --- | --- |
| No certificate | Check the addresses from step 1 and port 80, then run `setup.sh` again |
| A page gives "502 Bad Gateway" | The service is still starting; look at `sudo docker compose ps` and `sudo docker compose logs <service>` |
| Mail is refused or lands in spam | Everything on the DNS page must be correct, including reverse DNS |
| Mail does not leave the server | Ask your provider to open port 25 |

Something else? [Open an issue](https://github.com/virgial/personal-ai-assistant-server/issues),
without passwords or personal addresses.
