"""Transactions explorer API with search, filters, and line-item detail view."""

import json
from fastapi import APIRouter, Query, HTTPException
from typing import Optional, List, Dict, Any
from backend.db.database import get_db

router = APIRouter(prefix="/api/transactions", tags=["Transactions"])

@router.get("")
def list_transactions(
    store_id: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    event_type: Optional[str] = Query(None, description="SALE, REFUND, NO_SALE, CASH_DROP"),
    status: Optional[str] = Query(None, description="COMPLETED, CANCELLED"),
    tender: Optional[str] = Query(None, description="CASH, CARD, MOBILE, GIFT, ACCOUNT"),
    dept: Optional[str] = Query(None),
    flagged_only: bool = Query(False),
    search: Optional[str] = Query(None),
    limit: int = Query(50, le=200),
    offset: int = Query(0, ge=0)
):
    with get_db() as conn:
        conditions = ["1=1"]
        params = []

        if store_id:
            conditions.append("t.store_id = ?")
            params.append(store_id)
        if date_from:
            conditions.append("t.business_date >= ?")
            params.append(date_from)
        if date_to:
            conditions.append("t.business_date <= ?")
            params.append(date_to)
        if event_type:
            conditions.append("t.type = ?")
            params.append(event_type.upper())
        if status:
            conditions.append("t.status = ?")
            params.append(status.upper())
        if flagged_only:
            conditions.append("t.is_flagged = 1")

        if tender:
            conditions.append("""
                EXISTS (
                    SELECT 1 FROM transaction_lines tl
                    WHERE tl.transaction_id = t.id AND tl.line_type = 'TENDER'
                      AND (UPPER(json_extract(tl.extra_data, '$.type')) = ? OR UPPER(json_extract(tl.extra_data, '$.method')) = ?)
                )
            """)
            params.extend([tender.upper(), tender.upper()])

        if dept:
            conditions.append("""
                EXISTS (
                    SELECT 1 FROM transaction_lines tl
                    WHERE tl.transaction_id = t.id AND tl.line_type = 'ITEM' AND tl.dept_code = ?
                )
            """)
            params.append(dept)

        if search:
            conditions.append("""
                (
                    CAST(t.seq AS TEXT) LIKE ? OR
                    EXISTS (
                        SELECT 1 FROM transaction_lines tl
                        WHERE tl.transaction_id = t.id AND (
                            tl.description LIKE ? OR tl.item_code LIKE ?
                        )
                    )
                )
            """)
            params.extend([f"%{search}%", f"%{search}%", f"%{search}%"])

        where_clause = " AND ".join(conditions)

        # Count total
        count_row = conn.execute(f"SELECT COUNT(*) as total FROM transactions t WHERE {where_clause}", params).fetchone()
        total_records = count_row["total"] if count_row else 0

        # Query page
        sql = f"""
            SELECT
                t.id, t.store_id, t.seq, t.type, t.status, t.device_id, t.staff_id,
                t.shift_no, t.started_at, t.ended_at, t.business_date, t.batch_seq,
                t.format_version, t.file_source, t.net_amount, t.tax_amount,
                t.gift_card_loads, t.total_amount, t.is_flagged, t.flag_reasons,
                COALESCE(s.name, 'Kiosk') as staff_name,
                (SELECT COUNT(*) FROM transaction_lines WHERE transaction_id = t.id AND line_type = 'ITEM' AND status != 'VOID') as items_count
            FROM transactions t
            LEFT JOIN staff s ON s.store_id = t.store_id AND s.staff_id = t.staff_id
            WHERE {where_clause}
            ORDER BY t.business_date DESC, t.seq DESC
            LIMIT ? OFFSET ?
        """
        params.extend([limit, offset])

        rows = conn.execute(sql, params).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            d["net_amount"] = float(d["net_amount"])
            d["tax_amount"] = float(d["tax_amount"])
            d["total_amount"] = float(d["total_amount"])
            d["gift_card_loads"] = float(d["gift_card_loads"])
            items.append(d)

        return {
            "total": total_records,
            "limit": limit,
            "offset": offset,
            "transactions": items
        }

@router.get("/{tx_id}")
def get_transaction_detail(tx_id: int):
    with get_db() as conn:
        tx = conn.execute("""
            SELECT
                t.*, COALESCE(s.name, 'Kiosk') as staff_name,
                COALESCE(d.display_name, t.device_id) as device_name
            FROM transactions t
            LEFT JOIN staff s ON s.store_id = t.store_id AND s.staff_id = t.staff_id
            LEFT JOIN devices d ON d.store_id = t.store_id AND d.device_id = t.device_id
            WHERE t.id = ?
        """, (tx_id,)).fetchone()

        if not tx:
            raise HTTPException(status_code=404, detail="Transaction not found.")

        lines = conn.execute("""
            SELECT
                tl.id, tl.line_no, tl.line_type, tl.item_code, tl.variant,
                tl.description, tl.dept_code, dept.name as dept_name,
                tl.qty, tl.unit_price, tl.amount, tl.tax_group,
                tl.taxable_amount, tl.status, tl.extra_data, tl.is_flagged, tl.flag_reason
            FROM transaction_lines tl
            LEFT JOIN departments dept ON dept.store_id = (SELECT store_id FROM transactions WHERE id = ?) AND dept.code = tl.dept_code
            WHERE tl.transaction_id = ?
            ORDER BY tl.line_no ASC
        """, (tx_id, tx_id)).fetchall()

        parsed_lines = []
        for l in lines:
            line_dict = dict(l)
            line_dict["qty"] = float(line_dict["qty"])
            line_dict["unit_price"] = float(line_dict["unit_price"])
            line_dict["amount"] = float(line_dict["amount"])
            if line_dict["taxable_amount"] is not None:
                line_dict["taxable_amount"] = float(line_dict["taxable_amount"])
            if line_dict["extra_data"]:
                try: line_dict["extra_data"] = json.loads(line_dict["extra_data"])
                except: pass
            parsed_lines.append(line_dict)

        tx_data = dict(tx)
        tx_data["net_amount"] = float(tx_data["net_amount"])
        tx_data["tax_amount"] = float(tx_data["tax_amount"])
        tx_data["gift_card_loads"] = float(tx_data["gift_card_loads"])
        tx_data["total_amount"] = float(tx_data["total_amount"])
        tx_data["lines"] = parsed_lines

        return tx_data
