"""Personal AI Assistant Server — manage app.

Serves the first-run install wizard on /install, plus /settings, /updates and
/dns.
After successful setup a lock file is created and /install permanently returns
410 Gone. Secrets are not generated here: scripts/setup.sh does that, because
the databases need them at first boot.

This app has no login of its own and can control the Docker host. nginx puts
basic auth in front of every path.

Run inside the `manage` container: `python app.py`.
"""
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, abort, jsonify, redirect, render_template_string, request

import dns_records

app = Flask(__name__)

COMPOSE_DIR = Path(os.environ.get("COMPOSE_DIR", "/project"))
LOCK_FILE = Path(os.environ.get("INSTALL_LOCK", "/data/installed.lock"))
ENV_FILE = COMPOSE_DIR / ".env"
DOMAIN = os.environ.get("PRIMARY_DOMAIN", "example.com")

WIZARD_PAGE = """
<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Personal AI Assistant Server setup</title></head>
<body style="font-family: system-ui; max-width: 42rem; margin: 4rem auto;">
  <h1>Personal AI Assistant Server &mdash; first run setup</h1>
  {% if done %}
    <h2>Setup complete &#10004;</h2>
    <p>The AI gateway is registered in ZITADEL and running. This page is now
       permanently closed.</p>
    <p>Next: set up the mail server at
       <a href="https://mail.{{ domain }}/admin">mail.{{ domain }}</a>
       (see docs/INSTALL.md), then add the
       <a href="/dns">DNS records</a>.</p>
  {% else %}
  {% if error %}<p style="color:#a00;"><strong>Setup failed:</strong> {{ error }}<br>
     You can safely try again.</p>{% endif %}
  <p>This registers the AI gateway (imap-mcp) in ZITADEL for
     <strong>{{ domain }}</strong>, restarts it with the new credentials and
     then locks this page.</p>
  <form method="post" action="/install/run">
    <p><button type="submit">Finish setup</button></p>
  </form>
  {% endif %}
</body></html>
"""

@app.before_request
def reject_cross_site_posts():
    """Browsers attach basic auth to cross-site form posts too."""
    origin = request.headers.get("Origin")
    if request.method == "POST" and origin and urlsplit(origin).netloc != request.host:
        abort(403)


@app.get("/")
def index():
    return redirect("/settings" if installed() else "/install")


def installed() -> bool:
    return LOCK_FILE.exists()


PAT_FILE = Path(os.environ.get("ZITADEL_PAT_FILE", "/pat/pai-setup.pat"))
ZITADEL_API = os.environ.get("ZITADEL_API", "http://zitadel:8080")


def _zitadel_call(method: str, path: str, pat: str, payload: dict | None = None) -> dict:
    """Authenticated call against the ZITADEL Management API."""
    url = f"{ZITADEL_API}{path}"
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {pat}")
    req.add_header("Content-Type", "application/json")
    # ZITADEL picks the instance by hostname and rejects unknown ones
    req.add_header("Host", f"auth.{DOMAIN}")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        raise RuntimeError(f"ZITADEL {method} {path}: HTTP {e.code} {detail}") from e
    return json.loads(body) if body else {}


