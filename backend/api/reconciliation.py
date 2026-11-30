"""End-of-day reconciliation API router."""

from fastapi import APIRouter, Query, HTTPException
from typing import Optional, List, Dict, Any
from backend.db.database import get_db
from backend.reconciliation.engine import reconcile_store_day, run_all_reconciliations

router = APIRouter(prefix="/api/reconciliation", tags=["Reconciliation"])

@router.get("")
@router.get("/")
@router.get("/days")
def list_reconciliations(store_id: Optional[str] = Query(None)):
    with get_db() as conn:
        query = """
            SELECT
                r.store_id, r.business_date, r.reconciled_at, r.status,
                r.computed_transactions, r.reported_transactions,
                r.computed_net_sales, r.reported_net_sales,
                r.computed_tax, r.reported_tax,
                r.computed_gift_card_loads, r.reported_gift_card_loads,
                r.computed_grand_total, r.reported_grand_total,
                r.is_internally_consistent, r.explanation,
                (r.computed_grand_total - r.reported_grand_total) as grand_difference
            FROM eod_reconciliations r
        """
        params = []
        if store_id:
            query += " WHERE r.store_id = ?"
            params.append(store_id)
        query += " ORDER BY r.business_date DESC, r.store_id ASC"

        rows = conn.execute(query, params).fetchall()
        # If no reconciliations stored yet, run them
        if not rows:
            run_all_reconciliations(conn)
            rows = conn.execute(query, params).fetchall()

        items = []
        for r in rows:
            d = dict(r)
            d["computed_net_sales"] = float(d["computed_net_sales"])
            d["reported_net_sales"] = float(d["reported_net_sales"])
            d["computed_tax"] = float(d["computed_tax"])
            d["reported_tax"] = float(d["reported_tax"])
            d["computed_gift_card_loads"] = float(d["computed_gift_card_loads"])
            d["reported_gift_card_loads"] = float(d["reported_gift_card_loads"])
            d["computed_grand_total"] = float(d["computed_grand_total"])
            d["reported_grand_total"] = float(d["reported_grand_total"])
            d["grand_difference"] = float(d["grand_difference"])
            items.append(d)

        return items

@router.get("/{store_id}/{business_date}")
def get_reconciliation_detail(store_id: str, business_date: str):
    with get_db() as conn:
        res = reconcile_store_day(conn, store_id, business_date)
        return res

@router.post("/run")
def trigger_reconciliations():
    with get_db() as conn:
        results = run_all_reconciliations(conn)
        return {"status": "SUCCESS", "reconciled_count": len(results)}
