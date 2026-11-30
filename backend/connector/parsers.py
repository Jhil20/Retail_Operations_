"""Parsers for Hub file formats: v2 (XML) and v3 (JSON)."""

import json
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Union, Tuple, Any, Optional

from backend.connector.models import (
    ParsedLine, ParsedTransaction, ParsedBatch,
    ParsedShiftSummary, ParsedEODSummary,
    ParsedChangeAck, ParsedChangeReject, ParsedItemResult
)

class ParseException(Exception):
    """Raised when a file cannot be parsed structurally."""
    pass

def safe_decimal(val: Any, default: str = "0.00") -> Tuple[Decimal, bool, Optional[str]]:
    """
    Safely converts input to Decimal.
    Returns (decimal_value, was_flagged, flag_reason).
    Handles OCR/typo errors like letter 'O' instead of '0' (e.g. '4O5').
    """
    if val is None or val == "":
        return Decimal(default), False, None
    if isinstance(val, (int, float)):
        return Decimal(str(val)), False, None
    val_str = str(val).strip()
    try:
        return Decimal(val_str), False, None
    except InvalidOperation:
        # Check for common substitution: 'O' or 'o' instead of '0'
        cleaned = val_str.replace("O", "0").replace("o", "0")
        try:
            d = Decimal(cleaned)
            return d, True, f"Normalized malformed numeric value '{val_str}' -> '{cleaned}'"
        except InvalidOperation:
            return Decimal(default), True, f"Unparseable numeric value '{val_str}', defaulted to {default}"

def parse_minor_cents(val: Any, default: int = 0) -> Tuple[Decimal, bool, Optional[str]]:
    """Converts minor units (integer cents) to Decimal dollars."""
    if val is None:
        return Decimal("0.00"), False, None
    if isinstance(val, int):
        return Decimal(val) / Decimal(100), False, None
    val_str = str(val).strip()
    try:
        cents = int(val_str)
        return Decimal(cents) / Decimal(100), False, None
    except ValueError:
        cleaned = val_str.replace("O", "0").replace("o", "0")
        try:
            cents = int(cleaned)
            return Decimal(cents) / Decimal(100), True, f"Normalized malformed minor cents '{val_str}' -> {cents}"
        except ValueError:
            return Decimal(default) / Decimal(100), True, f"Unparseable minor cents '{val_str}'"

