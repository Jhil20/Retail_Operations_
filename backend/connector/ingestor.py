"""Ingestion engine: idempotent loading, audit logging, quarantine handling."""

import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Dict, Any, Tuple

from backend.connector.parsers import parse_file, ParseException
from backend.connector.validator import ReferenceCache, validate_transaction
from backend.connector.models import (
    ParsedBatch, ParsedShiftSummary, ParsedEODSummary,
    ParsedChangeAck, ParsedChangeReject
)
from backend.db.seed import seed_pricelist_file

def ingest_file(conn, file_path: Path, cache: ReferenceCache) -> Dict[str, Any]:
    """
    Ingests a single file into the database idempotently.
    Returns audit summary dict: {
        'file_name': ..., 'status': ..., 'accepted': ..., 'duplicates': ..., 'flagged': ...
    }
    """
    file_name = file_path.name
    now_iso = datetime.now().isoformat()

    # 1. Check if whole file was already processed with ACCEPTED status
    existing_audit = conn.execute(
        "SELECT status FROM import_audit_logs WHERE file_name = ?", (file_name,)
    ).fetchone()
    if existing_audit and existing_audit["status"] in ("ACCEPTED", "DUPLICATE_SKIPPED"):
        return {
            "file_name": file_name,
            "status": "DUPLICATE_SKIPPED",
            "records_accepted": 0,
            "duplicates_skipped": 0,
            "rows_flagged": 0,
            "message": "File previously imported and recorded in audit log."
        }

    # 2. Attempt parse
    try:
        file_type, parsed_obj = parse_file(file_path)
    except ParseException as e:
        # Quarantine the file
        reason = str(e)
        preview = ""
        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                preview = f.read(1000)
        except Exception:
            pass

        conn.execute("""
            INSERT OR REPLACE INTO quarantine_records (file_name, file_path, quarantined_at, reason, raw_content_preview)
            VALUES (?, ?, ?, ?, ?)
        """, (file_name, str(file_path), now_iso, reason, preview))

        conn.execute("""
            INSERT OR REPLACE INTO import_audit_logs (
                file_name, file_path, file_format, file_type, store_id, business_date,
                imported_at, status, records_accepted, duplicates_skipped, rows_flagged, error_message
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (file_name, str(file_path), "UNKNOWN", "CORRUPT", None, None, now_iso, "QUARANTINED", 0, 0, 0, reason))

        return {
            "file_name": file_name,
            "status": "QUARANTINED",
            "records_accepted": 0,
            "duplicates_skipped": 0,
            "rows_flagged": 0,
            "error": reason
        }

    # 3. Handle by parsed object type
    format_str = "JSON_V3" if file_path.suffix.lower() == ".json" else "XML_V2"

    if file_type == "TLOG" and isinstance(parsed_obj, ParsedBatch):
        return _ingest_tlog(conn, parsed_obj, file_path, format_str, cache, now_iso)
    elif file_type == "SHIFT" and isinstance(parsed_obj, ParsedShiftSummary):
        return _ingest_shift(conn, parsed_obj, file_path, format_str, now_iso)
    elif file_type == "EOD" and isinstance(parsed_obj, ParsedEODSummary):
        return _ingest_eod(conn, parsed_obj, file_path, format_str, now_iso)
    elif file_type == "ACK" and isinstance(parsed_obj, ParsedChangeAck):
        return _ingest_ack(conn, parsed_obj, file_path, format_str, cache, now_iso)
    elif file_type == "REJ" and isinstance(parsed_obj, ParsedChangeReject):
        return _ingest_rej(conn, parsed_obj, file_path, format_str, now_iso)
    elif file_type == "PRICELIST":
        seed_pricelist_file(conn, file_path)
        cache.load(conn)
        store_id = parsed_obj.attrib.get("storeId", "")
        conn.execute("""
            INSERT OR REPLACE INTO import_audit_logs (
                file_name, file_path, file_format, file_type, store_id, business_date,
                imported_at, status, records_accepted, duplicates_skipped, rows_flagged
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (file_name, str(file_path), format_str, "PRICELIST", store_id, None, now_iso, "ACCEPTED", 1, 0, 0))
        return {
            "file_name": file_name, "status": "ACCEPTED", "records_accepted": 1,
            "duplicates_skipped": 0, "rows_flagged": 0
        }
    else:
        conn.execute("""
            INSERT OR REPLACE INTO import_audit_logs (
                file_name, file_path, file_format, file_type, imported_at, status
            ) VALUES (?, ?, ?, ?, ?, ?)
        """, (file_name, str(file_path), format_str, file_type, now_iso, "ACCEPTED"))
        return {
            "file_name": file_name, "status": "ACCEPTED", "records_accepted": 0,
            "duplicates_skipped": 0, "rows_flagged": 0
        }

def _ingest_tlog(conn, batch: ParsedBatch, file_path: Path, format_str: str, cache: ReferenceCache, now_iso: str) -> Dict[str, Any]:
    file_name = file_path.name
    accepted = 0
    duplicates = 0
    flagged = 0

    for tx in batch.transactions:
        # Idempotency check: does transaction (store_id, seq) already exist?
        exists = conn.execute(
            "SELECT 1 FROM transactions WHERE store_id = ? AND seq = ?",
            (tx.store_id, tx.seq)
        ).fetchone()

        if exists:
            duplicates += 1
            continue

        # Validate master references
        validate_transaction(tx, cache)
        if tx.is_flagged:
            flagged += 1

        flag_reasons_str = "; ".join(tx.flag_reasons) if tx.flag_reasons else None

        # Insert transaction
        cur = conn.execute("""
            INSERT INTO transactions (
                store_id, seq, type, status, device_id, staff_id, shift_no,
                started_at, ended_at, business_date, batch_seq, format_version,
                file_source, original_seq, net_amount, tax_amount, gift_card_loads,
                total_amount, is_flagged, flag_reasons
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            tx.store_id, tx.seq, tx.type, tx.status, tx.device_id, tx.staff_id, tx.shift_no,
            tx.started_at, tx.ended_at, tx.business_date, tx.batch_seq, tx.format_version,
            tx.file_source, tx.original_seq, tx.net_amount, tx.tax_amount, tx.gift_card_loads,
            tx.total_amount, 1 if tx.is_flagged else 0, flag_reasons_str
        ))
        tx_id = cur.lastrowid

        # Insert lines
        for line in tx.lines:
            conn.execute("""
                INSERT INTO transaction_lines (
                    transaction_id, line_no, line_type, item_code, variant,
                    description, dept_code, qty, unit_price, amount, tax_group,
                    taxable_amount, status, extra_data, is_flagged, flag_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                tx_id, line.line_no, line.line_type, line.item_code, line.variant,
                line.description, line.dept_code, line.qty, line.unit_price, line.amount,
                line.tax_group, line.taxable_amount, line.status,
                json.dumps(line.extra_data) if line.extra_data else None,
                1 if line.is_flagged else 0, line.flag_reason
            ))

            # Record VOID line event
            if line.line_type == "ITEM" and line.status == "VOID":
                conn.execute("""
                    INSERT INTO events (
                        store_id, business_date, transaction_id, seq, event_type,
                        device_id, staff_id, timestamp, amount, details
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    tx.store_id, tx.business_date, tx_id, tx.seq, "VOID_LINE",
                    tx.device_id, tx.staff_id, tx.ended_at, line.amount,
                    f"Line {line.line_no}: {line.description or line.item_code} voided"
                ))

        # Record transaction-level events
        if tx.status == "CANCELLED":
            conn.execute("""
                INSERT INTO events (
                    store_id, business_date, transaction_id, seq, event_type,
                    device_id, staff_id, timestamp, amount, details
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                tx.store_id, tx.business_date, tx_id, tx.seq, "CANCELLED_TRANSACTION",
                tx.device_id, tx.staff_id, tx.ended_at, tx.net_amount,
                f"Transaction {tx.seq} cancelled"
            ))
        elif tx.type == "REFUND":
            conn.execute("""
                INSERT INTO events (
                    store_id, business_date, transaction_id, seq, event_type,
                    device_id, staff_id, timestamp, amount, details
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                tx.store_id, tx.business_date, tx_id, tx.seq, "REFUND",
                tx.device_id, tx.staff_id, tx.ended_at, tx.net_amount,
                f"Refund on original sale {tx.original_seq or 'unknown'}"
            ))
        elif tx.type == "NO_SALE":
            conn.execute("""
                INSERT INTO events (
                    store_id, business_date, transaction_id, seq, event_type,
                    device_id, staff_id, timestamp, amount, details
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                tx.store_id, tx.business_date, tx_id, tx.seq, "NO_SALE",
                tx.device_id, tx.staff_id, tx.ended_at, Decimal("0.00"),
                "Cash drawer opened without sale"
            ))
        elif tx.type == "CASH_DROP":
            drop_amt = Decimal("0.00")
            for l in tx.lines:
                if l.line_type == "CASH_DROP": drop_amt += l.amount
            conn.execute("""
                INSERT INTO events (
                    store_id, business_date, transaction_id, seq, event_type,
                    device_id, staff_id, timestamp, amount, details
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                tx.store_id, tx.business_date, tx_id, tx.seq, "CASH_DROP",
                tx.device_id, tx.staff_id, tx.ended_at, drop_amt,
                f"Cash drop to safe: ${drop_amt}"
            ))

        accepted += 1

    status_str = "ACCEPTED"
    if accepted == 0 and duplicates > 0:
        status_str = "DUPLICATE_SKIPPED"
    elif accepted > 0 and duplicates > 0:
        status_str = "PARTIALLY_ACCEPTED"

    conn.execute("""
        INSERT OR REPLACE INTO import_audit_logs (
            file_name, file_path, file_format, file_type, store_id, business_date,
            imported_at, status, records_accepted, duplicates_skipped, rows_flagged
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        file_name, str(file_path), format_str, "TLOG", batch.store_id,
        batch.business_date, now_iso, status_str, accepted, duplicates, flagged
    ))

    return {
        "file_name": file_name,
        "status": status_str,
        "records_accepted": accepted,
        "duplicates_skipped": duplicates,
        "rows_flagged": flagged
    }

def _ingest_shift(conn, shift: ParsedShiftSummary, file_path: Path, format_str: str, now_iso: str) -> Dict[str, Any]:
    file_name = file_path.name
    # Calculate expected cash for the shift from transactions:
    # opening_float + cash tenders (net of change; refunds are negative) - cash drops
    row = conn.execute("""
        SELECT
            COALESCE(SUM(CASE WHEN tl.line_type = 'TENDER' AND json_extract(tl.extra_data, '$.type') = 'CASH' THEN tl.amount ELSE 0 END), 0) as cash_tenders,
            COALESCE(SUM(CASE WHEN tl.line_type = 'CASH_DROP' AND tl.status = 'OK' THEN tl.amount ELSE 0 END), 0) as cash_drops
        FROM transactions t
        JOIN transaction_lines tl ON t.id = tl.transaction_id
        WHERE t.store_id = ? AND t.business_date = ? AND t.shift_no = ? AND t.status = 'COMPLETED'
    """, (shift.store_id, shift.business_date, shift.shift_no)).fetchone()

    cash_tenders = Decimal(str(row["cash_tenders"])) if row else Decimal("0.00")
    cash_drops = Decimal(str(row["cash_drops"])) if row else Decimal("0.00")
    expected_cash = shift.opening_float + cash_tenders - cash_drops
    variance = shift.counted_cash - expected_cash

    conn.execute("""
        INSERT OR REPLACE INTO shift_summaries (
            store_id, business_date, shift_no, closed_at, opening_float,
            counted_cash, expected_cash, cash_variance, file_source, raw_data
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        shift.store_id, shift.business_date, shift.shift_no, shift.closed_at,
        shift.opening_float, shift.counted_cash, expected_cash, variance,
        file_name, json.dumps(shift.raw_data)
    ))

    conn.execute("""
        INSERT OR REPLACE INTO import_audit_logs (
            file_name, file_path, file_format, file_type, store_id, business_date,
            imported_at, status, records_accepted, duplicates_skipped, rows_flagged
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        file_name, str(file_path), format_str, "SHIFT", shift.store_id,
        shift.business_date, now_iso, "ACCEPTED", 1, 0, 0
    ))

    return {
        "file_name": file_name, "status": "ACCEPTED", "records_accepted": 1,
        "duplicates_skipped": 0, "rows_flagged": 0
    }

def _ingest_eod(conn, eod: ParsedEODSummary, file_path: Path, format_str: str, now_iso: str) -> Dict[str, Any]:
    file_name = file_path.name
    conn.execute("""
        INSERT OR REPLACE INTO eod_summaries (
            store_id, business_date, closed_at, transactions_count,
            net_sales, tax, gift_card_loads, grand_total, file_source, raw_data
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        eod.store_id, eod.business_date, eod.closed_at, eod.transactions_count,
        eod.net_sales, eod.tax, eod.gift_card_loads, eod.grand_total,
        file_name, json.dumps(eod.raw_data)
    ))

    conn.execute("""
        INSERT OR REPLACE INTO import_audit_logs (
            file_name, file_path, file_format, file_type, store_id, business_date,
            imported_at, status, records_accepted, duplicates_skipped, rows_flagged
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        file_name, str(file_path), format_str, "EOD", eod.store_id,
        eod.business_date, now_iso, "ACCEPTED", 1, 0, 0
    ))

    return {
        "file_name": file_name, "status": "ACCEPTED", "records_accepted": 1,
        "duplicates_skipped": 0, "rows_flagged": 0
    }

def _ingest_ack(conn, ack: ParsedChangeAck, file_path: Path, format_str: str, cache: ReferenceCache, now_iso: str) -> Dict[str, Any]:
    file_name = file_path.name
    # Update price_changes record
    items_data = [
        {"code": r.code, "variant": r.variant, "action": r.action, "result": r.result, "error_code": r.error_code, "message": r.message}
        for r in ack.item_results
    ]

    conn.execute("""
        UPDATE price_changes
        SET status = ?, items_data = ?
        WHERE change_id = ?
    """, (ack.result, json.dumps(items_data), ack.change_id))

    # For applied items, if we know the new price, update items table
    cache.load(conn)

    conn.execute("""
        INSERT OR REPLACE INTO import_audit_logs (
            file_name, file_path, file_format, file_type, store_id, imported_at, status
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (file_name, str(file_path), format_str, "ACK", ack.store_id, now_iso, "ACCEPTED"))

    return {
        "file_name": file_name, "status": "ACCEPTED", "records_accepted": len(ack.item_results),
        "duplicates_skipped": 0, "rows_flagged": 0
    }

def _ingest_rej(conn, rej: ParsedChangeReject, file_path: Path, format_str: str, now_iso: str) -> Dict[str, Any]:
    file_name = file_path.name
    conn.execute("""
        UPDATE price_changes
        SET status = 'REJECTED', error_code = ?, message = ?
        WHERE change_id = ?
    """, (rej.error_code, rej.message, rej.change_id))

    conn.execute("""
        INSERT OR REPLACE INTO import_audit_logs (
            file_name, file_path, file_format, file_type, store_id, imported_at, status, error_message
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (file_name, str(file_path), format_str, "REJ", rej.store_id, now_iso, "ACCEPTED", f"{rej.error_code}: {rej.message}"))

    return {
        "file_name": file_name, "status": "ACCEPTED", "records_accepted": 1,
        "duplicates_skipped": 0, "rows_flagged": 0
    }
