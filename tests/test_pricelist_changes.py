"""Tests for Price List bulk update rules and change file generation."""

import pytest
from decimal import Decimal
from pathlib import Path
from backend.db.database import get_db, init_db
from backend.db.seed import seed_master_data
from backend.pricelist.manager import (
    calculate_bulk_price, generate_change_file, validate_item_for_hub
)
from simulator.hub_simulator import HubSimulator

@pytest.fixture
def test_env(tmp_path):
    db_file = tmp_path / "test_pl.db"
    init_db(db_file)
    seed_master_data(db_file)
    inbox = tmp_path / "inbox"
    outbox = tmp_path / "outbox"
    inbox.mkdir()
    outbox.mkdir()
    return db_file, inbox, outbox

def test_rounding_rules_end_in_9():
    # 4.25 + 5% = 4.4625 -> 4.46 -> end in 9 -> 4.49
    p = calculate_bulk_price(Decimal("4.25"), percent_change=5.0, rounding_mode="end_in_9")
    assert p == Decimal("4.49")

    # 1.95 + 5% = 2.0475 -> 2.05 -> end in 9 -> 2.09
    p2 = calculate_bulk_price(Decimal("1.95"), percent_change=5.0, rounding_mode="end_in_9")
    assert p2 == Decimal("2.09")

def test_spec_validation_rules(test_env):
    db_file, _, _ = test_env
    with get_db(db_file) as conn:
        # Rule E312: variant missing
        valid, code, msg = validate_item_for_hub(conn, "BL01", {
            "code": "200000001025", "variant": "", "action": "update", "price": 4.50
        })
        assert not valid and code == "E312"

        # Rule E315: description > 24 chars
        valid, code, msg = validate_item_for_hub(conn, "BL01", {
            "code": "085612000303", "variant": "000", "action": "update",
            "description": "Kombucha Ginger 16oz Super Long Description That Exceeds 24 Chars",
            "price": 3.99
        })
        assert not valid and code == "E315"

        # Rule E318: price <= 0.00
        valid, code, msg = validate_item_for_hub(conn, "BL01", {
            "code": "200000001025", "variant": "000", "action": "update", "price": -1.00
        })
        assert not valid and code == "E318"

def test_atomic_tmp_rename_protocol(test_env):
    db_file, inbox, outbox = test_env
    with get_db(db_file) as conn:
        res = generate_change_file(
            conn, "BL01",
            [{"code": "200000001025", "variant": "000", "action": "update", "price": 4.49}],
            inbox_dir=inbox
        )
        # Verify file exists as .xml and .tmp was cleaned up / renamed
        xml_file = inbox / res["file_name"]
        tmp_file = inbox / f"{res['change_id']}.tmp"
        assert xml_file.exists()
        assert not tmp_file.exists()

        # Let simulator process it
        sim = HubSimulator(outbox_dir=outbox, inbox_dir=inbox, store_id="BL01")
        sim.process_change_files_in_inbox()

        # Verify ACK was generated
        ack_file = outbox / f"ACK_BL01_{res['change_id']}.xml"
        assert ack_file.exists()