def _wait_for_pat(timeout: int = 300) -> str:
    """Wait until ZITADEL has written the setup service account's PAT."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if PAT_FILE.exists():
            pat = PAT_FILE.read_text().strip()
            if pat:
                return pat
        time.sleep(5)
    raise RuntimeError(
        f"ZITADEL did not write the setup PAT to {PAT_FILE} within {timeout}s. "
        "Check `docker compose logs zitadel`.")


def register_zitadel_app(domain: str) -> dict:
    """Fully automatic registration of the imap-mcp web app in ZITADEL.

    Uses the IAM_OWNER service account that start-from-init provisions
    (see docker-compose.yml) to:
      1. create the project,
      2. create an OIDC web app (Authorization Code + PKCE, Basic auth)
         with redirect URI https://mcp.<domain>/api/auth/callback/zitadel,
      3. return the client credentials for .env.
    """
    pat = _wait_for_pat()
    callback = f"https://mcp.{domain}/api/auth/callback/zitadel"

    project = _zitadel_call("POST", "/management/v1/projects", pat, {
        "name": "personal-ai-assistant-server",
        "projectRoleAssertion": False,
        "hasProjectCheck": False,
    })
    project_id = project.get("id")
    if not project_id:
        raise RuntimeError(f"Project creation failed: {project}")

    app = _zitadel_call(
        "POST", f"/management/v1/projects/{project_id}/apps/oidc", pat, {
            "name": "imap-mcp",
            "redirectUris": [callback],
            "postLogoutRedirectUris": [f"https://mcp.{domain}"],
            "responseTypes": ["OIDC_RESPONSE_TYPE_CODE"],
            "grantTypes": [
                "OIDC_GRANT_TYPE_AUTHORIZATION_CODE",
                "OIDC_GRANT_TYPE_REFRESH_TOKEN",
            ],
            "appType": "OIDC_APP_TYPE_WEB",
            "authMethodType": "OIDC_AUTH_METHOD_TYPE_BASIC",
            "accessTokenType": "OIDC_TOKEN_TYPE_BEARER",
            "idTokenUserinfoAssertion": True,
            "devMode": False,
        })
    client_id = app.get("clientId")
    client_secret = app.get("clientSecret")
    if not client_id or not client_secret:
        raise RuntimeError(f"App registration failed: {app}")

    return {"client_id": client_id, "client_secret": client_secret}


def _set_key(text: str, key: str, value: str) -> str:
    """Set KEY=value for the first occurrence of KEY (empty or not)."""
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        if line.strip().startswith(f"{key}="):
            lines[i] = f"{key}={value}\n"
            return "".join(lines)
    if lines and not lines[-1].endswith("\n"):
        lines.append("\n")
    return "".join(lines) + f"{key}={value}\n"


def _get_key(key: str) -> str:
    for line in ENV_FILE.read_text().splitlines():
        if line.startswith(f"{key}="):
            return line.split("=", 1)[1].strip()
    return ""


@app.get("/install")
def install():
    if installed():
        abort(410, "Setup already completed. The install page is closed.")
    return render_template_string(WIZARD_PAGE, done=False, domain=DOMAIN)


@app.post("/install/run")
def run_install():
    if installed():
        abort(410, "Setup already completed.")
    try:
        # Credentials from an earlier, half-finished run are reused
        if not (_get_key("AUTH_ZITADEL_ID") and _get_key("AUTH_ZITADEL_SECRET")):
            creds = register_zitadel_app(DOMAIN)
            env = _set_key(ENV_FILE.read_text(), "AUTH_ZITADEL_ID", creds["client_id"])
            env = _set_key(env, "AUTH_ZITADEL_SECRET", creds["client_secret"])
            ENV_FILE.write_text(env)
        # Only imap-mcp uses the new values; recreating everything would also
        # kill this container halfway through.
        result = _compose("up", "-d", "--no-deps", "imap-mcp")
        if result.returncode:
            raise RuntimeError(result.stderr.strip()[-500:])
    except (RuntimeError, OSError) as e:
        return render_template_string(
            WIZARD_PAGE, done=False, domain=DOMAIN, error=str(e)), 500

    # Lock last, so that a failed run can be repeated
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    LOCK_FILE.write_text("installed\n")
    PAT_FILE.unlink(missing_ok=True)  # one-time token, no longer needed
    return render_template_string(WIZARD_PAGE, done=True, domain=DOMAIN)


# ================= post-install: settings =================

SETTINGS_PAGE = """
<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Sovereign manage — settings</title></head>
<body style="font-family: system-ui; max-width: 42rem; margin: 4rem auto;">
  <h1>Settings</h1>
  <p><a href="/dns">DNS records &rarr;</a> <a href="/updates">Updates &rarr;</a></p>
  {% if saved %}<p><strong>Saved. The new path is used after the next restart (step 3).</strong></p>{% endif %}
  <form method="post" action="/settings/save">
    <p><label>Data directory (block volume path)<br>
       <input name="data_dir" value="{{ data_dir }}" required></label></p>
    <p style="color:#a00;">Saving does <em>not</em> move existing data or
       restart anything. To move:</p>
    <ol><li>save the new path here,</li>
        <li>on the server, run <code>docker compose down</code> and move the old
            directory to the new path, keeping file ownership,</li>
        <li>run <code>docker compose up -d</code>.</li></ol>
    <p><button type="submit">Save</button></p>
  </form>
  <h2>Current .env (read-only view)</h2>
  <pre>{{ env }}</pre>
