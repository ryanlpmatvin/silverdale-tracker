"""Database access. SQLite for local dev, Postgres in prod via DATABASE_URL."""
import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = os.environ.get("DB_PATH", str(Path(__file__).resolve().parent.parent / "tracker.db"))
SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schema.sql"


def init_db():
    with get_conn() as conn:
        conn.executescript(SCHEMA_PATH.read_text())


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def audit(conn, actor: str, action: str, entity_type: str, entity_id=None,
          old_value=None, new_value=None):
    """Append-only audit entry. Never update or delete audit rows."""
    conn.execute(
        "INSERT INTO audit_log (actor, action, entity_type, entity_id, old_value, new_value) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (actor, action, entity_type, entity_id,
         json.dumps(old_value) if old_value is not None else None,
         json.dumps(new_value) if new_value is not None else None),
    )


def rows_to_dicts(rows):
    return [dict(r) for r in rows]
