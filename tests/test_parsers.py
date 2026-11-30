"""Unit tests for Hub file parsers (XML v2 and JSON v3)."""

import pytest
from decimal import Decimal
from pathlib import Path
from backend.connector.parsers import (
    parse_file, parse_minor_cents, safe_decimal, ParseException
)
from backend.connector.models import ParsedBatch, ParsedShiftSummary, ParsedEODSummary

DATA_PKG = Path("Requirements/data_package/outbox")

def test_safe_decimal_and_normalization():
    # Normal numbers
    d, flagged, reason = safe_decimal("4.25")
    assert d == Decimal("4.25") and not flagged

    # OCR / typo normalization: '4O5' with letter O
    d, flagged, reason = safe_decimal("4O5")
    assert d == Decimal("405") and flagged
    assert "Normalized" in reason

def test_parse_minor_cents():
    d, flagged, _ = parse_minor_cents(465)
    assert d == Decimal("4.65")

    d, flagged, _ = parse_minor_cents("4O5")
    assert d == Decimal("4.05") and flagged

def test_parse_v2_xml_tlog():
    f = DATA_PKG / "TLOG_BL01_000001.xml"
    if not f.exists():
        pytest.skip("Source file not found")

    ftype, batch = parse_file(f)
    assert ftype == "TLOG"
    assert isinstance(batch, ParsedBatch)
    assert batch.store_id == "BL01"
    assert batch.business_date == "2026-10-01"
    assert batch.batch_seq == 1
    assert len(batch.transactions) == 40

    # Inspect first transaction
    tx = batch.transactions[0]
    assert tx.seq == 100001
    assert tx.type == "SALE"
    assert tx.status == "COMPLETED"
    assert tx.device_id == "R1"
    assert tx.total_amount == Decimal("4.11")

def test_parse_v3_json_tlog():
    f = DATA_PKG / "TLOG_BL01_000066.json"
    if not f.exists():
        pytest.skip("Source file not found")

    ftype, batch = parse_file(f)
    assert ftype == "TLOG"
    assert isinstance(batch, ParsedBatch)
    assert batch.store_id == "BL01"
    assert batch.business_date == "2026-10-10"
    assert batch.batch_seq == 66
    assert len(batch.transactions) == 48

    # Inspect first transaction
    tx = batch.transactions[0]
    assert tx.seq == 102050
    assert tx.total_amount == Decimal("14.44")
    assert tx.lines[0].dept_code == "13"  # Normalized from '013'

def test_parse_corrupt_file_raises_parse_exception():
    corrupt_f = DATA_PKG / "TLOG_BL02_000047.xml"
    if not corrupt_f.exists():
        pytest.skip("Corrupt file not found")

    with pytest.raises(ParseException):
        parse_file(corrupt_f)
