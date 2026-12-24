#!/bin/sh
# Runs once, when the Postgres data directory is first created.
# ZITADEL creates its own database.
set -eu
for db in "$IMAP_MCP_DB" "$PAPERLESS_DB"; do
  createdb --username "$POSTGRES_USER" "$db"
done
