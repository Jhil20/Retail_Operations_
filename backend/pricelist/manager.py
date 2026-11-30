"""Pricelist management, bulk price calculations, and Hub ChangeFile generator."""

import json
import os
import xml.etree.ElementTree as ET
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP, ROUND_FLOOR
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple

from backend.config import INBOX_PATH
from backend.db.database import get_db

TWO_PLACES = Decimal("0.01")

def round_money(val: Any) -> Decimal:
    return Decimal(str(val)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

def calculate_bulk_price(
    old_price: Decimal,
    percent_change: Optional[float] = None,
    fixed_change: Optional[float] = None,
    rounding_mode: str = "end_in_9"  # 'end_in_9', 'nearest_99', 'none'
) -> Decimal:
    """
    Applies price adjustment and rounding rules.
    Example: +5% on $4.25 = $4.4625 -> end in 9 -> $4.49.
    """
    new_price = old_price
    if percent_change is not None:
        new_price = old_price * (Decimal("1.00") + Decimal(str(percent_change)) / Decimal("100"))
    if fixed_change is not None:
        new_price += Decimal(str(fixed_change))

    new_price = round_money(new_price)
    if new_price <= Decimal("0.00"):
        new_price = Decimal("0.09")

    if rounding_mode == "end_in_9":
        # Round to end in digit 9 (e.g. 4.46 -> 4.49; 4.02 -> 4.09)
        cents = int(new_price * Decimal("100"))
        last_digit = cents % 10
        if last_digit != 9:
            cents += (9 - last_digit)
            if cents <= 0:
                cents = 9
        return Decimal(cents) / Decimal("100")
    elif rounding_mode == "nearest_99":
        # Round to .99
        dollars = int(new_price)
        return Decimal(dollars) + Decimal("0.99")
    else:
        return new_price

def preview_bulk_changes(
    conn,
    store_id: str,
    dept_code: Optional[str] = None,
    percent_change: Optional[float] = None,
    fixed_change: Optional[float] = None,
    rounding_mode: str = "end_in_9"
) -> List[Dict[str, Any]]:
    """Calculates old vs new prices for affected items without saving."""
    query = "SELECT item_code, variant, description, dept_code, price, tax_group FROM items WHERE store_id = ? AND active = 'Y'"
    params = [store_id]
    if dept_code:
        query += " AND dept_code = ?"
        params.append(dept_code)
    query += " ORDER BY dept_code ASC, description ASC"

    rows = conn.execute(query, params).fetchall()
    results = []

    for r in rows:
        old_p = Decimal(str(r["price"]))
        new_p = calculate_bulk_price(old_p, percent_change, fixed_change, rounding_mode)
        diff = round_money(new_p - old_p)
        pct = round(float((diff / old_p) * Decimal(100)), 2) if old_p > 0 else 0.0

        results.append({
            "item_code": r["item_code"],
            "variant": r["variant"],
            "description": r["description"],
            "dept_code": r["dept_code"],
            "old_price": float(old_p),
            "new_price": float(new_p),
            "difference": float(diff),
            "percent_change": pct,
            "action": "update"
        })

    return results

def validate_item_for_hub(conn, store_id: str, item: Dict[str, Any]) -> Tuple[bool, Optional[str], Optional[str]]:
    """
    Validates an item against hub exchange format rules.
    Returns (is_valid, error_code, error_message).
    """
    code = item.get("code") or item.get("item_code")
    variant = item.get("variant")
    action = item.get("action", "update").lower()

    if not code:
        return False, "E311", "Item code is required."
    if not variant:
        return False, "E312", "Variant is required. Send 000 for the base item."

    if action in ("add", "update"):
        desc = item.get("description") or ""
        if len(desc) > 24:
            return False, "E315", f"Description '{desc}' is {len(desc)} characters (max 24)."

        price = item.get("price") or item.get("new_price")
        if price is None:
            return False, "E318", "Price is required."
        try:
            p_dec = round_money(price)
            if p_dec <= Decimal("0.00") or p_dec > Decimal("999.99"):
                return False, "E318", "Price must be greater than 0.00 and at most 999.99."
        except Exception:
            return False, "E318", "Invalid price format."

    if action == "add":
        dept = item.get("dept") or item.get("dept_code")
        if dept:
            dept_exists = conn.execute(
                "SELECT 1 FROM departments WHERE store_id = ? AND code = ?", (store_id, dept)
            ).fetchone()
            if not dept_exists:
                return False, "E320", f"Department '{dept}' does not exist on hub."

        tax_group = item.get("taxGroup") or item.get("tax_group")
        if tax_group:
            tg_exists = conn.execute(
                "SELECT 1 FROM tax_groups WHERE store_id = ? AND code = ?", (store_id, tax_group)
            ).fetchone()
            if not tg_exists:
                return False, "E321", f"Tax group '{tax_group}' does not exist on hub."

        existing_item = conn.execute(
            "SELECT 1 FROM items WHERE store_id = ? AND item_code = ? AND variant = ?",
            (store_id, code, variant)
        ).fetchone()
        if existing_item:
            return False, "E331", f"Item {code}/{variant} already exists; use update instead."

    elif action in ("update", "deactivate"):
        existing_item = conn.execute(
            "SELECT 1 FROM items WHERE store_id = ? AND item_code = ? AND variant = ?",
            (store_id, code, variant)
        ).fetchone()
        if not existing_item:
            return False, "E330", f"Item {code}/{variant} does not exist on hub."

    return True, None, None

def generate_change_file(
    conn,
    store_id: str,
    items_to_change: List[Dict[str, Any]],
    inbox_dir: Path = INBOX_PATH,
    bypass_validation: bool = False
) -> Dict[str, Any]:
    """
    Creates a compliant ChangeFile XML and writes it to inbox/ following the protocol:
    1. Writes to <filename>.tmp
    2. Atomically renames to <filename>.xml so hub never reads half-written files.
    3. Saves record in price_changes table.
    """
    now = datetime.now()
    date_str = now.strftime("%Y%m%d")

    # Generate next sequential changeId
    row = conn.execute("""
        SELECT change_id FROM price_changes
        WHERE change_id LIKE ?
        ORDER BY change_id DESC LIMIT 1
    """, (f"CHG-{date_str}-%",)).fetchone()

    if row:
        last_seq = int(row["change_id"].split("-")[-1])
        next_seq = last_seq + 1
    else:
        next_seq = 1

    change_id = f"CHG-{date_str}-{next_seq:04d}"
    file_name = f"{change_id}.xml"
    tmp_path = inbox_dir / f"{change_id}.tmp"
    xml_path = inbox_dir / file_name

    # Validate items
    validated_items = []
    item_errors = []

    for item in items_to_change:
        code = item.get("code") or item.get("item_code")
        variant = item.get("variant", "000")
        action = item.get("action", "update").lower()
        price = item.get("price") or item.get("new_price")
        desc = item.get("description", "")
        dept = item.get("dept") or item.get("dept_code")
        tax_group = item.get("taxGroup") or item.get("tax_group")
        unit = item.get("unit", "EA")
        containers = item.get("containers", 0)
        min_age = item.get("minAge", 0)

        item_dict = {
            "code": code, "variant": variant, "action": action,
            "price": float(round_money(price)) if price is not None else None,
            "description": desc[:24] if desc else None,
            "dept": dept, "taxGroup": tax_group, "unit": unit,
            "containers": containers, "minAge": min_age
        }

        if not bypass_validation:
            is_valid, err_code, err_msg = validate_item_for_hub(conn, store_id, item_dict)
            if not is_valid:
                item_errors.append({"code": code, "error": err_code, "message": err_msg})

        validated_items.append(item_dict)

    # Build XML
    root = ET.Element("ChangeFile", {
        "changeId": change_id,
        "storeId": store_id,
        "created": now.strftime("%Y-%m-%d %H:%M:%S")
    })
    items_el = ET.SubElement(root, "Items")

    for item in validated_items:
        attrs = {
            "action": item["action"],
            "code": item["code"],
            "variant": item["variant"]
        }
        if item["price"] is not None:
            attrs["price"] = f"{item['price']:.2f}"
        if item["action"] == "add":
            if item.get("description"): attrs["description"] = item["description"]
            if item.get("dept"): attrs["dept"] = str(item["dept"])
            if item.get("taxGroup"): attrs["taxGroup"] = item["taxGroup"]
            attrs["minAge"] = str(item.get("minAge", 0))
            attrs["unit"] = item.get("unit", "EA")
            attrs["containers"] = str(item.get("containers", 0))

        ET.SubElement(items_el, "Item", attrs)

    xml_content = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8").decode("utf-8")

    # Write atomically
    inbox_dir.mkdir(parents=True, exist_ok=True)
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(xml_content)
    tmp_path.rename(xml_path)

    # Insert into price_changes
    conn.execute("""
        INSERT INTO price_changes (
            change_id, store_id, created_at, sent_at, status, file_name,
            items_count, items_data
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        change_id, store_id, now.isoformat(), now.isoformat(), "PENDING",
        file_name, len(validated_items), json.dumps(validated_items)
    ))

    return {
        "change_id": change_id,
        "store_id": store_id,
        "file_name": file_name,
        "items_count": len(validated_items),
        "validation_errors": item_errors,
        "status": "PENDING",
        "created_at": now.isoformat()
    }