def parse_tlog_v2_xml(root: ET.Element, file_name: str) -> ParsedBatch:
    """Parses a TransactionLog XML file (v2 format)."""
    store_id = root.attrib.get("storeId", "")
    business_date = root.attrib.get("businessDate", "")
    batch_seq = int(root.attrib.get("batchSeq", 0))
    format_version = root.attrib.get("formatVersion", "2.1")
    created_at = root.attrib.get("created", "")
    record_count = int(root.attrib.get("recordCount", 0))

    transactions = []
    for tx_el in root.findall("Transaction"):
        seq = int(tx_el.attrib.get("seq", 0))
        tx_type = tx_el.attrib.get("type", "SALE").upper()
        status = tx_el.attrib.get("status", "COMPLETED").upper()
        device_id = tx_el.attrib.get("device", "")
        staff_id = tx_el.attrib.get("staff", "0")
        shift_no = int(tx_el.attrib.get("shift", 1))
        started_at = tx_el.attrib.get("start", "")
        ended_at = tx_el.attrib.get("end", "")
        orig_seq_str = tx_el.attrib.get("originalSeq")
        original_seq = int(orig_seq_str) if orig_seq_str else None

        lines = []
        line_idx = 1
        flag_reasons = []

        # 1. ItemLines
        for item_el in tx_el.findall("ItemLine"):
            item_line_no = int(item_el.attrib.get("line", line_idx))
            item_code = item_el.attrib.get("itemCode")
            variant = item_el.attrib.get("variant", "000") if item_code else None
            desc = item_el.attrib.get("desc", "")
            dept = item_el.attrib.get("dept")
            item_status = item_el.attrib.get("status", "OK").upper()

            qty_d, q_flag, q_reason = safe_decimal(item_el.attrib.get("qty", "1"), "1")
            price_d, p_flag, p_reason = safe_decimal(item_el.attrib.get("unitPrice", "0.00"))
            amount_d, a_flag, a_reason = safe_decimal(item_el.attrib.get("amount", "0.00"))

            line_flagged = q_flag or p_flag or a_flag
            reasons = [r for r in [q_reason, p_reason, a_reason] if r]
            if line_flagged:
                flag_reasons.extend(reasons)

            lines.append(ParsedLine(
                line_no=item_line_no,
                line_type="ITEM",
                item_code=item_code,
                variant=variant,
                description=desc,
                dept_code=dept,
                qty=qty_d,
                unit_price=price_d,
                amount=amount_d,
                tax_group=item_el.attrib.get("taxGroup"),
                status=item_status,
                is_flagged=line_flagged,
                flag_reason="; ".join(reasons) if reasons else None
            ))
            line_idx += 1

        # 2. GiftCardLines
        for gc_el in tx_el.findall("GiftCardLine"):
            gc_line_no = int(gc_el.attrib.get("line", line_idx))
            action = gc_el.attrib.get("action", "LOAD").upper()
            card_last4 = gc_el.attrib.get("cardLast4", "")
            gc_amt, gc_flag, gc_reason = safe_decimal(gc_el.attrib.get("amount", "0.00"))
            if gc_flag: flag_reasons.append(gc_reason)

            lines.append(ParsedLine(
                line_no=gc_line_no,
                line_type="GIFT_CARD",
                amount=gc_amt,
                extra_data={"action": action, "cardLast4": card_last4},
                is_flagged=gc_flag,
                flag_reason=gc_reason
            ))
            line_idx += 1

        # 3. Tax lines
        for tax_el in tx_el.findall("Tax"):
            group = tax_el.attrib.get("group", "")
            taxable, _, _ = safe_decimal(tax_el.attrib.get("taxable", "0.00"))
            tax_amt, _, _ = safe_decimal(tax_el.attrib.get("amount", "0.00"))
            lines.append(ParsedLine(
                line_no=line_idx,
                line_type="TAX",
                tax_group=group,
                taxable_amount=taxable,
                amount=tax_amt
            ))
            line_idx += 1

        # 4. Tender lines
        for tender_el in tx_el.findall("Tender"):
            t_type = tender_el.attrib.get("type", "CASH").upper()
            t_amt, _, _ = safe_decimal(tender_el.attrib.get("amount", "0.00"))
            extra = {"type": t_type}
            for attr, val in tender_el.attrib.items():
                if attr not in ("type", "amount"):
                    extra[attr] = val
            lines.append(ParsedLine(
                line_no=line_idx,
                line_type="TENDER",
                amount=t_amt,
                extra_data=extra
            ))
            line_idx += 1

        # 5. CashDrop elements
        for drop_el in tx_el.findall("CashDrop"):
            drop_amt, _, _ = safe_decimal(drop_el.attrib.get("amount", "0.00"))
            drop_status = drop_el.attrib.get("status", "OK").upper()
            lines.append(ParsedLine(
                line_no=line_idx,
                line_type="CASH_DROP",
                amount=drop_amt,
                status=drop_status,
                extra_data={"envelope": drop_el.attrib.get("envelope", "")}
            ))
            line_idx += 1

        # Totals element
        tot_el = tx_el.find("Total")
        if tot_el is not None:
            net_amt, _, _ = safe_decimal(tot_el.attrib.get("net", "0.00"))
            tax_amt, _, _ = safe_decimal(tot_el.attrib.get("tax", "0.00"))
            gc_loads, _, _ = safe_decimal(tot_el.attrib.get("giftCardLoads", "0.00"))
            tot_amt, _, _ = safe_decimal(tot_el.attrib.get("total", "0.00"))
        else:
            net_amt = Decimal("0.00")
            tax_amt = Decimal("0.00")
            gc_loads = Decimal("0.00")
            tot_amt = Decimal("0.00")

        transactions.append(ParsedTransaction(
            store_id=store_id,
            seq=seq,
            type=tx_type,
            status=status,
            device_id=device_id,
            staff_id=staff_id,
            shift_no=shift_no,
            started_at=started_at,
            ended_at=ended_at,
            business_date=business_date,
            batch_seq=batch_seq,
            format_version=format_version,
            file_source=file_name,
            original_seq=original_seq,
            net_amount=net_amt,
            tax_amount=tax_amt,
            gift_card_loads=gc_loads,
            total_amount=tot_amt,
            lines=lines,
            is_flagged=len(flag_reasons) > 0,
            flag_reasons=flag_reasons
        ))

    return ParsedBatch(
        store_id=store_id,
        business_date=business_date,
        batch_seq=batch_seq,
        format_version=format_version,
        created_at=created_at,
        record_count=record_count,
        file_source=file_name,
        transactions=transactions
    )

