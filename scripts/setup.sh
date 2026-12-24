#!/usr/bin/env bash
# Prepare everything that must exist before the first `docker compose up`:
# .env with all secrets, data directories, basic auth, nginx config and the
# TLS certificate. Safe to run again: existing values are never replaced.
#
# Usage: ./scripts/setup.sh                real install, asks a few questions
#        ./scripts/setup.sh --local        try it on your own computer
#        ./scripts/setup.sh --skip-certs   supply certs/live/<domain>/ yourself
# PRIMARY_DOMAIN, ADMIN_EMAIL and DATA_DIR may be set in the environment
# to avoid the questions.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077

skip_certs=
local_mode=
case "${1:-}" in
  "") ;;
  --skip-certs) skip_certs=1 ;;
  --local) local_mode=1; skip_certs=1 ;;
  *) echo "Usage: $0 [--local | --skip-certs]" >&2; exit 2 ;;
esac

die() { echo "Error: $*" >&2; exit 1; }
get() { sed -n "s/^$1=//p" .env | head -1; }
put() { # put KEY VALUE
  grep -q "^$1=" .env || { echo "$1=$2" >> .env; return; }
  KEY=$1 VALUE=$2 awk 'index($0, ENVIRON["KEY"] "=") == 1 { print ENVIRON["KEY"] "=" ENVIRON["VALUE"]; next } { print }' \
    .env > .env.tmp
  mv .env.tmp .env
}
fill() { [ -n "$(get "$1")" ] || put "$1" "$2"; }
ask() { # ask KEY QUESTION: environment first, then prompt with .env as default
  local value=${!1:-} current
  current=$(get "$1")
  if [ -z "$value" ]; then
    read -r -p "$2 [$current]: " value || die "$1 is not set"
  fi
  put "$1" "${value:-$current}"
}

docker compose version >/dev/null || die "Docker with Compose v2 is required"

if [ -n "$local_mode" ]; then
  # Browsers send every *.localhost name to this computer, without DNS
  export PRIMARY_DOMAIN=pai.localhost ADMIN_EMAIL=admin@pai.localhost DATA_DIR=./data
fi
if [ ! -f .env ]; then
  cp .env.example .env
  ask PRIMARY_DOMAIN "Primary domain"
  ask ADMIN_EMAIL "Admin e-mail (Let's Encrypt and ZITADEL login)"
  ask DATA_DIR "Data directory (block volume path, or ./data)"
fi
# From here on .env decides: compose would let exported values win over it.
unset PRIMARY_DOMAIN ADMIN_EMAIL DATA_DIR

domain=$(get PRIMARY_DOMAIN)
email=$(get ADMIN_EMAIL)
data=$(get DATA_DIR)
[[ $domain =~ ^[a-z0-9.-]+\.[a-z]+$ && $domain != example.com ]] ||
  die "PRIMARY_DOMAIN in .env must be your own domain in lowercase, not '$domain'"
[[ $email =~ ^[^[:space:]@]+@[^[:space:]@]+$ && $email != *@example.com ]] ||
  die "ADMIN_EMAIL in .env must be your own address, not '$email'"
[[ $data =~ ^(/|\./)[A-Za-z0-9_./-]+$ ]] ||
  die "DATA_DIR in .env must start with / or ./ and contain no spaces"

[ -z "$local_mode" ] || [ "$domain" = pai.localhost ] ||
  die "this folder is already set up for $domain; use a fresh clone for --local"

put PROJECT_DIR "$PWD"
for key in MANAGE_PASSWORD SEARCH_PASSWORD STALWART_ADMIN_SECRET PAPERLESS_ADMIN_PASSWORD; do
  fill "$key" "$(openssl rand -hex 16)"
done
for key in POSTGRES_PASSWORD ZITADEL_LOGIN_COOKIE_SECRET PAPERLESS_SECRET_KEY \
           ZITADEL_DB_PASSWORD IMAP_MCP_DB_PASSWORD PAPERLESS_DB_PASSWORD REDIS_PASSWORD; do
  fill "$key" "$(openssl rand -hex 32)"
