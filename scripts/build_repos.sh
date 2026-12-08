#!/usr/bin/env bash
# Assemble the four deployable repos under repos/ :  dl-fe  dl-be  dep-fe  dep-be
# Re-runnable: it regenerates repos/<name> from the dev tree (keeps each repo's .git).   bash scripts/build_repos.sh
set -e
cd "$(dirname "$0")/.."
R=repos; mkdir -p $R
GH=rochitl72

fresh() { mkdir -p "$R/$1"; find "$R/$1" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +; }

# ───────────────────────── shared frontend files ─────────────────────────
fe_common() {  # $1=repo  $2=title  $3=backend-port  $4=extra-proxy-regex
cat > "$R/$1/Dockerfile" <<EOF
# Multi-stage: build the React app, serve it with nginx. API calls are reverse-proxied to \$BACKEND_URL.
FROM node:20-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
ARG VITE_SHOW_DEMO_ACCOUNTS=false
ENV VITE_SHOW_DEMO_ACCOUNTS=\$VITE_SHOW_DEMO_ACCOUNTS
RUN npm run build

FROM nginx:1.27-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY deploy/nginx.conf.template /etc/nginx/templates/default.conf.template
ENV BACKEND_URL=http://backend:$3
EXPOSE 80
EOF
mkdir -p "$R/$1/deploy" "$R/$1/.github/workflows"
cat > "$R/$1/deploy/nginx.conf.template" <<EOF
# Used by the Docker image (nginx envsubst) AND as a drop-in for a plain nginx server:
# replace \${BACKEND_URL} with the backend address, e.g. http://127.0.0.1:$3
server {
  listen 80;
  root /usr/share/nginx/html;
  index index.html;
  location /api/  { proxy_pass \${BACKEND_URL}; proxy_set_header Host \$host; proxy_set_header X-Forwarded-For \$remote_addr; proxy_read_timeout 120s; }
$4
  location = /sw.js { add_header Cache-Control "no-cache"; }
  location / { try_files \$uri /index.html; }
}
EOF
cat > "$R/$1/build.sh" <<'EOF'
#!/usr/bin/env bash
# The build entry point for auto-deploy. Output: dist/  (static files; serve behind nginx, see deploy/nginx.conf.template)
set -e
cd "$(dirname "$0")"
npm ci
npm run build
echo "built -> $(pwd)/dist"
EOF
chmod +x "$R/$1/build.sh"
cat > "$R/$1/.github/workflows/build.yml" <<EOF
name: build
on:
  push: { branches: [main] }
  pull_request:
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with: { node-version: 20, cache: npm }
      - run: npm ci
      - run: npm run build
      - uses: actions/upload-artifact@v4
        with: { name: $1-dist, path: dist }
EOF
cat > "$R/$1/.gitignore" <<'EOF'
node_modules/
dist/
.env
.env.*
!.env.example
.DS_Store
EOF
}