def parse_tlog_v3_json(data: dict, file_name: str) -> ParsedBatch:
    """Parses a TransactionLog JSON file (v3 format)."""
    store_id = data.get("store", "")
    business_date = data.get("businessDay", "")
    batch_info = data.get("batch", {})
    batch_seq = int(batch_info.get("seq", 0))
    created_at = batch_info.get("createdAt", "")
    record_count = int(batch_info.get("records", 0))
    format_version = data.get("schema", "tlog/3.0")

    transactions = []
    for tx in data.get("transactions", []):
        seq = int(tx.get("sequenceNo", 0))
        tx_type = tx.get("kind", "sale").upper()
        status = tx.get("state", "completed").upper()
        device_id = tx.get("terminal", "")
        staff_id = str(tx.get("operator", "0"))
        shift_no = int(tx.get("shiftNo", 1))
        started_at = tx.get("startedAt", "")
        ended_at = tx.get("endedAt", "")
        original_seq = tx.get("originalSequenceNo")

        lines = []
        line_idx = 1
        flag_reasons = []

        # 1. Lines
        for l in tx.get("lines", []):
            line_no = int(l.get("lineNo", line_idx))
            line_type_raw = l.get("lineType", "item")
            voided = l.get("voided", False)
            line_status = "VOID" if voided else "OK"

            if line_type_raw == "item":
                sku = l.get("sku")
                variant = l.get("variant", "000") if sku else None
                text = l.get("text", "")
                dept_raw = l.get("department")
                # Normalize 3-digit dept code: "011" -> "11"
                dept = str(int(dept_raw)) if dept_raw and dept_raw.isdigit() else dept_raw

                qty_d, q_flag, q_reason = safe_decimal(l.get("quantity", "1"), "1")
                price_d, p_flag, p_reason = parse_minor_cents(l.get("unitPriceMinor", 0))
                amt_raw = l.get("extendedMinor") if l.get("extendedMinor") is not None else l.get("amountMinor", 0)
                amount_d, a_flag, a_reason = parse_minor_cents(amt_raw)

                line_flagged = q_flag or p_flag or a_flag
                reasons = [r for r in [q_reason, p_reason, a_reason] if r]
                if line_flagged:
                    flag_reasons.extend(reasons)

                lines.append(ParsedLine(
                    line_no=line_no,
                    line_type="ITEM",
                    item_code=sku,
                    variant=variant,
                    description=text,
                    dept_code=dept,
                    qty=qty_d,
                    unit_price=price_d,
                    amount=amount_d,
                    tax_group=l.get("taxCode"),
                    status=line_status,
                    is_flagged=line_flagged,
                    flag_reason="; ".join(reasons) if reasons else None
                ))
            elif line_type_raw == "giftCard":
                operation = l.get("operation", "load").upper()
                card_last4 = l.get("cardLast4", "")
                amt_d, g_flag, g_reason = parse_minor_cents(l.get("amountMinor", 0))
                if g_flag: flag_reasons.append(g_reason)
                lines.append(ParsedLine(
                    line_no=line_no,
                    line_type="GIFT_CARD",
                    amount=amt_d,
                    extra_data={"action": operation, "cardLast4": card_last4},
                    is_flagged=g_flag,
                    flag_reason=g_reason
                ))
            line_idx += 1

        # 2. Taxes
        for tx_tax in tx.get("taxes", []):
            code = tx_tax.get("code", "")
            taxable, _, _ = parse_minor_cents(tx_tax.get("taxableMinor", 0))
            tax_amt, _, _ = parse_minor_cents(tx_tax.get("taxMinor", 0))
            lines.append(ParsedLine(
                line_no=line_idx,
                line_type="TAX",
                tax_group=code,
                taxable_amount=taxable,
                amount=tax_amt
            ))
            line_idx += 1

        # 3. Payments (Tenders)
        for p in tx.get("payments", []):
            method = p.get("method", "cash").upper()
            amt_d, _, _ = parse_minor_cents(p.get("amountMinor", 0))
            extra = dict(p)
            extra["type"] = method
            lines.append(ParsedLine(
                line_no=line_idx,
                line_type="TENDER",
                amount=amt_d,
                extra_data=extra
            ))
            line_idx += 1

        # 4. Cash drops
        if "cashDrop" in tx:
            cd = tx["cashDrop"]
            cd_amt, _, _ = parse_minor_cents(cd.get("amountMinor", 0))
            cd_status = cd.get("status", "OK").upper()
            lines.append(ParsedLine(
                line_no=line_idx,
                line_type="CASH_DROP",
                amount=cd_amt,
                status=cd_status,
                extra_data=cd
            ))
            line_idx += 1

        # Totals
        tots = tx.get("totals", {})
        net_amt, _, _ = parse_minor_cents(tots.get("netMinor", 0))
        tax_amt, _, _ = parse_minor_cents(tots.get("taxMinor", 0))
        gc_loads, _, _ = parse_minor_cents(tots.get("giftCardLoadsMinor", 0))
        tot_amt, _, _ = parse_minor_cents(tots.get("grandMinor", 0))

        transactions.append(ParsedTransaction(
            store_id=store_id,
            seq=seq,
            type=tx_type,
            status=status,
            device_id=device_id,
            staff_id=staff_id,
            shift_no=shift_no,
            started_at=started_at,
            ended_at=ended_at,
            business_date=business_date,
            batch_seq=batch_seq,
            format_version=format_version,
            file_source=file_name,
            original_seq=original_seq,
            net_amount=net_amt,
            tax_amount=tax_amt,
            gift_card_loads=gc_loads,
            total_amount=tot_amt,
            lines=lines,
            is_flagged=len(flag_reasons) > 0,
            flag_reasons=flag_reasons
        ))

    return ParsedBatch(
        store_id=store_id,
        business_date=business_date,
        batch_seq=batch_seq,
        format_version=format_version,
        created_at=created_at,
        record_count=record_count,
        file_source=file_name,
        transactions=transactions
    )

