"""Master data and pricelist seeding script."""

import csv
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path
from backend.config import (
    STORES_CSV, DEVICES_CSV, STAFF_CSV, BUSINESS_ACCOUNTS_CSV,
    DATA_PACKAGE_DIR, DB_PATH
)
from backend.db.database import get_db, init_db

def seed_master_data(db_path: Path = DB_PATH) -> None:
    """Seeds stores, devices, staff, and business accounts from CSV files."""
    init_db(db_path)
    with get_db(db_path) as conn:
        # 1. Stores
        if STORES_CSV.exists():
            with open(STORES_CSV, mode="r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for r in reader:
                    conn.execute("""
                        INSERT OR REPLACE INTO stores (store_id, store_name, address, city, state, timezone)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (r["store_id"], r["store_name"], r.get("address", ""), r.get("city", ""), r.get("state", ""), r["timezone"]))

        # 2. Devices
        if DEVICES_CSV.exists():
            with open(DEVICES_CSV, mode="r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for r in reader:
                    conn.execute("""
                        INSERT OR REPLACE INTO devices (store_id, device_id, device_type, display_name)
                        VALUES (?, ?, ?, ?)
                    """, (r["store_id"], r["device_id"], r["device_type"], r.get("display_name", "")))

        # 3. Staff
        if STAFF_CSV.exists():
            with open(STAFF_CSV, mode="r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for r in reader:
                    conn.execute("""
                        INSERT OR REPLACE INTO staff (store_id, staff_id, name, role)
                        VALUES (?, ?, ?, ?)
                    """, (r["store_id"], r["staff_id"], r["name"], r["role"]))

        # 4. Business Accounts
        if BUSINESS_ACCOUNTS_CSV.exists():
            with open(BUSINESS_ACCOUNTS_CSV, mode="r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for r in reader:
                    conn.execute("""
                        INSERT OR REPLACE INTO business_accounts (account_id, business_name, home_store, credit_limit, terms, status)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (r["account_id"], r["business_name"], r["home_store"], Decimal(r["credit_limit"]), r["terms"], r["status"]))

        # 5. Price lists
        outbox = DATA_PACKAGE_DIR / "outbox"
        for pl_file in outbox.glob("PRICELIST_*.xml"):
            seed_pricelist_file(conn, pl_file)

def seed_pricelist_file(conn, pl_path: Path) -> None:
    """Parses a PRICELIST_*.xml file and populates tax_groups, departments, items."""
    root = ET.parse(pl_path).getroot()
    store_id = root.attrib.get("storeId", "")
    if not store_id:
        return

    # Tax Groups
    for tg in root.findall(".//TaxGroup"):
        code = tg.attrib.get("code")
        rate = Decimal(tg.attrib.get("ratePercent", "0.00"))
        desc = tg.attrib.get("description", "")
        conn.execute("""
            INSERT OR REPLACE INTO tax_groups (store_id, code, rate_percent, description)
            VALUES (?, ?, ?, ?)
        """, (store_id, code, rate, desc))

    # Departments
    for dept in root.findall(".//Department"):
        code = dept.attrib.get("code")
        name = dept.attrib.get("name")
        tax_group = dept.attrib.get("defaultTaxGroup")
        min_age = int(dept.attrib.get("minAge", 0))
        conn.execute("""
            INSERT OR REPLACE INTO departments (store_id, code, name, default_tax_group, min_age)
            VALUES (?, ?, ?, ?, ?)
        """, (store_id, code, name, tax_group, min_age))

    # Items
    for item in root.findall(".//Item"):
        code = item.attrib.get("code")
        variant = item.attrib.get("variant", "000")
        desc = item.attrib.get("description", "")
        dept = item.attrib.get("dept")
        price = Decimal(item.attrib.get("price", "0.00"))
        tax_group = item.attrib.get("taxGroup")
        min_age = int(item.attrib.get("minAge", 0))
        unit = item.attrib.get("unit", "EA")
        containers = int(item.attrib.get("containers", 0))
        active = item.attrib.get("active", "Y")
        conn.execute("""
            INSERT OR REPLACE INTO items (
                store_id, item_code, variant, description, dept_code,
                price, tax_group, min_age, unit, containers, active
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (store_id, code, variant, desc, dept, price, tax_group, min_age, unit, containers, active))

if __name__ == "__main__":
    seed_master_data()
    print("Master data and initial pricelists seeded successfully.")
