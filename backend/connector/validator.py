"""Validation engine to detect unknown references and flag rows for audit."""

import sqlite3
from typing import Set, Tuple
from backend.connector.models import ParsedTransaction

class ReferenceCache:
    """Caches known master data to perform ultra-fast in-memory validation."""
    def __init__(self, conn: sqlite3.Connection):
        self.devices: Set[Tuple[str, str]] = set()
        self.staff: Set[Tuple[str, str]] = set()
        self.departments: Set[Tuple[str, str]] = set()
        self.items: Set[Tuple[str, str, str]] = set()
        self.load(conn)

    def load(self, conn: sqlite3.Connection):
        # Devices
        for r in conn.execute("SELECT store_id, device_id FROM devices"):
            self.devices.add((r["store_id"], r["device_id"]))
        # Staff
        for r in conn.execute("SELECT store_id, staff_id FROM staff"):
            self.staff.add((r["store_id"], r["staff_id"]))
        # Departments
        for r in conn.execute("SELECT store_id, code FROM departments"):
            self.departments.add((r["store_id"], r["code"]))
        # Items
        for r in conn.execute("SELECT store_id, item_code, variant FROM items"):
            self.items.add((r["store_id"], r["item_code"], r["variant"]))

def validate_transaction(tx: ParsedTransaction, cache: ReferenceCache) -> None:
    """
    Validates a transaction against master references.
    Flags rows for review if references are unknown without dropping the record.
    """
    store_id = tx.store_id

    # 1. Device check
    if (store_id, tx.device_id) not in cache.devices:
        tx.is_flagged = True
        tx.flag_reasons.append(f"Unknown device '{tx.device_id}' for store {store_id}")

    # 2. Staff check (0 is unattended kiosk)
    if tx.staff_id != "0" and (store_id, tx.staff_id) not in cache.staff:
        tx.is_flagged = True
        tx.flag_reasons.append(f"Unknown staff id '{tx.staff_id}' for store {store_id}")

    # 3. Lines check
    for line in tx.lines:
        if line.line_type == "ITEM":
            # Department check
            if line.dept_code and (store_id, line.dept_code) not in cache.departments:
                line.is_flagged = True
                reason = f"Unknown department '{line.dept_code}'"
                line.flag_reason = f"{line.flag_reason}; {reason}" if line.flag_reason else reason
                tx.is_flagged = True
                tx.flag_reasons.append(reason)

            # Item check
            if line.item_code and line.variant:
                if (store_id, line.item_code, line.variant) not in cache.items:
                    line.is_flagged = True
                    reason = f"Unknown item '{line.item_code}/{line.variant}' ({line.description or 'No desc'})"
                    line.flag_reason = f"{line.flag_reason}; {reason}" if line.flag_reason else reason
                    tx.is_flagged = True
                    tx.flag_reasons.append(reason)
