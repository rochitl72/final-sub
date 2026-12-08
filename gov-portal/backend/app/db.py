"""
gov-portal database layer.

DESIGN PRINCIPLE (mirrors backend/patch_engine.py's "additive overlay" rule
in the main DriveLegal app): this portal NEVER writes to the audited
drivelegal.db / drivelegal_source.db. That graph stays exactly as Task A
audited it. Everything an official does here — a correction, a brand-new
violation, a brand-new fine row — lands in this portal's OWN database as a
dated, sourced, attributed row. An approved submission becomes an
"approved_patches" row in the same shape as the main app's `data_patches`
table, so wiring it into the live chatbot later is a sync job, not a
schema migration.

Storage split:
  - reference/drivelegal_source.db  -> READ-ONLY SQLite copy of the audited
    graph, used only to show officials what already exists and to compute
    coverage stats. Never written to from this app, and deliberately NOT
    part of the Postgres migration below -- it is a point-in-time mirror,
    not live state this app owns.
  - Postgres (`DATABASE_URL`)       -> this app's own read/write store:
    users, audit_log, review_items (seeded once from review_queue.csv),
    submissions, approved_patches. This is the "data_audit_portal" database
    the portal's own tables live in.

A small `PGConnection` wrapper below makes a psycopg2 connection behave
like the sqlite3 connections this module used to return (`.execute(sql,
params)` with `?` placeholders, returning a cursor whose `.fetchone()` /
.fetchall()` give dict-like rows) so the router code written against
sqlite3 did not need a rewrite -- only this file and the two call sites
that relied on `cursor.lastrowid` (Postgres has no such thing; those two
inserts now use `RETURNING id` instead, which is the one real behavioral
difference callers needed to know about).
"""
import os
import json
import csv
import hashlib
import secrets
import sqlite3
try:
    import psycopg2
    import psycopg2.extras
except ImportError:      # SQLite-only installs (local demo) don't need it
    psycopg2 = None
from datetime import datetime, timezone
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

BASE_DIR = Path(__file__).resolve().parent.parent
REFERENCE_DB = BASE_DIR / "reference" / "drivelegal_source.db"
REVIEW_QUEUE_CSV = BASE_DIR / "reference" / "review_queue.csv"
LEDGER_JSON = BASE_DIR / "reference" / "ledger.json"

# Falls back to a local throwaway Postgres only if nothing is configured --
# real use always sets DATABASE_URL (see gov-portal/backend/.env.example).
# DATABASE_URL=postgresql://...  -> Postgres (production / server team).
# unset or sqlite:///path.db     -> SQLite file (local demo; default data/portal.db next to this backend).
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
USE_PG = DATABASE_URL.lower().startswith(("postgres://", "postgresql://"))
if DATABASE_URL.lower().startswith("sqlite:///"):
    SQLITE_PATH = Path(DATABASE_URL[len("sqlite:///"):]).expanduser()
else:
    SQLITE_PATH = BASE_DIR / "data" / "portal.db"


class Row(dict):
    """A query-result row that behaves like sqlite3.Row: supports both
    row["col"] (dict-style, what every router uses) and row[0] (positional,
    what a couple of COUNT(*) call sites use) on the same object, and
    dict(row) round-trips cleanly. psycopg2's own RealDictRow only supports
    the former, so router code written against sqlite3.Row would otherwise
    need a rewrite for every `fetchone()[0]`."""

    def __init__(self, columns, values):
        super().__init__(zip(columns, values))
        self._values = list(values)

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return dict.__getitem__(self, key)


class _CursorWrapper:
    def __init__(self, raw_cursor):
        self._cur = raw_cursor

    def _wrap(self, row):
        if row is None:
            return None
        cols = [d[0] for d in self._cur.description]
        return Row(cols, row)

    def fetchone(self):
        return self._wrap(self._cur.fetchone())

    def fetchall(self):
        return [self._wrap(r) for r in self._cur.fetchall()]

    def __getattr__(self, name):
        return getattr(self._cur, name)


