"""Database connection and lifecycle utilities with exact Decimal support."""

import sqlite3
from decimal import Decimal
from contextlib import contextmanager
from pathlib import Path
from backend.config import DB_PATH

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"

# Register exact Decimal adapter and converter for SQLite
sqlite3.register_adapter(Decimal, lambda d: str(d))
sqlite3.register_converter("DECIMAL", lambda b: Decimal(b.decode("utf-8")))

def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    """Creates a configured SQLite connection with exact Decimal types."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(db_path),
        check_same_thread=False,
        timeout=30.0,
        detect_types=sqlite3.PARSE_DECLTYPES
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn

def init_db(db_path: Path = DB_PATH) -> None:
    """Executes schema.sql to ensure all tables and indexes exist."""
    conn = get_connection(db_path)
    try:
        with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
            conn.executescript(f.read())
        conn.commit()
    finally:
        conn.close()

@contextmanager
def get_db(db_path: Path = DB_PATH):
    """Context manager for database connections."""
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
