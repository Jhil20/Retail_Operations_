"""Dashboard API router: KPIs, hourly charts, department and tender breakdowns, watch list."""

from fastapi import APIRouter, Depends, Query
from decimal import Decimal
from typing import Optional, Dict, Any, List
from backend.db.database import get_db

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])

@router.get("/summary")
def get_dashboard_summary(
    store_id: Optional[str] = Query("BL01", description="Store ID (e.g. BL01 or BL02)"),
    date: Optional[str] = Query(None, description="Business date (YYYY-MM-DD)")
):
    with get_db() as conn:
        # Determine date if not specified: pick the most recent business date in DB
        if not date:
            latest = conn.execute("SELECT MAX(business_date) as latest FROM transactions").fetchone()
            date = latest["latest"] if latest and latest["latest"] else "2026-10-06"

        # 1. Headline Figures
        # Total sales = sum of item lines on completed sales & refunds (excluding voids) before tax
        headline = conn.execute("""
            SELECT
                COUNT(CASE WHEN t.type IN ('SALE', 'REFUND') THEN 1 END) as tx_count,
                COALESCE(SUM(t.net_amount), 0) as total_sales,
                COALESCE(SUM(t.tax_amount), 0) as total_tax,
                COALESCE(SUM(t.gift_card_loads), 0) as total_gc_loads,
                COALESCE(SUM(CASE WHEN d.device_type = 'COUNTER' THEN t.net_amount ELSE 0 END), 0) as counter_sales,
                COALESCE(SUM(CASE WHEN d.device_type = 'SELF_CHECKOUT' THEN t.net_amount ELSE 0 END), 0) as self_checkout_sales
            FROM transactions t
            LEFT JOIN devices d ON d.store_id = t.store_id AND d.device_id = t.device_id
            WHERE t.store_id = ? AND t.business_date = ? AND t.status = 'COMPLETED'
        """, (store_id, date)).fetchone()

        tx_count = headline["tx_count"] or 0
        total_sales = float(headline["total_sales"] or 0.0)
        avg_basket = round(total_sales / tx_count, 2) if tx_count > 0 else 0.0

        # 2. Sales by Hour (07:00 to 21:00)
        hourly_rows = conn.execute("""
            SELECT
                strftime('%H:00', started_at) as hour,
                COALESCE(SUM(net_amount), 0) as sales,
                COUNT(*) as count
            FROM transactions
            WHERE store_id = ? AND business_date = ? AND status = 'COMPLETED' AND type IN ('SALE', 'REFUND')
            GROUP BY hour
            ORDER BY hour ASC
        """, (store_id, date)).fetchall()

        # Build full 07:00 to 21:00 hour range
        hourly_map = {r["hour"]: {"sales": round(float(r["sales"]), 2), "count": r["count"]} for r in hourly_rows}
        sales_by_hour = []
        for h in range(7, 22):
            h_str = f"{h:02d}:00"
            entry = hourly_map.get(h_str, {"sales": 0.0, "count": 0})
            sales_by_hour.append({"hour": h_str, "sales": entry["sales"], "count": entry["count"]})

        # 3. Tenders Breakdown
        tender_rows = conn.execute("""
            SELECT
                COALESCE(UPPER(json_extract(tl.extra_data, '$.type')), UPPER(json_extract(tl.extra_data, '$.method'))) as tender_type,
                COUNT(*) as count,
                ROUND(SUM(tl.amount), 2) as amount
            FROM transaction_lines tl
            JOIN transactions t ON tl.transaction_id = t.id
            WHERE t.store_id = ? AND t.business_date = ? AND t.status = 'COMPLETED'
              AND tl.line_type = 'TENDER'
            GROUP BY tender_type
            ORDER BY amount DESC
        """, (store_id, date)).fetchall()
        tenders = [dict(r) for r in tender_rows if r["tender_type"]]

        # 4. Departments Breakdown
        dept_rows = conn.execute("""
            SELECT
                tl.dept_code,
                COALESCE(d.name, 'Other') as dept_name,
                ROUND(SUM(tl.qty), 1) as quantity,
                ROUND(SUM(tl.amount), 2) as sales
            FROM transaction_lines tl
            JOIN transactions t ON tl.transaction_id = t.id
            LEFT JOIN departments d ON d.store_id = t.store_id AND d.code = tl.dept_code
            WHERE t.store_id = ? AND t.business_date = ? AND t.status = 'COMPLETED'
              AND tl.line_type = 'ITEM' AND tl.status != 'VOID'
            GROUP BY tl.dept_code
            ORDER BY sales DESC
        """, (store_id, date)).fetchall()
        departments = [dict(r) for r in dept_rows if r["dept_code"]]

        # 5. Security Watch List: voids, cancelled txs, refunds, no-sales, cash drops (newest first)
        watch_rows = conn.execute("""
            SELECT
                e.id, e.seq, e.event_type, e.device_id, e.staff_id,
                COALESCE(s.name, 'Kiosk / Self') as staff_name,
                e.timestamp, e.amount, e.details
            FROM events e
            LEFT JOIN staff s ON s.store_id = e.store_id AND s.staff_id = e.staff_id
            WHERE e.store_id = ? AND e.business_date = ?
            ORDER BY e.timestamp DESC LIMIT 50
        """, (store_id, date)).fetchall()
        watch_list = [dict(r) for r in watch_rows]

        # Available dates & stores
        dates_rows = conn.execute("SELECT DISTINCT business_date FROM transactions ORDER BY business_date DESC").fetchall()
        available_dates = [r["business_date"] for r in dates_rows]

        stores_rows = conn.execute("SELECT store_id, store_name FROM stores ORDER BY store_id ASC").fetchall()
        available_stores = [dict(r) for r in stores_rows]

        return {
            "store_id": store_id,
            "business_date": date,
            "headline": {
                "total_sales": total_sales,
                "counter_sales": float(headline["counter_sales"] or 0.0),
                "self_checkout_sales": float(headline["self_checkout_sales"] or 0.0),
                "transactions_count": tx_count,
                "average_basket": avg_basket,
                "gift_card_loads": float(headline["total_gc_loads"] or 0.0),
                "total_tax": float(headline["total_tax"] or 0.0)
            },
            "sales_by_hour": sales_by_hour,
            "tenders": tenders,
            "departments": departments,
            "watch_list": watch_list,
            "available_dates": available_dates,
            "available_stores": available_stores
        }
