#!/usr/bin/env bash
# Create the database and load the dump into a local Postgres.
#   bash load.sh [dbname] [dbuser] [password-without-@:/#]
set -e; cd "$(dirname "$0")"
DB="${1:-drive_legal}"; USER_="${2:-drive_legal_user}"; PW="${3:?give a password with no @ : / # characters}"
psql -d postgres -v ON_ERROR_STOP=1 -c "DO \$\$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='$USER_') THEN CREATE ROLE $USER_ LOGIN PASSWORD '$PW'; END IF; END \$\$;"
psql -d postgres -tc "SELECT 1 FROM pg_database WHERE datname='$DB'" | grep -q 1 || createdb -O "$USER_" "$DB"
psql -d "$DB" -v ON_ERROR_STOP=1 -f dump/schema.sql
psql -d "$DB" -v ON_ERROR_STOP=1 -f dump/data.sql
ENC=$(python3 -c "import urllib.parse,sys;print(urllib.parse.quote(sys.argv[1],safe=''))" "$PW")
echo "Set in backend/config/db.config:  DL_DATABASE_URL=postgresql://$USER_:$ENC@127.0.0.1:5432/$DB"
