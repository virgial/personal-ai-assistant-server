# Personal AI Assistant Server

[![CI](https://github.com/virgial/personal-ai-assistant-server/actions/workflows/ci.yml/badge.svg)](https://github.com/virgial/personal-ai-assistant-server/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Your own mail, calendar, documents and AI gateway, on one server you control.**

One `docker compose` stack gives you a mail server, webmail, calendar, document
archive and private search, plus a gateway that lets AI assistants such as Vibe
and Claude work with your mail and calendar. Everything requires a login.

> [!WARNING]
> **Early preview.** The stack is tested locally, but not yet in production with
> real mail delivery. Do not use it as your only mailbox yet. See
> [Status and roadmap](#status-and-roadmap).

[Try it locally](#try-it-on-your-own-computer) ·
[Install on a server](#install-on-a-server) ·
[Security](#security) ·
[Contributing](CONTRIBUTING.md)

![The webmail, with a message sent through the local mail server](docs/images/webmail.png)

## Why I built this

I wanted a secure space of my own, cut off from my other online accounts, that can
run fully isolated. It lets you set up a fresh e-mail address and calendar — or
several, if you need them — all on your own domain.

You can then hand an AI assistant full control over that space, knowing it can
reach nothing beyond it. The trade-off is real: whatever lands in the inbox
becomes available to the assistant, and a badly managed AI could send spam in
your name 😅. So wire up only skills and guardrails you have verified yourself,
and write responsible prompts.

## What you get

| Address | What | Built with |
| --- | --- | --- |
| `webmail.` | Mail, calendar, contacts and files | [Bulwark](https://bulwarkmail.org/) |
| `mail.` | Mail server and its admin: IMAP, SMTP, JMAP, CalDAV, CardDAV, spam filter | [Stalwart](https://stalw.art/) |
| `mcp.` | Gateway for AI assistants ([MCP](https://modelcontextprotocol.io)) | [imap-mcp](https://github.com/mcquenji/imap-mcp) |
| `docs.` | Document archive with text recognition | [Paperless-ngx](https://docs.paperless-ngx.com/) |
| `search.` | Private web search | [SearXNG](https://docs.searxng.org/) |
| `auth.` | Accounts and login for the AI gateway | [ZITADEL](https://zitadel.com) |
| `manage.` | Setup wizard, DNS records, updates and settings | this repository |

## Try it on your own computer

No server or domain needed. You need [Docker](https://docs.docker.com/get-docker/)
with about 8 GB of memory available, and ports 80, 443, 465 and 993 free.

```bash
git clone https://github.com/virgial/personal-ai-assistant-server.git
cd personal-ai-assistant-server
./scripts/setup.sh --local
docker compose up -d --build
```

The first start downloads several gigabytes and builds the AI gateway. Then open
**<https://manage.pai.localhost/install>**, accept the certificate warning (the
certificate is made on your own computer), log in as `admin` and press
**Finish setup**. Your password:

```bash
grep MANAGE_PASSWORD .env
```

Everything is reachable from your own computer only, and cannot exchange mail
with the outside world. The [local walkthrough](docs/LOCAL.md) covers the rest,
including how to remove it again.

## Install on a server

You need:

- a server with a public IP address, **Debian 13** and 8 GB of memory
- a domain name whose DNS records you can change
- open ports 22, 25, 80, 443, 465, 993 and 995. Many providers block port 25
  until you ask them to open it.
- reverse DNS (PTR) for the server's IP, set at your server provider, pointing
  to `mail.yourdomain.tld` — mail is distrusted without it.

In short:

1. Point the DNS addresses to your server.
2. Install Docker, clone this repository and run `sudo ./scripts/setup.sh`.
3. Start it with `sudo docker compose up -d --build` and run the wizard.
4. Set up the mail server and add the DNS records from the DNS page.
5. Run `sudo ./scripts/check_access.sh` to verify that everything needs a login.

**[Follow the step-by-step install guide →](docs/INSTALL.md)**

## How it fits together

```mermaid
flowchart LR
    U[You and your<br>mail apps] -- HTTPS --> N
    AI[AI assistant] -- HTTPS + OAuth --> N
    U -- IMAP / SMTP --> SW
    subgraph Server
        N[nginx] --> B[Bulwark webmail]
        N --> MCP[imap-mcp]
        N --> Z[ZITADEL]
        N --> P[Paperless]
        N --> S[SearXNG]
        N --> M[manage]
        N --> SW[Stalwart]
        B --> SW
        MCP --> SW
        MCP --> DB[(PostgreSQL)]
        Z --> DB
        P --> DB
    end
```

`scripts/setup.sh` creates every secret in `.env` before the first start. All data
lives in one directory, `DATA_DIR`, which you can put on a separate disk.

## Security

- **Closed by default.** nginx asks for a password on every address, unless the
  service behind it has its own login.
- **No strangers.** Self-registration is off everywhere.
- **No sharing by link.** Paperless share links, attachment links of the AI
  gateway, and public booking, poll, video and invitation pages are blocked.
- **Verifiable.** `scripts/check_access.sh` tries to get in without a login.
- **Encrypted credentials.** The AI gateway encrypts stored mail passwords.
- **Separated databases.** Each service has its own database login that cannot
  read another's data, so one compromised service does not expose the rest.
- **Hardened edges.** HSTS and other security headers on every response, the
  login is rate-limited, and Redis needs a password.

Good to know:

- The `manage` container controls Docker, so its password gives full control of
  the server. Keep `MANAGE_PASSWORD` and `.env` safe.
- An AI assistant you connect can read and send your mail, and what it reads goes
  to the company that runs that assistant.

Found a vulnerability? Please report it [privately](SECURITY.md).

## Status and roadmap

Tested locally from a fresh clone: installation, the wizard, logging in, sending
mail between local mailboxes, connecting a mailbox to the AI gateway and the
access check. Still to do:

- [ ] Verify on a public server: Let's Encrypt issue and renewal, sending and
      receiving mail
- [ ] Do the Stalwart setup steps from the wizard
- [ ] Let Stalwart pick up renewed certificates without a restart
- [ ] Single sign-on through ZITADEL for `manage` and `search`
- [ ] Pin exact versions for Bulwark, Paperless and SearXNG

Help is welcome, see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

The files in this repository are [MIT](LICENSE) licensed. The services are
separate projects, downloaded when you install, with their own licenses:
Stalwart, Bulwark, ZITADEL and SearXNG AGPL-3.0, Paperless-ngx GPL-3.0, imap-mcp
MIT. This project is not affiliated with them.
