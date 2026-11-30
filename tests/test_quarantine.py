"""Tests for quarantine handling of malformed/damaged files."""

import pytest
from pathlib import Path
from backend.db.database import get_db, init_db
from backend.connector.validator import ReferenceCache
from backend.connector.ingestor import ingest_file

DATA_PKG = Path("Requirements/data_package/outbox")

@pytest.fixture
def test_db(tmp_path):
    db_file = tmp_path / "test_ops.db"
    init_db(db_file)
    return db_file

def test_damaged_file_is_quarantined_cleanly(test_db):
    corrupt_f = DATA_PKG / "TLOG_BL02_000047.xml"
    if not corrupt_f.exists():
        pytest.skip("Corrupt file not found")

    with get_db(test_db) as conn:
        cache = ReferenceCache(conn)

        # Ingest corrupt file
        res = ingest_file(conn, corrupt_f, cache)
        assert res["status"] == "QUARANTINED"
        assert res["records_accepted"] == 0

        # Check quarantine record
        q_row = conn.execute(
            "SELECT * FROM quarantine_records WHERE file_name = ?", (corrupt_f.name,)
        ).fetchone()
        assert q_row is not None
        assert "unclosed token" in q_row["reason"]

        # Check audit log
        audit_row = conn.execute(
            "SELECT * FROM import_audit_logs WHERE file_name = ?", (corrupt_f.name,)
        ).fetchone()
        assert audit_row is not None
        assert audit_row["status"] == "QUARANTINED"