class PGConnection:
    """Makes a psycopg2 connection usable exactly like the sqlite3.Connection
    this module used to hand out: `.execute(sql_with_question_marks, params)`
    returns a cursor whose `.fetchone()` / `.fetchall()` give rows that
    support both `row["col"]` and `row[0]`, so router code written against
    sqlite3 did not need to change."""

    def __init__(self, raw):
        self._raw = raw

    def execute(self, sql, params=()):
        cur = self._raw.cursor()
        cur.execute(sql.replace("?", "%s"), tuple(params))
        return _CursorWrapper(cur)

    def executemany(self, sql, seq_of_params):
        cur = self._raw.cursor()
        cur.executemany(sql.replace("?", "%s"), seq_of_params)
        return cur

    def executescript(self, sql):
        cur = self._raw.cursor()
        cur.execute(sql)
        self._raw.commit()

    def commit(self):
        self._raw.commit()

    def rollback(self):
        self._raw.rollback()

    def close(self):
        self._raw.close()

STATE_NAMES = {
    "AN": "Andaman & Nicobar Islands", "AP": "Andhra Pradesh", "AR": "Arunachal Pradesh",
    "AS": "Assam", "BR": "Bihar", "CH": "Chandigarh", "CG": "Chhattisgarh",
    "DN": "Dadra & Nagar Haveli and Daman & Diu", "DL": "Delhi", "GA": "Goa",
    "GJ": "Gujarat", "HR": "Haryana", "HP": "Himachal Pradesh", "JK": "Jammu & Kashmir",
    "JH": "Jharkhand", "KA": "Karnataka", "KL": "Kerala", "LA": "Ladakh",
    "LD": "Lakshadweep", "MP": "Madhya Pradesh", "MH": "Maharashtra", "MN": "Manipur",
    "ML": "Meghalaya", "MZ": "Mizoram", "NL": "Nagaland", "OD": "Odisha",
    "PY": "Puducherry", "PB": "Punjab", "RJ": "Rajasthan", "SK": "Sikkim",
    "TN": "Tamil Nadu", "TS": "Telangana", "TR": "Tripura", "UP": "Uttar Pradesh",
    "UK": "Uttarakhand", "WB": "West Bengal",
}

# The state this demo focuses on doing properly, end to end, per the plan's
# recommendation (claude/task-c-data-portal-plan.md, open question 1).
FOCUS_STATE = "TN"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SQLiteConnection:
    """Same surface as PGConnection, over a SQLite file (rows support row["col"] and row[0])."""

    def __init__(self, raw):
        self._raw = raw

    def execute(self, sql, params=()):
        cur = self._raw.execute(sql, tuple(params))
        return _CursorWrapper(cur)

    def executemany(self, sql, seq_of_params):
        return self._raw.executemany(sql, seq_of_params)

    def executescript(self, sql):
        sql = sql.replace("SERIAL PRIMARY KEY", "INTEGER PRIMARY KEY AUTOINCREMENT")
        self._raw.executescript(sql)

    def commit(self):
        self._raw.commit()

    def rollback(self):
        self._raw.rollback()

    def close(self):
        self._raw.close()


def get_portal_conn():
    if USE_PG:
        if psycopg2 is None:
            raise RuntimeError("DATABASE_URL is Postgres but psycopg2 is not installed")
        return PGConnection(psycopg2.connect(DATABASE_URL))
    SQLITE_PATH.parent.mkdir(parents=True, exist_ok=True)
    raw = sqlite3.connect(str(SQLITE_PATH), timeout=15, check_same_thread=False)
    raw.execute("PRAGMA foreign_keys=ON")
    raw.execute("PRAGMA journal_mode=WAL")
    return SQLiteConnection(raw)


