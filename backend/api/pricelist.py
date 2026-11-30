"""Pricelist management API router: catalog view, bulk updates, and change files."""

import json
from fastapi import APIRouter, Query, HTTPException, Body
from typing import Optional, List, Dict, Any
from backend.db.database import get_db
from backend.pricelist.manager import (
    preview_bulk_changes, generate_change_file, validate_item_for_hub
)

router = APIRouter(prefix="/api/pricelist", tags=["Price List"])

@router.get("")
def get_catalog_items(
    store_id: str = Query("BL01"),
    dept_code: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    active_only: bool = Query(True)
):
    with get_db() as conn:
        conditions = ["i.store_id = ?"]
        params = [store_id]

        if active_only:
            conditions.append("i.active = 'Y'")
        if dept_code:
            conditions.append("i.dept_code = ?")
            params.append(dept_code)
        if search:
            conditions.append("(i.item_code LIKE ? OR i.description LIKE ?)")
            params.extend([f"%{search}%", f"%{search}%"])

        where_clause = " AND ".join(conditions)
        sql = f"""
            SELECT
                i.store_id, i.item_code, i.variant, i.description,
                i.dept_code, COALESCE(d.name, 'Department ' || i.dept_code) as dept_name,
                i.price, i.tax_group, i.min_age, i.unit, i.containers, i.active
            FROM items i
            LEFT JOIN departments d ON d.store_id = i.store_id AND d.code = i.dept_code
            WHERE {where_clause}
            ORDER BY i.dept_code ASC, i.description ASC
        """
        rows = conn.execute(sql, params).fetchall()

        # Also get department list
        depts = conn.execute(
            "SELECT code, name FROM departments WHERE store_id = ? ORDER BY code ASC", (store_id,)
        ).fetchall()

        items = []
        for r in rows:
            d = dict(r)
            d["price"] = float(d["price"])
            items.append(d)

        return {
            "items": items,
            "departments": [dict(d) for d in depts]
        }

@router.post("/preview-bulk")
def preview_bulk(
    payload: Dict[str, Any] = Body(..., example={
        "store_id": "BL01",
        "dept_code": "20",
        "percent_change": 5.0,
        "rounding_mode": "end_in_9"
    })
):
    store_id = payload.get("store_id", "BL01")
    dept_code = payload.get("dept_code")
    percent_change = payload.get("percent_change")
    fixed_change = payload.get("fixed_change")
    rounding_mode = payload.get("rounding_mode", "end_in_9")

    with get_db() as conn:
        preview = preview_bulk_changes(
            conn, store_id, dept_code, percent_change, fixed_change, rounding_mode
        )
        return {
            "store_id": store_id,
            "dept_code": dept_code,
            "affected_items_count": len(preview),
            "preview_items": preview
        }

@router.post("/create-change")
def create_change(
    payload: Dict[str, Any] = Body(..., example={
        "store_id": "BL01",
        "items": [
            {"code": "200000001025", "variant": "000", "action": "update", "price": 4.49}
        ]
    })
):
    store_id = payload.get("store_id", "BL01")
    items = payload.get("items", [])
    if not items:
        raise HTTPException(status_code=400, detail="Items list cannot be empty.")

    with get_db() as conn:
        res = generate_change_file(conn, store_id, items)
        return res

@router.get("/changes")
def list_change_history(store_id: Optional[str] = Query(None)):
    with get_db() as conn:
        query = "SELECT * FROM price_changes"
        params = []
        if store_id:
            query += " WHERE store_id = ?"
            params.append(store_id)
        query += " ORDER BY created_at DESC"

        rows = conn.execute(query, params).fetchall()
        results = []
        for r in rows:
            d = dict(r)
            if d["items_data"]:
                try: d["items_data"] = json.loads(d["items_data"])
                except: pass
            results.append(d)

        return results

@router.post("/resubmit-change/{change_id}")
def resubmit_change(
    change_id: str,
    payload: Dict[str, Any] = Body(...)
):
    corrected_items = payload.get("items", [])
    if not corrected_items:
        raise HTTPException(status_code=400, detail="Corrected items list cannot be empty.")

    with get_db() as conn:
        old_change = conn.execute(
            "SELECT store_id FROM price_changes WHERE change_id = ?", (change_id,)
        ).fetchone()
        if not old_change:
            raise HTTPException(status_code=404, detail="Original change file not found.")

        store_id = old_change["store_id"]
        res = generate_change_file(conn, store_id, corrected_items)
        return {
            "message": f"Change {change_id} corrected and re-submitted as new change {res['change_id']}.",
            "new_change": res
        }