def parse_shift_v2_xml(root: ET.Element, file_name: str) -> ParsedShiftSummary:
    """Parses a ShiftClose XML file."""
    store_id = root.attrib.get("storeId", "")
    business_date = root.attrib.get("businessDate", "")
    shift_no = int(root.attrib.get("shiftNo", 1))
    closed_at = root.attrib.get("closed", "")

    cash_el = root.find("Cash")
    if cash_el is not None:
        opening_float, _, _ = safe_decimal(cash_el.attrib.get("openingFloat", "0.00"))
        counted_cash, _, _ = safe_decimal(cash_el.attrib.get("countedCash", "0.00"))
    else:
        opening_float = Decimal("0.00")
        counted_cash = Decimal("0.00")

    # Serialize raw XML data to dict
    raw = {child.tag: child.attrib for child in root}
    tenders = [t.attrib for t in root.findall(".//Tender")]
    if tenders: raw["TendersList"] = tenders

    return ParsedShiftSummary(
        store_id=store_id,
        business_date=business_date,
        shift_no=shift_no,
        closed_at=closed_at,
        opening_float=opening_float,
        counted_cash=counted_cash,
        file_source=file_name,
        raw_data=raw
    )

def parse_shift_v3_json(data: dict, file_name: str) -> ParsedShiftSummary:
    """Parses a ShiftClose JSON file."""
    store_id = data.get("store", "")
    business_date = data.get("businessDay", "")
    shift_no = int(data.get("shiftNo", 1))
    closed_at = data.get("closedAt", "")

    cash = data.get("cash", {})
    opening_float, _, _ = parse_minor_cents(cash.get("openingFloatMinor", 0))
    counted_cash, _, _ = parse_minor_cents(cash.get("countedCashMinor", 0))

    return ParsedShiftSummary(
        store_id=store_id,
        business_date=business_date,
        shift_no=shift_no,
        closed_at=closed_at,
        opening_float=opening_float,
        counted_cash=counted_cash,
        file_source=file_name,
        raw_data=data
    )

def parse_eod_v2_xml(root: ET.Element, file_name: str) -> ParsedEODSummary:
    """Parses an EndOfDay XML file."""
    store_id = root.attrib.get("storeId", "")
    business_date = root.attrib.get("businessDate", "")
    closed_at = root.attrib.get("closed", "")

    totals = root.find("Totals")
    if totals is not None:
        tx_count = int(totals.attrib.get("transactions", 0))
        net_sales, _, _ = safe_decimal(totals.attrib.get("netSales", "0.00"))
        tax, _, _ = safe_decimal(totals.attrib.get("tax", "0.00"))
        gc_loads, _, _ = safe_decimal(totals.attrib.get("giftCardLoads", "0.00"))
        grand_total, _, _ = safe_decimal(totals.attrib.get("grandTotal", "0.00"))
    else:
        tx_count = 0
        net_sales = Decimal("0.00")
        tax = Decimal("0.00")
        gc_loads = Decimal("0.00")
        grand_total = Decimal("0.00")

    raw = {child.tag: child.attrib for child in root}
    raw["DepartmentsList"] = [d.attrib for d in root.findall(".//Department")]
    raw["TendersList"] = [t.attrib for t in root.findall(".//Tender")]
    raw["TaxesList"] = [t.attrib for t in root.findall(".//Tax")]

    return ParsedEODSummary(
        store_id=store_id,
        business_date=business_date,
        closed_at=closed_at,
        transactions_count=tx_count,
        net_sales=net_sales,
        tax=tax,
        gift_card_loads=gc_loads,
        grand_total=grand_total,
        file_source=file_name,
        raw_data=raw
    )

