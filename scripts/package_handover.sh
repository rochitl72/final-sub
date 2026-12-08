#!/usr/bin/env bash
# Assemble the hand-over layout for the CHATBOT (portal gets the same treatment later):
#   handover/chatbot/frontend   React PWA source + production build (dist/)
#   handover/chatbot/backend    API, scenario engine, config/db.py + db.config (the one DB config file)
#   handover/chatbot/database   law graph (read-only SQLite + JSON), dump/ (Postgres), load.sh
# The dev tree is untouched; this only copies. Run from the repo root:  bash scripts/package_handover.sh
set -e
cd "$(dirname "$0")/.."
OUT="handover/chatbot"; rm -rf "$OUT"; mkdir -p "$OUT/frontend" "$OUT/backend" "$OUT/database/law_graph" "$OUT/database/dump"

# frontend: sources + build, no node_modules
rsync -a --exclude node_modules --exclude .vite apps/pwa/ "$OUT/frontend/"
[ -f apps/pwa/dist/sw.js ] || echo "  ! apps/pwa/dist missing — run: (cd apps/pwa && npm install && npm run build) then re-run this script"

# backend: code only (no chat DB, caches, tests' temp data)
rsync -a --exclude __pycache__ --exclude 'data/' --exclude '*.db' --exclude 'config/db.config' backend/ "$OUT/backend/"
cp .env.example "$OUT/backend/.env.example"
cat > "$OUT/backend/config/db.config" <<'CFG'
# THE database configuration for this backend. Paths are relative to the backend/ folder.
DL_LAW_DB=../database/law_graph/drivelegal.db
DL_GRAPH_JSON=../database/law_graph/drivelegal_graph.json
DL_DATA_DIR=./data
# Postgres for chats/accounts (leave commented to use a local SQLite file in DL_DATA_DIR):
# DL_DATABASE_URL=postgresql://drive_legal_user:ENCODED_PASSWORD@127.0.0.1:5432/drive_legal
CFG
printf 'fastapi\nuvicorn\nhttpx\npsycopg2-binary\npydantic\n' > /dev/null   # real list is backend/requirements.txt (copied)

# database: law graph (read-only) + Postgres dump scripts
cp data/drivelegal.db "$OUT/database/law_graph/drivelegal.db"
cp data/compiled/drivelegal_graph.json "$OUT/database/law_graph/drivelegal_graph.json"
cat > "$OUT/database/dump.sh" <<'SH'
#!/usr/bin/env bash
# Dump the live chat/account store from Postgres into dump/. Usage: DL_DATABASE_URL=... bash dump.sh
set -e; cd "$(dirname "$0")"; : "${DL_DATABASE_URL:?set DL_DATABASE_URL}"
pg_dump --schema-only --no-owner "$DL_DATABASE_URL" > dump/schema.sql
pg_dump --data-only  --no-owner "$DL_DATABASE_URL" > dump/data.sql
echo "wrote dump/schema.sql dump/data.sql"
SH
cat > "$OUT/database/load.sh" <<'SH'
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
SH
chmod +x "$OUT/database/"*.sh

cat > "$OUT/README.md" <<'MD'
# DriveLegal chatbot — hand-over

    frontend/   React PWA. Build: `npm install && npm run build`  → dist/
    backend/    FastAPI. Run:  `pip install -r requirements.txt && uvicorn api:app --port 8003`
                The ONLY database config file: backend/config/db.config
    database/   law_graph/ (audited, read-only)  ·  dump/ (Postgres schema + data)  ·  load.sh / dump.sh

The backend serves the built frontend at `/` (it looks for ../frontend/dist or apps/pwa/dist).
External services: the org Ollama (OLLAMA_URL) and the Bhashini/OneMT translator (DL_TRANSLATOR_*), see backend/.env.example.
MD
echo "handover/chatbot ready"; du -sh "$OUT"/*
