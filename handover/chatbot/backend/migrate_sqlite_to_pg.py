#!/usr/bin/env python3
"""
One-off copy of DriveLegal's live store from SQLite (data/chats.db) to Postgres.

    export DL_DATABASE_URL=postgresql://user:pass@127.0.0.1:5432/drive_legal
    python3 migrate_sqlite_to_pg.py [--sqlite data/chats.db] [--dry-run]

Safe to re-run: rows already present are skipped (ON CONFLICT DO NOTHING), the
SQLite file is only ever opened read-only, and it prints a per-table count
check at the end. Exit code 1 if any table's counts differ.
"""
import argparse, os, sqlite3, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# FK order: users, sessions before messages.
TABLES = [
    ("users", "id"),
    ("sessions", "id"),
    ("messages", "id"),
    ("data_patches", "id"),
    ("scrape_cache", "url"),
    ("update_log", "id"),
]
SERIAL = {"messages", "update_log"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sqlite", default=str(Path(__file__).resolve().parent / "data" / "chats.db"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    url = os.environ.get("DL_DATABASE_URL")
    if not url:
        print("Set DL_DATABASE_URL first."); return 2
    src_path = Path(args.sqlite)
    if not src_path.exists():
        print(f"No SQLite file at {src_path}"); return 2

    # Creating the schema = importing the modules that own it, with the env var set.
    import persistence, auth, patch_engine  # noqa: F401  (creates/updates tables in Postgres)
    persistence.get_chat_store()
    import psycopg2, psycopg2.extras

    src = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    dst = psycopg2.connect(url)
    dst.autocommit = False
    cur = dst.cursor()
    bad = 0
    try:
        for table, pk in TABLES:
            has = src.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
            if not has:
                print(f"{table:14s} (not in SQLite, skipped)"); continue
            scols = [r[1] for r in src.execute(f"PRAGMA table_info({table})")]
            cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name=%s", (table,))
            pcols = {r[0] for r in cur.fetchall()}
            cols = [c for c in scols if c in pcols]
            rows = [tuple(r[c] for c in cols) for r in src.execute(f"SELECT {', '.join(cols)} FROM {table} ORDER BY {pk}")]
            n_src = len(rows)
            if not args.dry_run and rows:
                sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES %s ON CONFLICT DO NOTHING"
                psycopg2.extras.execute_values(cur, sql, rows, page_size=500)
                if table in SERIAL:
                    cur.execute(f"SELECT setval(pg_get_serial_sequence('{table}','id'), COALESCE((SELECT MAX(id) FROM {table}),1), true)")
            cur.execute(f"SELECT COUNT(*) FROM {table}")
            n_dst = cur.fetchone()[0]
            ok = (n_dst >= n_src) if not args.dry_run else True
            bad += 0 if ok else 1
            print(f"{table:14s} sqlite={n_src:6d}  postgres={n_dst:6d}  {'OK' if ok else 'MISMATCH'}")
        if args.dry_run:
            dst.rollback(); print("dry run: nothing written")
        else:
            dst.commit()
    except Exception:
        dst.rollback(); raise
    finally:
        src.close(); dst.close()
    print("DONE" if not bad else "FAILED: count mismatch"); return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