</body></html>
"""

UPDATES_PAGE = """
<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>Sovereign manage — updates</title></head>
<body style="font-family: system-ui; max-width: 50rem; margin: 4rem auto;">
  <h1>Package updates</h1>
  <p><a href="/dns">DNS records &rarr;</a> <a href="/settings">Settings &rarr;</a></p>
  <p style="color:#a00;"><strong>Updating is at your own risk.</strong> New
     upstream releases may change configuration formats or break the stack.
     Always take a backup of <code>DATA_DIR</code> and <code>.env</code> first.</p>
  <table border="1" cellpadding="6" cellspacing="0">
    <tr><th>Service</th><th>Image</th><th>Local build date</th>
        <th>Latest on Docker Hub</th><th>Status</th><th></th></tr>
    {% for s in services %}
    <tr>
      <td>{{ s.service }}</td><td><code>{{ s.image }}</code></td>
      <td>{{ s.local }}</td><td>{{ s.remote }}</td>
      <td>{{ s.status }}</td>
      <td>
        <form method="post" action="/updates/run" style="display:inline">
          <input type="hidden" name="service" value="{{ s.service }}">
          <button type="submit">Update this package</button>
        </form>
      </td>
    </tr>
    {% endfor %}
  </table>
  {% if msg %}<p><strong>{{ msg }}</strong></p>{% endif %}
</body></html>
"""

# services worth updating (not the wizard itself or certbot; imap-mcp is built
# from IMAP_MCP_REF, and zitadel-login is updated together with zitadel)
UPDATEABLE = ["nginx", "stalwart", "bulwark", "zitadel", "postgres",
              "redis", "paperless", "searxng"]


def _compose(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", "compose", *args], cwd=COMPOSE_DIR,
                          capture_output=True, text=True, check=False)


def _local_image_date(image: str) -> str:
    out = subprocess.run(
        ["docker", "image", "inspect", image, "--format", "{{.Created}}"],
        capture_output=True, text=True, check=False)
    return (out.stdout or "not pulled").strip()


def _hub_latest(image: str) -> str:
    """Ask Docker Hub for the most recent tag push date (best effort)."""
    if ":" not in image:
        image = image + ":latest"
    repo = image.split(":")[0]
    try:
        req = urllib.request.Request(
            f"https://hub.docker.com/v2/repositories/{repo}/tags?page_size=25")
        with urllib.request.urlopen(req, timeout=15) as resp:
            tags = json.loads(resp.read()).get("results", [])
        if not tags:
            return "unknown"
        # prefer the tag the compose file pins, else the first (newest) result
        pinned = image.split(":")[1]
        for t in tags:
            if t["name"] == pinned:
                return t.get("tag_last_push", "unknown")[:10]
        return tags[0].get("tag_last_push", "unknown")[:10]
    except Exception:
        return "unreachable"


def _service_images() -> dict:
    """Parse `docker compose config` for each service's image."""
    out = _compose("config", "--format", "json")
    try:
        cfg = json.loads(out.stdout)
        return {k: v.get("image", "") for k, v in cfg.get("services", {}).items()}
    except Exception:
        return {}


@app.get("/settings")
def settings():
    env = ENV_FILE.read_text() if ENV_FILE.exists() else ""
    data_dir = "unknown"
    for line in env.splitlines():
        if line.startswith("DATA_DIR="):
            data_dir = line.split("=", 1)[1]
    return render_template_string(SETTINGS_PAGE, data_dir=data_dir,
                                  env=env, saved=False)


@app.post("/settings/save")
def settings_save():
    data_dir = request.form["data_dir"].strip()
    if not re.fullmatch(r"(/|\./)[A-Za-z0-9_./-]+", data_dir):
        abort(400, "The path must start with / or ./ and contain no spaces.")
    env = _set_key(ENV_FILE.read_text(), "DATA_DIR", data_dir)
    ENV_FILE.write_text(env)
    return render_template_string(SETTINGS_PAGE, data_dir=data_dir,
                                  env=env, saved=True)


@app.get("/updates")
def updates():
    images = _service_images()
    services = []
    for svc in UPDATEABLE:
        image = images.get(svc, "")
        if not image:
            continue
        local = _local_image_date(image)[:10]
        remote = _hub_latest(image)
        status = "check newer" if remote not in ("unknown", "unreachable") else "check failed"
        services.append({"service": svc, "image": image, "local": local,
                         "remote": remote, "status": status})
    return render_template_string(UPDATES_PAGE, services=services, msg=None)


