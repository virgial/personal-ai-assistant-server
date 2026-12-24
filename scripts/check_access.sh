#!/usr/bin/env bash
# Prove that nothing is readable without logging in. Run after every change to
# nginx, compose or image versions, and once after installing.
# Usage: ./scripts/check_access.sh   (HTTPS_PORT=443 on this machine)
set -euo pipefail
cd "$(dirname "$0")/.."
domain=$(sed -n 's/^PRIMARY_DOMAIN=//p' .env)
port=${HTTPS_PORT:-443}
failed=0

expect() { # expect "CODES" HOST PATH [curl options]
  local codes=$1 host=$2.$domain path=$3 code
  shift 3
  code=$(curl -sk -m 30 -o /dev/null -w '%{http_code}' "$@" \
    --resolve "$host:$port:127.0.0.1" "https://$host:$port$path") || true
  if [[ " $codes " == *" $code "* ]]; then
    echo "ok    $code $host$path"
  else
    echo "FAIL  $code $host$path (expected $codes)"
    failed=1
  fi
}

# No session, no content
expect 401 search /
expect 401 search "/search?q=test"
expect 401 manage /
expect 401 manage /install
expect 401 manage /settings
expect 401 manage /updates
expect 401 manage /dns
expect "302 401" docs /
expect "401 403" docs /api/documents/
# /jmap/session itself is public by design, but must not list any account
expect 401 mail /jmap/ -H 'Content-Type: application/json' \
  -d '{"using":["urn:ietf:params:jmap:core"],"methodCalls":[["Core/echo",{},"c"]]}'
session=$(curl -sk -m 30 --resolve "mail.$domain:$port:127.0.0.1" \
  "https://mail.$domain:$port/jmap/session")
if [[ $session == *'"accounts":{}'* ]]; then
  echo "ok    mail.$domain/jmap/session lists no accounts"
else
  echo "FAIL  mail.$domain/jmap/session is not empty: ${session:0:200}"
  failed=1
fi
expect 401 mail /dav/cal/
expect 401 mcp /api/mcp -X POST
expect "302 307 401" mcp /accounts
expect 401 mcp /api/accounts
expect "401 403" auth /management/v1/users/_search -X POST
# Features that hand out data by link are closed
expect 403 docs /share/x
expect 403 docs //share/x
expect 403 docs /%73hare/x
expect 403 mcp /api/attachments/x
for path in /book /book/x/y /poll /poll/x /video/x /rsvp /calendar/rsvp \
  /api/booking/x /api/poll/x /api/rsvp; do
  expect 403 mail "$path"
done
for path in /book /poll /api/booking-pages /api/meeting-polls /api/metrics; do
  expect 403 webmail "$path"
done

# Nobody can create their own account
data=$(sed -n 's/^DATA_DIR=//p' .env)
token=$(cat "$data/zitadel-pat/login/login-client.pat")
settings=$(curl -sk -m 30 -H "Authorization: Bearer $token" \
  --resolve "auth.$domain:$port:127.0.0.1" \
  "https://auth.$domain:$port/v2/settings/login?ctx.instance=true")
# ZITADEL leaves out fields that are false, so first check for a real answer
if [[ $settings == *passwordCheckLifetime* && $settings != *'"allowRegister":true'* ]]; then
  echo "ok    ZITADEL self-registration is off"
else
  echo "FAIL  ZITADEL self-registration is on or unknown: ${settings:0:200}"
  failed=1
fi

# Security headers on a sample hostname
headers=$(curl -sk -m 30 -D - -o /dev/null -u x:x \
  --resolve "manage.$domain:$port:127.0.0.1" "https://manage.$domain:$port/")
for h in Strict-Transport-Security X-Frame-Options X-Content-Type-Options; do
  if grep -iq "^$h:" <<<"$headers"; then
    echo "ok    header $h present"
  else
    echo "FAIL  header $h missing"
    failed=1
  fi
done

[ "$failed" = 0 ] && echo "Everything requires a login." || echo "Access check FAILED" >&2
exit "$failed"