def get_reference_conn() -> sqlite3.Connection:
    """Read-only connection to the audited source graph. Never write here."""
    uri = f"file:{REFERENCE_DB}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def hash_password(password: str, salt: str = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000)
    return f"{salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, _ = stored.split("$", 1)
    except ValueError:
        return False
    return secrets.compare_digest(hash_password(password, salt), stored)


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL,
    email TEXT,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('contributor','approver','central_admin')),
    state_code TEXT,                 -- jurisdiction; NULL for central_admin
    district_code TEXT,              -- optional narrower jurisdiction
    designation TEXT,                -- e.g. "RTO, Chennai South"
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    last_login_at TEXT
);

CREATE TABLE IF NOT EXISTS audit_log (
    id SERIAL PRIMARY KEY,
    user_id INTEGER,
    username TEXT NOT NULL,
    action TEXT NOT NULL,            -- login, submit, approve, reject, create_entry, create_user, ...
    entity_type TEXT,                -- review_item | submission | user
    entity_id TEXT,
    detail_json TEXT,
    at TEXT NOT NULL
);

-- Seeded once from data/audit/review_queue.csv (the Task A audit's own
-- paper prototype of this exact workflow). The first 11 columns are the
-- audit's findings; the rest were deliberately left blank for a human
-- reviewer -- that blank is this table's workflow state.
CREATE TABLE IF NOT EXISTS review_items (
    id SERIAL PRIMARY KEY,
    priority INTEGER,
    impact_cells INTEGER,
    status TEXT,                     -- original audit verdict: contradicted / unverified / ...
    node_id TEXT,
    field TEXT,
    kind TEXT,
    subject TEXT,
    jurisdiction TEXT,
    state_code TEXT,                 -- derived from jurisdiction/node_id for filtering
    current_value TEXT,
    why_it_failed TEXT,
    where_to_look TEXT,
    -- workflow fields an official fills in:
    workflow_status TEXT NOT NULL DEFAULT 'open',  -- open | submitted | approved | rejected
    assigned_to INTEGER REFERENCES users(id)
);

-- Every correction AND every brand-new addition (a missed violation, a
-- missed fine row, a missed local alias/phrasing) goes through here as one
-- unified, sourced, reviewable unit of work.
CREATE TABLE IF NOT EXISTS submissions (
    id SERIAL PRIMARY KEY,
    review_item_id INTEGER REFERENCES review_items(id),  -- NULL for a fresh addition
    submission_type TEXT NOT NULL,   -- correction | new_violation | new_fine | new_alias | new_provision
    state_code TEXT,
    district_code TEXT,
    payload_json TEXT NOT NULL,      -- the actual field values being proposed
    statutory_ceiling_flag TEXT,     -- set by server-side guardrail check, not the submitter
    provenance_instrument TEXT,      -- e.g. "G.O. (2D) No. 14" / gazette notification
    provenance_date TEXT,            -- date of that instrument
    provenance_source_url TEXT,
    provenance_quote TEXT,           -- short verbatim quote from the source
    submitted_by INTEGER NOT NULL REFERENCES users(id),
    submitted_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',  -- pending | approved | rejected | changes_requested
    reviewed_by INTEGER REFERENCES users(id),
    reviewed_at TEXT,
    review_note TEXT
);

-- An approved submission is mirrored here in the exact shape of the main
-- app's backend/patch_engine.py `data_patches` table, so promoting it into
-- the live chatbot is a straight row copy, not new code.
CREATE TABLE IF NOT EXISTS approved_patches (
    id SERIAL PRIMARY KEY,
    submission_id INTEGER NOT NULL REFERENCES submissions(id),
    state_code TEXT,
    violation_code TEXT,
    vehicle_class TEXT,
    patch_type TEXT,
    old_fine_first TEXT,
    old_fine_repeat TEXT,
    new_fine_first TEXT,
    new_fine_repeat TEXT,
    imprisonment_days TEXT,
    effective_date TEXT,
    rule_summary TEXT,
    source_url TEXT,
    source_domain TEXT,
    approved_by INTEGER REFERENCES users(id),
    approved_at TEXT,
    patch_hash TEXT
);