def parse_eod_v3_json(data: dict, file_name: str) -> ParsedEODSummary:
    """Parses an EndOfDay JSON file."""
    store_id = data.get("store", "")
    business_date = data.get("businessDay", "")
    closed_at = data.get("closedAt", "")

    totals = data.get("totals", {})
    tx_count = int(totals.get("transactions", 0))
    net_sales, _, _ = parse_minor_cents(totals.get("netMinor", 0))
    tax, _, _ = parse_minor_cents(totals.get("taxMinor", 0))
    gc_loads, _, _ = parse_minor_cents(totals.get("giftCardLoadsMinor", 0))
    grand_total, _, _ = parse_minor_cents(totals.get("grandMinor", 0))

    return ParsedEODSummary(
        store_id=store_id,
        business_date=business_date,
        closed_at=closed_at,
        transactions_count=tx_count,
        net_sales=net_sales,
        tax=tax,
        gift_card_loads=gc_loads,
        grand_total=grand_total,
        file_source=file_name,
        raw_data=data
    )

def parse_ack_xml(root: ET.Element, file_name: str) -> ParsedChangeAck:
    """Parses a ChangeAck XML file."""
    change_id = root.attrib.get("changeId", "")
    store_id = root.attrib.get("storeId", "")
    processed_at = root.attrib.get("processed", "")
    result = root.attrib.get("result", "APPLIED").upper()

    item_results = []
    for item_el in root.findall("ItemResult"):
        item_results.append(ParsedItemResult(
            code=item_el.attrib.get("code", ""),
            variant=item_el.attrib.get("variant", "000"),
            action=item_el.attrib.get("action", ""),
            result=item_el.attrib.get("result", "APPLIED").upper(),
            error_code=item_el.attrib.get("errorCode"),
            message=item_el.attrib.get("message")
        ))

    return ParsedChangeAck(
        change_id=change_id,
        store_id=store_id,
        processed_at=processed_at,
        result=result,
        file_source=file_name,
        item_results=item_results
    )

def parse_rej_xml(root: ET.Element, file_name: str) -> ParsedChangeReject:
    """Parses a ChangeReject XML file."""
    change_id = root.attrib.get("changeId", "")
    store_id = root.attrib.get("storeId", "")
    processed_at = root.attrib.get("processed", "")
    error_code = root.attrib.get("errorCode", "")
    message = root.attrib.get("message", "")

    return ParsedChangeReject(
        change_id=change_id,
        store_id=store_id,
        processed_at=processed_at,
        error_code=error_code,
        message=message,
        file_source=file_name
    )

def parse_file(file_path: Union[str, Path]) -> Tuple[str, Any]:
    """
    Main parser entrypoint. Identifies file type and parses safely.
    Raises ParseException if malformed/truncated.
    Returns (file_type, parsed_object).
    """
    p = Path(file_path)
    file_name = p.name
    ext = p.suffix.lower()

    if ext == ".xml":
        try:
            with open(p, "rb") as fp:
                tree = ET.parse(fp)
            root = tree.getroot()
        except Exception as e:
            raise ParseException(f"XML parse error in {file_name}: {str(e)}") from e

        tag = root.tag
        if tag == "TransactionLog":
            return "TLOG", parse_tlog_v2_xml(root, file_name)
        elif tag == "ShiftClose":
            return "SHIFT", parse_shift_v2_xml(root, file_name)
        elif tag == "EndOfDay":
            return "EOD", parse_eod_v2_xml(root, file_name)
        elif tag == "ChangeAck":
            return "ACK", parse_ack_xml(root, file_name)
        elif tag == "ChangeReject":
            return "REJ", parse_rej_xml(root, file_name)
        elif tag == "PriceList":
            return "PRICELIST", root
        else:
            return "UNKNOWN", root

    elif ext == ".json":
        try:
            with open(p, "r", encoding="utf-8") as fp:
                data = json.load(fp)
        except Exception as e:
            raise ParseException(f"JSON parse error in {file_name}: {str(e)}") from e

        schema = data.get("schema", "")
        if "tlog" in schema or "transactions" in data:
            return "TLOG", parse_tlog_v3_json(data, file_name)
        elif "shiftclose" in schema or "shiftNo" in data:
            return "SHIFT", parse_shift_v3_json(data, file_name)
        elif "endofday" in schema or "closedAt" in data:
            return "EOD", parse_eod_v3_json(data, file_name)
        else:
            return "UNKNOWN", data

    else:
        raise ParseException(f"Unsupported file extension: {ext}")
