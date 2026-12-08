"""
config/db.py — the ONE place the backend learns where its databases live.

Everything is overridable by environment variables (or a `config/db.config` KEY=VALUE file, see
db.config.example), and defaults to the layout in this repo, so nothing needs editing for a normal run.

  DL_DATABASE_URL  live chat/auth store. Unset = SQLite file in DL_DATA_DIR. Set = Postgres
                   (postgresql://user:pass@host:5432/drive_legal — URL-encode the password).
  DL_DATA_DIR      folder for the SQLite chat store + session secret   (default: backend/data)
  DL_LAW_DB        read-only audited law graph, SQLite                  (default: <repo>/data/drivelegal.db)
  DL_GRAPH_JSON    compiled graph JSON used for grounding              (default: <repo>/data/compiled/drivelegal_graph.json)
"""
from __future__ import annotations

import os
from pathlib import Path

_BACKEND = Path(__file__).resolve().parent.parent
_REPO = _BACKEND.parent


def _load_file() -> None:
    """Read config/db.config.local (secrets, git-ignored) then config/db.config (committed). Real env vars win."""
    for name in ("db.config.local", "db.config"):
        f = Path(__file__).resolve().parent / name
        if not f.is_file():
            continue
        for line in f.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_file()


def _path(var: str, default: Path) -> Path:
    v = (os.environ.get(var) or "").strip()
    if not v:
        return default
    q = Path(v).expanduser()
    return q if q.is_absolute() else (_BACKEND / q).resolve()      # relative paths are relative to backend/


DATABASE_URL = (os.environ.get("DL_DATABASE_URL") or "").strip() or None
DATA_DIR = _path("DL_DATA_DIR", _BACKEND / "data")
LAW_DB = _path("DL_LAW_DB", _REPO / "data" / "drivelegal.db")
GRAPH_JSON = _path("DL_GRAPH_JSON", _REPO / "data" / "compiled" / "drivelegal_graph.json")
