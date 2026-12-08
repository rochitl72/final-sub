#!/usr/bin/env bash
# Dump the live chat/account store from Postgres into dump/. Usage: DL_DATABASE_URL=... bash dump.sh
set -e; cd "$(dirname "$0")"; : "${DL_DATABASE_URL:?set DL_DATABASE_URL}"
pg_dump --schema-only --no-owner "$DL_DATABASE_URL" > dump/schema.sql
pg_dump --data-only  --no-owner "$DL_DATABASE_URL" > dump/data.sql
echo "wrote dump/schema.sql dump/data.sql"
