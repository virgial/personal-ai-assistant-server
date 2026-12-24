#!/bin/sh
# Runs once, when the Postgres data directory is first created, as the
# superuser. Every service gets its own login role and a database it owns, so a
# compromise of one service cannot read another's data. The superuser password
# (POSTGRES_PASSWORD) is never given to a service.
set -eu

# ZITADEL creates and owns its own database, so its role only needs CREATEDB.
# CREATEDB does not grant access to databases owned by others.
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v pw="$ZITADEL_DB_PASSWORD" <<'SQL'
CREATE ROLE zitadel LOGIN CREATEDB PASSWORD :'pw';
SQL

owned_db() { # owned_db() ROLE PASSWORD DB
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    -v role="$1" -v pw="$2" -v db="$3" <<'SQL'
CREATE ROLE :"role" LOGIN PASSWORD :'pw';
CREATE DATABASE :"db" OWNER :"role";
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
SQL
}

owned_db imap_mcp  "$IMAP_MCP_DB_PASSWORD"  "$IMAP_MCP_DB"
owned_db paperless "$PAPERLESS_DB_PASSWORD" "$PAPERLESS_DB"
