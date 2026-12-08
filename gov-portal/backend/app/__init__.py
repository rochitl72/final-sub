"""Loads config/db.config.local then config/db.config (KEY=VALUE) into the environment before anything reads it.
Real environment variables always win. See config/db.config.production.example for the server-team template."""
import os
from pathlib import Path

_CFG = Path(__file__).resolve().parent.parent / "config"
for _name in ("db.config.local", "db.config"):
    _f = _CFG / _name
    if _f.is_file():
        for _line in _f.read_text().splitlines():
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _k, _v = _line.split("=", 1)
                os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))
