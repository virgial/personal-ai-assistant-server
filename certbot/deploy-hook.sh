#!/bin/sh
# Runs after every issue/renewal. Stalwart runs as uid 2000 and cannot read
# certbot's root-only files, so give it its own copy.
set -eu
dest=/etc/letsencrypt/stalwart
mkdir -p "$dest"
cp -L "$RENEWED_LINEAGE/fullchain.pem" "$RENEWED_LINEAGE/privkey.pem" "$dest/"
chown -R 2000:2000 "$dest"
chmod 600 "$dest/privkey.pem"
