"""Tests for End-of-Day reconciliation rules and shift cash balances."""

import pytest
from decimal import Decimal
from backend.db.database import get_db
from backend.reconciliation.engine import reconcile_store_day

def test_reconciliation_math_inconsistency():
    """Tests detection of internal hub arithmetic inconsistency on BL01 2026-10-04 (+10.00)."""
    with get_db() as conn:
        r = reconcile_store_day(conn, "BL01", "2026-10-04")
        assert not r["is_self_consistent"]
        assert r["status"] == "MISMATCH"
        assert "+10.00" in r["explanation"]

def test_reconciliation_voided_line_counted_in_eod():
    """Tests detection of voided item counted in Dept 21 on BL01 2026-10-06 (-6.49)."""
    with get_db() as conn:
        r = reconcile_store_day(conn, "BL01", "2026-10-06")
        assert r["status"] == "MISMATCH"
        assert "voided item line" in r["explanation"]
        assert "6.49" in r["explanation"]

def test_reconciliation_rogue_dept_90_gift_card():
    """Tests detection of rogue department 90 GIFT CARDS on BL02 2026-10-03 (-25.00)."""
    with get_db() as conn:
        r = reconcile_store_day(conn, "BL02", "2026-10-03")
        assert r["status"] == "MISMATCH"
        assert "Dept 90" in r["explanation"] or "GIFT CARDS" in r["explanation"]

def test_reconciliation_quarantined_file_causes_review_required():
    """Tests that missing transactions from quarantined batch 47 mark day as REVIEW_REQUIRED."""
    with get_db() as conn:
        r = reconcile_store_day(conn, "BL02", "2026-10-07")
        assert r["status"] == "REVIEW_REQUIRED"
        assert "quarantined" in r["explanation"].lower()

def test_reconciliation_matched_day():
    """Tests that a standard clean day reconciles with status MATCHED."""
    with get_db() as conn:
        r = reconcile_store_day(conn, "BL01", "2026-10-01")
        assert r["status"] == "MATCHED"
        assert r["is_self_consistent"]
