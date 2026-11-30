"""Business accounts management and monthly billing statement generator."""

import json
from decimal import Decimal
from datetime import datetime
from typing import List, Dict, Any, Optional
from backend.db.database import get_db

TWO_PLACES = Decimal("0.01")

def get_business_accounts(conn, store_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Returns all business accounts with real-time balance calculated from transactions."""
    query = "SELECT account_id, business_name, home_store, credit_limit, terms, status FROM business_accounts"
    params = []
    if store_id:
        query += " WHERE home_store = ?"
        params.append(store_id)
    query += " ORDER BY account_id ASC"

    accounts = conn.execute(query, params).fetchall()
    results = []

    for acc in accounts:
        acc_id = acc["account_id"]
        # Calculate charges from transactions with ACCOUNT tender
        row = conn.execute("""
            SELECT COALESCE(SUM(tl.amount), 0) as total_charged, COUNT(DISTINCT t.seq) as tx_count
            FROM transactions t
            JOIN transaction_lines tl ON t.id = tl.transaction_id
            WHERE tl.line_type = 'TENDER' AND json_extract(tl.extra_data, '$.account') = ?
        """, (acc_id,)).fetchone()

        total_charged = Decimal(str(row["total_charged"])) if row else Decimal("0.00")
        tx_count = int(row["tx_count"]) if row else 0
        credit_limit = Decimal(str(acc["credit_limit"]))
        available_credit = credit_limit - total_charged

        results.append({
            "account_id": acc_id,
            "business_name": acc["business_name"],
            "home_store": acc["home_store"],
            "credit_limit": float(credit_limit),
            "current_balance": float(total_charged),
            "available_credit": float(available_credit),
            "terms": acc["terms"],
            "status": acc["status"],
            "transaction_count": tx_count
        })

    return results

def get_monthly_statement(conn, account_id: str, year: int = 2026, month: int = 10) -> Dict[str, Any]:
    """Generates a detailed monthly statement for an account."""
    acc = conn.execute(
        "SELECT * FROM business_accounts WHERE account_id = ?", (account_id,)
    ).fetchone()
    if not acc:
        return {"error": f"Account '{account_id}' not found."}

    month_str = f"{year}-{month:02d}"

    # Fetch all itemized transactions charged to this account
    tx_rows = conn.execute("""
        SELECT
            t.seq, t.business_date, t.ended_at, t.device_id, t.staff_id,
            tl.amount as charge_amount,
            (SELECT GROUP_CONCAT(description, ', ') FROM transaction_lines WHERE transaction_id = t.id AND line_type = 'ITEM' AND status != 'VOID') as items_summary
        FROM transactions t
        JOIN transaction_lines tl ON t.id = tl.transaction_id
        WHERE tl.line_type = 'TENDER' AND json_extract(tl.extra_data, '$.account') = ?
          AND t.business_date LIKE ?
        ORDER BY t.business_date ASC, t.seq ASC
    """, (account_id, f"{month_str}%")).fetchall()

    charges = []
    total_charges = Decimal("0.00")

    for r in tx_rows:
        amt = Decimal(str(r["charge_amount"]))
        total_charges += amt
        charges.append({
            "seq": r["seq"],
            "date": r["business_date"],
            "timestamp": r["ended_at"],
            "device": r["device_id"],
            "amount": float(amt),
            "items": r["items_summary"] or "Store Purchase"
        })

    credit_limit = Decimal(str(acc["credit_limit"]))
    due_days = 30 if "30" in acc["terms"] else 15

    return {
        "statement_period": f"October {year}",
        "statement_date": f"{year}-10-31",
        "account": {
            "account_id": acc["account_id"],
            "business_name": acc["business_name"],
            "home_store": acc["home_store"],
            "credit_limit": float(credit_limit),
            "terms": acc["terms"],
            "status": acc["status"]
        },
        "previous_balance": 0.00,
        "total_charges": float(total_charges),
        "total_payments": 0.00,
        "current_balance": float(total_charges),
        "available_credit": float(credit_limit - total_charges),
        "payment_due_date": f"{year}-11-{due_days:02d}",
        "charges": charges,
        "notice": "Business accounts are maintained at in-store hub terminals. Account maintenance files cannot be submitted via file exchange per hub rule E410."
    }
