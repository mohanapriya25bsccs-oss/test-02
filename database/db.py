"""SQLite connection and initialization helpers."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from flask import Flask, current_app, g


def get_db() -> sqlite3.Connection:
    """Return a per-request SQLite connection with foreign keys enabled."""
    if "db" not in g:
        db_path = Path(current_app.config["DATABASE_PATH"])
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), detect_types=sqlite3.PARSE_DECLTYPES)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        g.db = conn
    return g.db


def close_db(_exc: BaseException | None = None) -> None:
    """Close the per-request database connection if open."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(app: Flask, seed_if_empty: bool = True) -> None:
    """Create tables from schema.sql and optionally seed sample data."""
    schema_path = Path(__file__).resolve().parent / "schema.sql"
    db_path = Path(app.config["DATABASE_PATH"])
    db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        conn.executescript(schema_path.read_text(encoding="utf-8"))
        conn.commit()
        if seed_if_empty:
            from database.seed import seed_database

            seed_database(conn)
    finally:
        conn.close()


def register_db_helpers(app: Flask) -> None:
    """Attach teardown handler to Flask app."""
    app.teardown_appcontext(close_db)