done
# ZITADEL wants upper case, lower case, a digit and a symbol
fill ZITADEL_ADMIN_PASSWORD "Aa1-$(openssl rand -hex 16)"
# 16 bytes in hex = the exactly 32 characters ZITADEL requires
fill ZITADEL_MASTERKEY "$(openssl rand -hex 16)"
fill SERVICE_REALBASE64_32_AUTH "$(openssl rand -base64 32)"
fill SERVICE_REALBASE64_32_MCPMASTER "$(openssl rand -base64 32)"

# nginx workers do not run as root, so these must be world-readable
umask 022
mkdir -p nginx/auth
echo "admin:$(get MANAGE_PASSWORD | openssl passwd -apr1 -stdin)" > nginx/auth/manage
echo "search:$(get SEARCH_PASSWORD | openssl passwd -apr1 -stdin)" > nginx/auth/search
./scripts/render_nginx.sh

mkdir -p certs/stalwart nginx/certbot data \
  "$data"/{stalwart/etc,stalwart/data,bulwark,zitadel-pat/setup,zitadel-pat/login}
# These images do not run as root and cannot fix ownership themselves
docker compose run --rm --no-deps --user 0 --entrypoint chown stalwart \
  -R stalwart:stalwart /etc/stalwart /var/lib/stalwart
docker compose run --rm --no-deps --user 0 --entrypoint chown bulwark \
  -R nextjs /app/data

if [ -n "$local_mode" ]; then
  live=certs/live/$domain
  if [ ! -e "$live/fullchain.pem" ]; then
    mkdir -p "$live"
    openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj "/CN=$domain" \
      -addext "subjectAltName=DNS:*.$domain" \
      -keyout "$live/privkey.pem" -out "$live/fullchain.pem" 2>/dev/null
    docker compose run --rm --no-deps -e "RENEWED_LINEAGE=/etc/letsencrypt/live/$domain" \
      --entrypoint /deploy-hook.sh certbot
  fi
  # Only reachable from this computer, and containers trust the certificate
  cat > docker-compose.override.yml <<EOF
# Written by scripts/setup.sh --local
x-ca: &ca
  - ./$live/fullchain.pem:/local-ca.pem:ro
services:
  nginx:
    ports: !override ["127.0.0.1:80:80", "127.0.0.1:443:443"]
  stalwart:
    ports: !override ["127.0.0.1:465:465", "127.0.0.1:993:993"]
  certbot:
    profiles: [disabled]
  bulwark:
    environment: ["NODE_EXTRA_CA_CERTS=/local-ca.pem"]
    volumes: *ca
  imap-mcp:
    environment: ["NODE_EXTRA_CA_CERTS=/local-ca.pem"]
    volumes: *ca
  manage:
    environment: ["SSL_CERT_FILE=/local-ca.pem"]
    volumes: *ca
EOF
fi

if [ -z "$skip_certs" ] && [ ! -e "certs/live/$domain/fullchain.pem" ]; then
  echo "Requesting a certificate; DNS must point here and port 80 must be free."
  hosts=()
  for host in mail webmail mcp manage auth docs search; do
    hosts+=(-d "$host.$domain")
  done
  # nginx cannot start without a certificate, so certbot answers on port 80
  docker compose run --rm --no-deps -p 80:80 --entrypoint certbot certbot \
    certonly --standalone --cert-name "$domain" "${hosts[@]}" \
    --deploy-hook /deploy-hook.sh \
    --email "$email" --agree-tos --no-eff-email --non-interactive ||
    die "no certificate. Check DNS and the firewall, then run this script again."
fi

cat <<EOF

Ready. Next:
  1. docker compose up -d --build
  2. open https://manage.$domain/install
     user: admin   password: MANAGE_PASSWORD in .env
Then run ./scripts/check_access.sh to verify that everything needs a login.
All other passwords are in .env too. Keep a backup of that file.
EOF
