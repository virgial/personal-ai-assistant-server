# Local walkthrough

Try the whole stack on your own computer. Start with the
[four commands in the README](../README.md#try-it-on-your-own-computer).

`setup.sh --local` uses the made-up domain `pai.localhost`, which browsers always
send to your own computer. It creates a self-signed certificate, so your browser
warns once for every address. That is expected here.

## 1. Check that everything runs

```bash
docker compose ps
```

After a few minutes every service is `Up`; `certbot` is not used locally.

## 2. Finish the setup

Open <https://manage.pai.localhost/install>, log in as `admin` with
`MANAGE_PASSWORD` from `.env` and press **Finish setup**.

## 3. Set up the mail server

Follow [step 5 of the install guide](INSTALL.md#5-set-up-the-mail-server) with
`pai.localhost` as your domain. Skip the DNS records: a made-up domain has none,
so <https://manage.pai.localhost/dns> shows everything as "not found".

## 4. Look around

| What | Address | Login |
| --- | --- | --- |
| Webmail | <https://webmail.pai.localhost> | the mailbox you created |
| AI gateway | <https://mcp.pai.localhost> | `admin@pai.localhost`, `ZITADEL_ADMIN_PASSWORD` |
| Documents | <https://docs.pai.localhost> | `admin`, `PAPERLESS_ADMIN_PASSWORD` |
| Search | <https://search.pai.localhost> | `search`, `SEARCH_PASSWORD` |

The passwords are in `.env`. Mail between local mailboxes works; mail to and from
the internet does not. Online AI assistants cannot reach your computer either.

Check that nothing opens without a login:

```bash
./scripts/check_access.sh
```

## Stop or remove

```bash
docker compose down              # stop, keep the data
```

To remove everything, run this and then delete the folder:

```bash
docker compose down --rmi all
```

If deleting fails on Linux because files belong to other users, use `sudo`.

## Problems

- **A port is already in use**: stop the other program, or change the ports in
  `docker-compose.override.yml`.
- **The browser cannot find `pai.localhost`**: try Chrome or Firefox.
- **Something else**: read `docker compose logs <service>`, then
  [open an issue](https://github.com/virgial/personal-ai-assistant-server/issues).
  Remove passwords and addresses from what you paste.