@app.post("/updates/run")
def update_run():
    svc = request.form["service"]
    if svc not in UPDATEABLE:
        abort(400)
    targets = [svc, "zitadel-login"] if svc == "zitadel" else [svc]
    result = _compose("pull", *targets)
    if not result.returncode:
        result = _compose("up", "-d", "--no-deps", *targets)
    msg = (f"Updating {svc} failed: {result.stderr.strip()[-300:]}"
           if result.returncode else f"Updated {svc}.")
    images = _service_images()
    services = []
    for s in UPDATEABLE:
        image = images.get(s, "")
        if not image:
            continue
        services.append({"service": s, "image": image,
                         "local": _local_image_date(image)[:10],
                         "remote": _hub_latest(image),
                         "status": "check newer"})
    return render_template_string(UPDATES_PAGE, services=services, msg=msg)


# ================= DNS records =================

DNS_PAGE = """
<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>DNS records for {{ domain }}</title>
<style>
  body { font-family: system-ui; max-width: 70rem; margin: 3rem auto; padding: 0 1rem; }
  table { border-collapse: collapse; width: 100%; }
  th, td { border-bottom: 1px solid #ccc; padding: .5rem; text-align: left; vertical-align: top; }
  code { overflow-wrap: anywhere; user-select: all; }
  .ok { color: #17692b; } .missing, .different { color: #a00; } .unknown { color: #666; }
  small { color: #555; overflow-wrap: anywhere; }
</style></head>
<body>
  <h1>DNS records for {{ domain }}</h1>
  <p><a href="/settings">Settings &rarr;</a> <a href="/updates">Updates &rarr;</a></p>
  <p>Add these at the company where you manage <strong>{{ domain }}</strong>, then
     reload this page. Changes can take a few hours to show up. Click a value to
     select it. <code>@</code> means the domain itself.</p>
  {% if error %}<p class="missing"><strong>DKIM is not available yet:</strong>
     {{ error }}. Finish the mail server setup at
     <a href="https://mail.{{ domain }}/admin">mail.{{ domain }}</a> first; it
     creates the DKIM keys.</p>{% endif %}
  <p><strong>Do other services also send mail as {{ domain }}</strong> (a newsletter
     tool, Google, Microsoft)? Then add them to the SPF record and set up their
     DKIM first. With <code>-all</code> and <code>p=reject</code> their mail is
     refused. Starting with <code>p=none</code> only reports problems.</p>
  {% for title, rows in groups %}
  {% if rows %}
  <h2>{{ title }}</h2>
  <table>
    <tr><th>For</th><th>Type</th><th>Name</th><th>Value</th><th>Status</th></tr>
    {% for r in rows %}
    <tr>
      <td>{{ r.purpose }}</td><td>{{ r.type }}</td><td><code>{{ r.name }}</code></td>
      <td>{% if r.type == "MX" %}priority <code>{{ r.value.split()[0] }}</code>,
          server <code>{{ r.value.split()[1] }}</code>
          {% elif r.type == "SRV" %}{% set v = r.value.split() %}priority {{ v[0] }},
          weight {{ v[1] }}, port {{ v[2] }}, target <code>{{ v[3] }}</code>
          {% else %}<code>{{ r.value }}</code>{% endif %}</td>
      <td class="{{ r.status }}">
        {{ {"ok": "\u2714 correct", "missing": "\u2718 not found",
            "different": "\u2718 different", "unknown": "? could not check"}[r.status] }}
        {% if r.status == "different" %}<br><small>now: {{ r.live }}</small>{% endif %}</td>
    </tr>
    {% endfor %}
  </table>
  {% endif %}
  {% endfor %}
  <p>Reverse DNS (PTR) is set at your <em>server</em> provider, not at your domain
     provider. DMARC reports go to <code>postmaster@{{ domain }}</code>, so create
     that address in the mail server.</p>
</body></html>
"""


@app.get("/dns")
def dns_page():
    return render_template_string(
        DNS_PAGE, domain=DOMAIN,
        **dns_records.overview(DOMAIN, _get_key("STALWART_ADMIN_SECRET")))


@app.get("/health")
def health():
    return jsonify({"installed": installed()})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
