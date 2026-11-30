"""Tests for connector idempotency and duplicate transaction prevention."""

import sqlite3
import pytest
from pathlib import Path
from backend.db.database import get_db, init_db
from backend.db.seed import seed_master_data
from backend.connector.validator import ReferenceCache
from backend.connector.ingestor import ingest_file

DATA_PKG = Path("Requirements/data_package/outbox")

@pytest.fixture
def test_db(tmp_path):
    db_file = tmp_path / "test_ops.db"
    init_db(db_file)
    seed_master_data(db_file)
    return db_file

def test_file_level_idempotency(test_db):
    f = DATA_PKG / "TLOG_BL01_000001.xml"
    if not f.exists():
        pytest.skip("Source file not found")

    with get_db(test_db) as conn:
        cache = ReferenceCache(conn)

        # 1. First Ingestion
        res1 = ingest_file(conn, f, cache)
        assert res1["status"] == "ACCEPTED"
        assert res1["records_accepted"] == 40
        assert res1["duplicates_skipped"] == 0

        # Verify DB count
        count1 = conn.execute("SELECT COUNT(*) as c FROM transactions WHERE store_id = 'BL01'").fetchone()["c"]
        assert count1 == 40

        # 2. Second Ingestion of exact same file
        res2 = ingest_file(conn, f, cache)
        assert res2["status"] == "DUPLICATE_SKIPPED"
        assert res2["records_accepted"] == 0

        # Verify DB count remains exactly 40
        count2 = conn.execute("SELECT COUNT(*) as c FROM transactions WHERE store_id = 'BL01'").fetchone()["c"]
        assert count2 == 40

def test_transaction_level_overlapping_batches(test_db):
    """
    Tests overlapping batches (e.g. TLOG_BL01_000032.xml and TLOG_BL01_000033.xml
    which share sequence numbers 101023, 101024, 101025, 101026).
    """
    f32 = DATA_PKG / "TLOG_BL01_000032.xml"
    f33 = DATA_PKG / "TLOG_BL01_000033.xml"
    if not f32.exists() or not f33.exists():
        pytest.skip("Overlapping source files not found")

    with get_db(test_db) as conn:
        cache = ReferenceCache(conn)

        # Ingest batch 32
        res32 = ingest_file(conn, f32, cache)
        assert res32["status"] == "ACCEPTED"
        initial_count = res32["records_accepted"]

        # Ingest batch 33 (contains overlapping transactions)
        res33 = ingest_file(conn, f33, cache)
        assert res33["status"] == "PARTIALLY_ACCEPTED"
        assert res33["duplicates_skipped"] == 4  # The 4 overlapping txs
        assert res33["records_accepted"] > 0

        # Verify no duplicate sequence numbers exist in transactions table
        dup_check = conn.execute("""
            SELECT seq, COUNT(*) as c
            FROM transactions
            WHERE store_id = 'BL01'
            GROUP BY seq
            HAVING c > 1
        """).fetchall()
        assert len(dup_check) == 0, "Duplicate transactions were inserted!"