CREATE INDEX IF NOT EXISTS idx_review_items_state ON review_items(state_code);
CREATE INDEX IF NOT EXISTS idx_review_items_status ON review_items(workflow_status);
CREATE INDEX IF NOT EXISTS idx_submissions_state ON submissions(state_code);
CREATE INDEX IF NOT EXISTS idx_submissions_status ON submissions(status);
"""


def _derive_state_code(jurisdiction: str, node_id: str) -> str:
    if jurisdiction and jurisdiction.startswith("India (central)"):
        return None
    if jurisdiction:
        for code, name in STATE_NAMES.items():
            if name.lower() in jurisdiction.lower():
                return code
    if node_id:
        for prefix in ("city:", "district:", "state:"):
            if node_id.startswith(prefix):
                tail = node_id[len(prefix):]
                if tail[:2].upper() in STATE_NAMES:
                    return tail[:2].upper()
    return None


def init_db(seed_demo_users: bool = True) -> dict:
    """Create schema if missing and seed review_items once from the CSV.
    Idempotent: safe to call on every app startup."""
    conn = get_portal_conn()
    pre_existing = conn.execute(
        "SELECT 1 FROM information_schema.tables WHERE table_name = 'users'" if USE_PG
        else "SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'"
    ).fetchone()
    fresh = pre_existing is None
    conn.executescript(SCHEMA)
    conn.commit()

    count = conn.execute("SELECT COUNT(*) FROM review_items").fetchone()[0]
    seeded_rows = 0
    if count == 0 and REVIEW_QUEUE_CSV.exists():
        with open(REVIEW_QUEUE_CSV, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows = []
            for r in reader:
                state_code = _derive_state_code(r.get("jurisdiction", ""), r.get("node_id", ""))
                rows.append((
                    int(r["priority"]) if r.get("priority") else None,
                    int(r["impact_cells"]) if r.get("impact_cells") else None,
                    r.get("status") or None,
                    r.get("node_id") or None,
                    r.get("field") or None,
                    r.get("kind") or None,
                    r.get("subject") or None,
                    r.get("jurisdiction") or None,
                    state_code,
                    r.get("current_value") or None,
                    r.get("why_it_failed") or None,
                    r.get("where_to_look") or None,
                ))
            conn.executemany(
                """INSERT INTO review_items
                   (priority, impact_cells, status, node_id, field, kind, subject,
                    jurisdiction, state_code, current_value, why_it_failed, where_to_look)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                rows,
            )
            conn.commit()
            seeded_rows = len(rows)

    users_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    created_users = []
    if users_count == 0 and seed_demo_users:
        demo_users = [
            ("central.admin", "Central Admin (demo)", "central@example.gov.in",
             "ChangeMe123!", "central_admin", None, None, "MoRTH Data Cell (demo seed account)"),
            ("tn.rto.chennai", "R. Kumaraswamy", "rto.chennai@example.gov.in",
             "ChangeMe123!", "contributor", "TN", "CHN", "RTO, Chennai (South)"),
            ("tn.transport.commr", "S. Lakshmi Priya", "commr.transport@example.gov.in",
             "ChangeMe123!", "approver", "TN", None, "Deputy Transport Commissioner, Tamil Nadu"),
        ]
        for username, full_name, email, pw, role, state, district, desig in demo_users:
            conn.execute(
                """INSERT INTO users (username, full_name, email, password_hash, role,
                                       state_code, district_code, designation, active, created_at)
                   VALUES (?,?,?,?,?,?,?,?,1,?)""",
                (username, full_name, email, hash_password(pw), role, state, district, desig, now_iso()),
            )
            created_users.append(username)
        conn.commit()

    conn.close()
    return {"fresh": fresh, "seeded_review_items": seeded_rows, "seeded_users": created_users}


def log_action(conn, user_id, username, action, entity_type=None, entity_id=None, detail: dict = None):
    conn.execute(
        """INSERT INTO audit_log (user_id, username, action, entity_type, entity_id, detail_json, at)
           VALUES (?,?,?,?,?,?,?)""",
        (user_id, username, action, entity_type, str(entity_id) if entity_id is not None else None,
         json.dumps(detail or {}), now_iso()),
    )
