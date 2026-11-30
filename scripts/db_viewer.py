"""Interactive database viewer and statistics explorer for Brightleaf Market."""

import sqlite3
import sys
from pathlib import Path
from decimal import Decimal

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "retail_ops.db"

def get_connection():
    if not DB_PATH.exists():
        print(f"Database not found at {DB_PATH}")
        sys.exit(1)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn

def print_summary():
    conn = get_connection()
    cursor = conn.cursor()
    print("=" * 65)
    print("     BRIGHTLEAF MARKET — DATABASE TABLES & RECORD COUNTS")
    print("=" * 65)
    print(f"Database File: {DB_PATH}\n")
    
    tables = [
        "stores", "devices", "staff", "departments", "tax_groups",
        "items", "business_accounts", "transactions", "transaction_lines",
        "events", "shift_summaries", "eod_summaries", "eod_reconciliations",
        "import_audit_logs", "quarantine_records", "price_changes", "purchases"
    ]
    
    total_records = 0
    print(f"{'Table Name':<25} | {'Record Count':<15}")
    print("-" * 43)
    for t in tables:
        try:
            count = cursor.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            total_records += count
            print(f"{t:<25} | {count:>12,}")
        except Exception as e:
            print(f"{t:<25} | Error: {e}")
            
    print("-" * 43)
    print(f"{'TOTAL RECORDS':<25} | {total_records:>12,}")
    print("=" * 65)
    conn.close()

def run_query(query: str):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(query)
        rows = cursor.fetchall()
        if not rows:
            print("Query executed successfully. 0 rows returned.")
            return
        
        # Get column names
        cols = [desc[0] for desc in cursor.description]
        col_widths = [max(len(c), 12) for c in cols]
        
        header = " | ".join(f"{c:<{w}}" for c, w in zip(cols, col_widths))
        print("\n" + header)
        print("-" * len(header))
        for r in rows[:50]:  # Limit output to 50 rows
            row_str = " | ".join(f"{str(r[c]):<{w}}" for c, w in zip(cols, col_widths))
            print(row_str)
        if len(rows) > 50:
            print(f"\n... [Truncated: Showing first 50 of {len(rows)} rows]")
    except Exception as e:
        print(f"SQL Error: {e}")
    finally:
        conn.close()

if __name__ == "__main__":
    if len(sys.argv) > 1:
        query = " ".join(sys.argv[1:])
        run_query(query)
    else:
        print_summary()
        print("\nUsage Tips:")
        print("  1. View all tables summary: python scripts/db_viewer.py")
        print("  2. Run a custom query:      python scripts/db_viewer.py \"SELECT * FROM stores\"")
        print("  3. Check latest sales:      python scripts/db_viewer.py \"SELECT business_date, store_id, total_amount FROM transactions LIMIT 5\"")