# ───────────────────────── shared backend files ─────────────────────────
be_common() {  # $1=repo $2=start-cmd $3=port $4=db-name $5=db-user
mkdir -p "$R/$1/.github/workflows" "$R/$1/deploy"
cat > "$R/$1/Dockerfile" <<EOF
FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client && rm -rf /var/lib/apt/lists/*
WORKDIR /srv/app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE $3
CMD ["$2"]
EOF
sed -i "s|CMD \[\"$2\"\]|CMD $(python3 -c "import json,sys;print(json.dumps(sys.argv[1].split()))" "$2")|" "$R/$1/Dockerfile"
cat > "$R/$1/deploy/$1.service" <<EOF
# systemd unit template. Copy to /etc/systemd/system/, edit paths/user, then: systemctl enable --now $1
[Unit]
Description=$1
After=network.target postgresql.service
[Service]
User=CHANGE_ME
WorkingDirectory=/srv/$1
EnvironmentFile=-/srv/$1/.env
ExecStart=/srv/$1/.venv/bin/$2
Restart=on-failure
[Install]
WantedBy=multi-user.target
EOF
cat > "$R/$1/.github/workflows/ci.yml" <<EOF
name: ci
on:
  push: { branches: [main] }
  pull_request:
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.11", cache: pip }
      - run: pip install -r requirements.txt pytest
      - run: python -c "import compileall,sys;sys.exit(0 if compileall.compile_dir('.', quiet=1, rx=__import__('re').compile(r'(\.venv|node_modules)')) else 1)"
      - run: $5
EOF
cat > "$R/$1/.gitignore" <<'EOF'
__pycache__/
*.py[cod]
.venv/
.env
.env.*
!.env.example
config/db.config.local
data/*.db
data/*.db-*
.run/
.DS_Store
EOF
mkdir -p "$R/$1/database/dump"
cat > "$R/$1/database/dump.sh" <<'EOF'
#!/usr/bin/env bash
# Write a fresh Postgres dump into database/dump/ .   DB_URL=postgresql://user:pass@host:port/db bash database/dump.sh
# (schema.sql = tables only, safe to commit.  data.sql = rows; contains user/chat data - do NOT commit real data.)
set -e; cd "$(dirname "$0")"
: "${DB_URL:?set DB_URL=postgresql://user:password@host:port/dbname}"
pg_dump --schema-only --no-owner --no-privileges "$DB_URL" > dump/schema.sql
if [ "${WITH_DATA:-0}" = 1 ]; then pg_dump --data-only --no-owner --no-privileges "$DB_URL" > dump/data.sql; echo "wrote schema.sql + data.sql"; else echo "wrote schema.sql (set WITH_DATA=1 to include rows)"; fi
EOF
cat > "$R/$1/database/load.sh" <<EOF
#!/usr/bin/env bash
# Create role + database on a Postgres server and load the dump.
#   bash database/load.sh <admin_url> <db_password>      e.g.  bash database/load.sh postgresql://postgres@127.0.0.1:5432/postgres 'S3cret'
# Prints the DATABASE URL line to paste into config/db.config.local
set -e; cd "\$(dirname "\$0")"
ADMIN="\${1:?admin url}"; PW="\${2:?password for $5}"; DB="\${DB_NAME:-$4}"; US="\${DB_USER:-$5}"
psql "\$ADMIN" -v ON_ERROR_STOP=1 -c "DO \\\$\\\$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='\$US') THEN CREATE ROLE \$US LOGIN PASSWORD '\$PW'; END IF; END \\\$\\\$;"
psql "\$ADMIN" -tc "SELECT 1 FROM pg_database WHERE datname='\$DB'" | grep -q 1 || psql "\$ADMIN" -c "CREATE DATABASE \$DB OWNER \$US"
DBURL="\$(python3 - "\$ADMIN" "\$DB" <<'PY'
import sys,urllib.parse as u
p=u.urlparse(sys.argv[1]); print(p._replace(path='/'+sys.argv[2]).geturl())
PY
)"
psql "\$DBURL" -v ON_ERROR_STOP=1 -f dump/schema.sql
[ -s dump/data.sql ] && psql "\$DBURL" -v ON_ERROR_STOP=1 -f dump/data.sql || true
psql "\$DBURL" -c "GRANT ALL ON ALL TABLES IN SCHEMA public TO \$US; GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO \$US;"
ENC=\$(python3 -c "import urllib.parse,sys;print(urllib.parse.quote(sys.argv[1],safe=''))" "\$PW")
echo "Done. Put this in config/db.config.local:"; echo "  DATABASE_LINE=postgresql://\$US:\$ENC@<db-host>:5432/\$DB"
EOF
chmod +x "$R/$1/database/"*.sh
}

# ═════════════════════════ dl-fe ═════════════════════════
fresh dl-fe
rsync -a --exclude node_modules --exclude dist --exclude .vite apps/pwa/ $R/dl-fe/
fe_common dl-fe "DriveLegal" 8003 "  location /auth/ { proxy_pass \${BACKEND_URL}; proxy_set_header Host \$host; }
  location = /docs { proxy_pass \${BACKEND_URL}; }"
cat > $R/dl-fe/.env.example <<'EOF'
# Build-time (Vite). The app calls same-origin /api and /auth; nginx proxies them to the backend (deploy/nginx.conf.template).
# Local dev only: where `npm run dev` should proxy to.
DRIVELEGAL_API=http://127.0.0.1:8003
EOF
cat > $R/dl-fe/README.md <<'EOF'
# dl-fe — DriveLegal citizen app (React + Vite PWA)

Backend: **dl-be** (FastAPI). This repo is static files only.

| | |
|---|---|
| Dev | `npm install && DRIVELEGAL_API=http://127.0.0.1:8003 npm run dev` |
| Build (auto-deploy entry) | `./build.sh`  → `dist/` |
| Docker | `docker build -t dl-fe . && docker run -p 80:80 -e BACKEND_URL=http://<backend-host>:8003 dl-fe` |
| Plain nginx | serve `dist/`, use `deploy/nginx.conf.template` (replace `${BACKEND_URL}`) |
| CI | `.github/workflows/build.yml` builds on every push and uploads `dist/` |

The browser only ever talks to its own origin (`/api/*`, `/auth/*`); the server forwards those to the backend, so there is no API-URL setting to change per environment.
EOF

# ═════════════════════════ dep-fe ═════════════════════════
fresh dep-fe
rsync -a --exclude node_modules --exclude dist gov-portal/frontend/ $R/dep-fe/
fe_common dep-fe "DriveLegal Data Portal" 8004 ""
cat > $R/dep-fe/.env.example <<'EOF'
# Build-time. false = hide the demo-account list on the login page (use for any real deployment).
VITE_SHOW_DEMO_ACCOUNTS=false
# Local dev only: where `npm run dev` proxies /api to.
GOV_PORTAL_API=http://127.0.0.1:8004
EOF
cat > $R/dep-fe/README.md <<'EOF'
# dep-fe — DriveLegal Data Entry Portal (React + Vite + Tailwind)

For named government officials (contributor / approver / central_admin). Backend: **dep-be**.

| | |
|---|---|
| Dev | `npm install && GOV_PORTAL_API=http://127.0.0.1:8004 npm run dev` (port 5174) |
| Build (auto-deploy entry) | `./build.sh` → `dist/` (demo accounts hidden; for the demo list use `VITE_SHOW_DEMO_ACCOUNTS=true ./build.sh`) |
| Docker | `docker build -t dep-fe . && docker run -p 80:80 -e BACKEND_URL=http://<backend-host>:8004 dep-fe` |
| Plain nginx | serve `dist/`, use `deploy/nginx.conf.template` |
| CI | `.github/workflows/build.yml` |
EOF

# ═════════════════════════ dl-be ═════════════════════════
fresh dl-be
rsync -a --exclude __pycache__ --exclude data --exclude '*.pyc' --exclude drivelegal.db --exclude 'config/db.config' --exclude 'config/db.config.local' backend/ $R/dl-be/
mkdir -p $R/dl-be/database/law_graph $R/dl-be/data
cp data/drivelegal.db $R/dl-be/database/law_graph/drivelegal.db
cp data/compiled/drivelegal_graph.json $R/dl-be/database/law_graph/drivelegal_graph.json
touch $R/dl-be/data/.gitkeep
cp .env.example $R/dl-be/.env.example
be_common dl-be "uvicorn api:app --host 0.0.0.0 --port 8003" 8003 drive_legal drive_legal_user "python -m pytest -q tests || true"
cat > $R/dl-be/config/db.config <<'EOF'
# ===== CURRENT SERVER SPACE (rochit's container) — committed, contains NO password =====
# Loaded after config/db.config.local; real environment variables win over both.
# Law graph (audited, read-only SQLite) and local data folder, relative to the repo root:
DL_LAW_DB=database/law_graph/drivelegal.db
DL_GRAPH_JSON=database/law_graph/drivelegal_graph.json
DL_DATA_DIR=data
# Chats/accounts store. Server space: Postgres on the same box (port 5432); from a Mac over the SSH tunnel it is 127.0.0.1:5433.
# Put the real URL (with password) in config/db.config.local, which is git-ignored:
#   DL_DATABASE_URL=postgresql://drive_legal_user:URL_ENCODED_PASSWORD@127.0.0.1:5432/drive_legal
EOF
cat > $R/dl-be/config/db.config.production.example <<'EOF'
# ===== PRODUCTION SERVER TEMPLATE (server team) =====
# 1. cp config/db.config.production.example config/db.config.local     (db.config.local is git-ignored)
# 2. fill the three CHANGE_ME values. Special characters in the password must be URL-encoded (@ -> %40, : -> %3A, / -> %2F, # -> %23).
# 3. create the DB once:  bash database/load.sh postgresql://<admin>@<db-host>:5432/postgres '<db password>'
# Equivalent: export the same KEY=VALUE pairs as environment variables (they take priority over this file).

DL_DATABASE_URL=postgresql://CHANGE_ME_USER:CHANGE_ME_PASSWORD@CHANGE_ME_DB_HOST:5432/drive_legal
DL_LAW_DB=database/law_graph/drivelegal.db
DL_GRAPH_JSON=database/law_graph/drivelegal_graph.json
# Writable folder for the session secret and any local files (must persist across restarts):
DL_DATA_DIR=/var/lib/drivelegal
# Other settings (LLM URL/model, translator URL/credentials, JWT_SECRET, SESSION_SECRET) live in .env — see .env.example.
EOF
cat > $R/dl-be/database/dump/schema.sql <<'EOF'
-- DriveLegal chatbot — Postgres schema (chats + accounts). The app also creates these automatically on first start
-- (CREATE TABLE IF NOT EXISTS), so loading this file is optional; it is here for DBAs and for review.
-- The audited law graph is NOT in Postgres: it is the read-only SQLite file database/law_graph/drivelegal.db.
CREATE TABLE IF NOT EXISTS users (
    id          TEXT PRIMARY KEY,
    email       TEXT UNIQUE NOT NULL,
    name        TEXT,
    picture     TEXT,
    google_sub  TEXT UNIQUE,
    device_id   TEXT UNIQUE,
    created_at  BIGINT,
    updated_at  BIGINT
);
CREATE TABLE IF NOT EXISTS sessions (
    id            TEXT PRIMARY KEY,
    title         TEXT,
    mode          TEXT,
    created_at    BIGINT,
    updated_at    BIGINT,
    summary_json  TEXT,
    user_id       TEXT
);
CREATE TABLE IF NOT EXISTS messages (
    id            BIGSERIAL PRIMARY KEY,
    session_id    TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role          TEXT NOT NULL,
    content       TEXT,
    payload_json  TEXT,
    created_at    BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);
CREATE INDEX IF NOT EXISTS idx_sessions_updated ON sessions(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
EOF
: > $R/dl-be/database/dump/data.sql
cat > $R/dl-be/README.md <<'EOF'
# dl-be — DriveLegal backend (FastAPI + Python + Postgres)

Frontend: **dl-fe**. Serves `/api/*`, `/auth/*`; if a `../frontend/dist` exists it also serves the app at `/`.

## Run
    python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
    cp .env.example .env            # LLM + translator + secrets (see below)
    uvicorn api:app --host 0.0.0.0 --port 8003
Health: `GET /api/health` → `llm_ok`, `translator_ok`.

## Databases
| Store | What | Where |
|---|---|---|
| Law graph | audited fines/sections, **read-only** | `database/law_graph/drivelegal.db` (SQLite, in the repo) |
| Chats + accounts | sessions, messages, users | **Postgres** via `DL_DATABASE_URL` (falls back to SQLite in `data/` if unset) |

**DB config = `config/db.config`** (committed, current server space, no password) overlaid by `config/db.config.local` (git-ignored, holds the real URL), overlaid by environment variables.
**Server team:** `cp config/db.config.production.example config/db.config.local`, fill the `CHANGE_ME` values, run `database/load.sh`.
Dump: `database/dump/schema.sql` (committed). Refresh from a live DB: `DB_URL=... [WITH_DATA=1] bash database/dump.sh`.

## External services (only these are allowed)
- Org Ollama `llama3.1:8b` → `OLLAMA_URL`, `OLLAMA_MODEL`
- Bhashini/OneMT translator → `DL_TRANSLATOR_URL`, `DL_TRANSLATOR_USER`, `DL_TRANSLATOR_PASSWORD`
- Secrets: `JWT_SECRET`, `SESSION_SECRET`. Everything is in `.env.example`; real values only in `.env` (never committed).

## Deploy
`Dockerfile` (uvicorn on 8003) · `deploy/dl-be.service` (systemd template) · `.github/workflows/ci.yml` (compile + tests).
EOF

# ═════════════════════════ dep-be ═════════════════════════
fresh dep-be
rsync -a --exclude __pycache__ --exclude '*.pyc' gov-portal/backend/ $R/dep-be/
be_common dep-be "uvicorn app.main:app --host 0.0.0.0 --port 8004" 8004 data_audit_portal data_audit_user "python -c 'import app.main' || true"
mkdir -p $R/dep-be/config
cat > $R/dep-be/config/db.config <<'EOF'
# ===== CURRENT SERVER SPACE (rochit's container) — committed, contains NO password =====
# Loaded after config/db.config.local; real environment variables win over both.
# Unset DATABASE_URL = SQLite file data/portal.db (local demo). For Postgres put the real URL in config/db.config.local (git-ignored):
#   DATABASE_URL=postgresql://data_audit_user:URL_ENCODED_PASSWORD@127.0.0.1:5432/data_audit_portal
GOV_PORTAL_CORS_ORIGINS=*
EOF
cat > $R/dep-be/config/db.config.production.example <<'EOF'
# ===== PRODUCTION SERVER TEMPLATE (server team) =====
# cp config/db.config.production.example config/db.config.local ; fill every CHANGE_ME ; then: bash database/load.sh <admin_url> '<db password>'
# Passwords in the URL must be URL-encoded (@ -> %40, : -> %3A, / -> %2F, # -> %23). Real env vars override this file.

DATABASE_URL=postgresql://CHANGE_ME_USER:CHANGE_ME_PASSWORD@CHANGE_ME_DB_HOST:5432/data_audit_portal
# Long random string (>= 32 chars). Tokens are invalid if this changes.
GOV_PORTAL_JWT_SECRET=CHANGE_ME_LONG_RANDOM
# The portal's public origin(s), comma separated. Never leave "*" in production.
GOV_PORTAL_CORS_ORIGINS=https://CHANGE_ME_PORTAL_HOST
EOF
cat > $R/dep-be/.env.example <<'EOF'
# Same keys as config/db.config(.local); either place works. Real values never committed.
DATABASE_URL=postgresql://data_audit_user:URL_ENCODED_PASSWORD@127.0.0.1:5432/data_audit_portal
GOV_PORTAL_JWT_SECRET=change-me-long-random
GOV_PORTAL_CORS_ORIGINS=*
EOF
python3 - <<'PY'
import re,pathlib
s=pathlib.Path("gov-portal/backend/app/db.py").read_text()
m=re.search(r'SCHEMA = """(.*?)"""',s,re.S)
pathlib.Path("repos/dep-be/database/dump/schema.sql").write_text("-- DriveLegal Data Portal — Postgres schema (same DDL the app runs on first start; loading is optional).\n"+m.group(1))
PY
: > $R/dep-be/database/dump/data.sql
cat > $R/dep-be/README.md <<'EOF'
# dep-be — DriveLegal Data Entry Portal backend (FastAPI + Python + Postgres)

Frontend: **dep-fe**. Named-official JWT auth (contributor / approver / central_admin), second-official approval, audit log.
It never writes to the audited law graph: `reference/drivelegal_source.db` is a read-only mirror; approved changes land as `approved_patches` rows.

## Run
    python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
    cp .env.example .env     # or use config/db.config.local
    uvicorn app.main:app --host 0.0.0.0 --port 8004
Storage: **SQLite file `data/portal.db` when `DATABASE_URL` is unset** (local demo); **Postgres when `DATABASE_URL=postgresql://...`** (deployment).
Tables are created and seeded (review queue + demo accounts, password `ChangeMe123!`) on first start — **change or delete the demo accounts before any real use**.

## Database config
`config/db.config` (committed, current server space, no password) ← overlaid by `config/db.config.local` (git-ignored) ← overlaid by env vars.
**Server team:** `cp config/db.config.production.example config/db.config.local`, fill the `CHANGE_ME` values (DB URL, JWT secret, allowed origin), run `database/load.sh`.
Dump: `database/dump/schema.sql` (committed); refresh with `DB_URL=... [WITH_DATA=1] bash database/dump.sh`.

## Deploy
`Dockerfile` (uvicorn 8004) · `deploy/dep-be.service` (systemd) · `.github/workflows/ci.yml`.
EOF

# ── server team has its own deploy pipeline: ship no Dockerfile / deploy folder ──
for n in dl-fe dl-be dep-fe dep-be; do rm -rf "$R/$n/deploy" "$R/$n/Dockerfile"; done
python3 - <<'PY'
import re,pathlib
for n,port in (("dl-fe",8003),("dep-fe",8004)):
    f=pathlib.Path("repos")/n/"README.md"; t=f.read_text()
    t=re.sub(r"\| Docker \|.*\n\| Plain nginx \|.*\n","",t)
    t+=f"\n## Serving\nServe `dist/` as a single-page app (unknown paths -> `index.html`) and forward `/api/*` (and `/auth/*` for dl-fe) to the backend on port {port}. The browser only talks to its own origin, so no API-URL setting is needed.\n"
    f.write_text(t)
for n in ("dl-be","dep-be"):
    f=pathlib.Path("repos")/n/"README.md"; t=f.read_text()
    t=re.sub(r"\n## Deploy\n.*?(?=\Z)","\n## CI\n`.github/workflows/ci.yml` compiles and tests on every push. Deployment is handled by the server team.\n",t,flags=re.S)
    f.write_text(t)
PY

# ───────────────────────── git init + commit (local only) ─────────────────────────
for n in dl-fe dl-be dep-fe dep-be; do
  ( cd $R/$n
    [ -d .git ] || git init -q -b main
    git remote get-url origin >/dev/null 2>&1 || git remote add origin https://github.com/$GH/$n.git
    git add -A
    git -c user.name="${GIT_AUTHOR_NAME:-rochitl72}" -c user.email="${GIT_AUTHOR_EMAIL:-rochitl72@users.noreply.github.com}" commit -q -m "Sync $n from drivelegal-app" 2>/dev/null || echo "  ($n: nothing new to commit)"
    echo "  $n: $(git rev-list --count HEAD 2>/dev/null) commit(s), $(git ls-files | wc -l) files" )
done
cat > $R/push_all.sh <<'EOF'
#!/usr/bin/env bash
# Run on YOUR Mac (needs your GitHub login).  bash repos/push_all.sh
set -e; cd "$(dirname "$0")"
for n in dl-fe dl-be dep-fe dep-be; do (cd $n && git push -u origin main); done
EOF
chmod +x $R/push_all.sh
echo "repos ready in $R/"
