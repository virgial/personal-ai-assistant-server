#!/usr/bin/env bash
# Render nginx/conf.d/pai.conf.template -> pai.conf
# Usage: ./scripts/render_nginx.sh   (PRIMARY_DOMAIN from the environment or .env)
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -z "${PRIMARY_DOMAIN:-}" ] && [ -f .env ]; then
  PRIMARY_DOMAIN=$(sed -n 's/^PRIMARY_DOMAIN=//p' .env | head -1)
fi
: "${PRIMARY_DOMAIN:?set PRIMARY_DOMAIN or run scripts/setup.sh first}"
sed "s/\$primary_domain/${PRIMARY_DOMAIN}/g" \
  nginx/conf.d/pai.conf.template > nginx/conf.d/pai.conf
echo "Rendered nginx/conf.d/pai.conf for ${PRIMARY_DOMAIN}"
