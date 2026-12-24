# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A self-hosted mail + calendar + AI-gateway suite for a single VM. Almost everything is upstream container images wired together by `docker-compose.yml`; the only application code is the Flask app in `manage/`. It has been tested end-to-end locally with a fake domain, but not yet on a real VM.

Open points are in the roadmap in `README.md`.

## Conventions

- Code and docs are in English.
- `.env.example` is the source of truth for variables. Never put a comment after a value: compose reads `KEY=   # text` as the value `# text`. `npm run check` enforces this.

## Commands

`package.json` has no dependencies; it only wraps these as npm scripts.

```bash
npm run check   # compose config, .env.example, Python and shell syntax
npm test        # manage app unit tests, inside its Docker image

# A single test (after `npm test` has built the image)
docker run --rm -v "$PWD/manage/test_app.py:/app/test_app.py:ro" pai/manage-test \
  python -m unittest test_app.ManageTest.test_settings_validates_path

./scripts/setup.sh                    # prepare a real install
./scripts/setup.sh --local            # whole stack on https://*.pai.localhost, self-signed, loopback only
./scripts/check_access.sh             # prove a running stack needs a login everywhere (HTTPS_PORT if remapped)
./scripts/render_nginx.sh             # after editing the nginx template
npm run manage:rebuild
```

To test the whole stack, run `--local` in a separate clone. The compose project name is fixed, so only one clone can run at a time.

## Architecture

**Setup order matters.** Postgres and ZITADEL bake in their password, master key and domain at first boot, and nginx needs a certificate to start.
1. `scripts/setup.sh` creates everything needed before first boot: `.env` secrets, data directory ownership, `nginx/auth/`, the nginx config and the certificate. It never replaces existing values, so it can be repeated.
2. On first boot ZITADEL creates two service accounts and writes their tokens to `${DATA_DIR}/zitadel-pat/{setup,login}`. `login` is used permanently by `zitadel-login`.
3. The wizard (`POST /install/run`) uses the `setup` token to register imap-mcp as an OIDC app, stores the credentials in `.env`, recreates only `imap-mcp`, and locks last so a failed run can be repeated.

**Routing.** nginx is the only HTTP entry point, with one subdomain per service; Stalwart publishes the mail ports itself. Edit `nginx/conf.d/pai.conf.template`, never the rendered `pai.conf`. Upstreams are deliberately variables, so nginx starts while a service is down and follows recreated containers. Adding a public service touches the compose file, the template, the host list in `scripts/setup.sh` and the DNS table in `docs/INSTALL.md`.

**Everything must require a login. This is a hard requirement.** Basic auth is set at nginx's http level, so a new server block is closed by default. Use `auth_basic off` only for a service with its own login, after checking that it has no self-registration, anonymous pages or share-by-link features; block those paths with `return 403`. Add every new service to `scripts/check_access.sh`, which also checks the nginx security headers. nginx sets HSTS and other headers in `snippets/proxy.conf` and rate-limits the login; `server_tokens` is off.

**Database isolation.** `postgres/init/10-databases.sh` runs once as the superuser and gives each service its own login role that owns only its own database; the superuser password reaches no service. ZITADEL creates its own database (its role has `CREATEDB`), so the one-shot `db-harden` service revokes `PUBLIC` connect on it once ZITADEL is healthy. `.env` holds a separate password per service plus `REDIS_PASSWORD`. Keep it this way: never hand a service the superuser or another service's database.

**Networks.** `edge` is for anything nginx proxies, `internal` has no outside access, and `admin` connects only nginx, `manage` and `zitadel`. Containers reach the public hostnames without leaving the host through aliases: on `edge`, `auth.` is nginx and `mail.` is Stalwart itself (HTTPS, IMAP and SMTP); on `admin`, `mail.` is nginx.

**The manage container is root-equivalent on the host** through the Docker socket and has no login of its own. nginx basic auth covers all its paths; keep it off the other networks. The repo is mounted at the same path as on the host (`PROJECT_DIR`) so that compose resolves relative bind mounts correctly. The app must never recreate its own container.

**DNS page.** `manage/dns_records.py` reads the zone file Stalwart generates (JMAP `x:Domain/get`) through nginx's `mail` alias on the `admin` network, so `manage` and Stalwart share no network. It checks live records at public resolvers, because Docker's DNS returns internal addresses for the aliased hostnames.

**imap-mcp** has no published image. It is built from the git commit in `IMAP_MCP_REF`, so it is not on the `/updates` page.

**Certificates.** `certbot/deploy-hook.sh` copies each certificate to `certs/stalwart`, because Stalwart does not run as root. nginx reloads twice a day; Stalwart needs a restart to read a renewed certificate.

**State.** Service data lives under `DATA_DIR`. The install lock is the exception: it is always in `./data`.
