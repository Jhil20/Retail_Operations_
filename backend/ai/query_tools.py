"""Safe natural language query engine with validated query tools and AI Text-to-SQL (Module 5B)."""

import json
import re
from decimal import Decimal
from typing import Dict, Any, List, Optional, Tuple
from backend.db.database import get_db
from backend.config import HUGGINGFACE_API_KEY, HF_CHAT_MODEL
from backend.ai.hf_client import is_hf_configured, call_hf_synthesize_answer, call_hf_generate_sql

# ---------------------------------------------------------------------------
# Tool 1: Compare Department Sales Across Periods
# ---------------------------------------------------------------------------
def tool_compare_department_sales(
    conn,
    department: str = "Bakery",
    week_a_start: str = "2026-10-01",
    week_a_end: str = "2026-10-07",
    week_b_start: str = "2026-10-08",
    week_b_end: str = "2026-10-14",
    store_id: Optional[str] = None
) -> Dict[str, Any]:
    """Compares department sales across two weekly periods."""
    sql = """
        SELECT
            CASE
                WHEN t.business_date BETWEEN ? AND ? THEN 'Week 1 (Oct 1-7)'
                WHEN t.business_date BETWEEN ? AND ? THEN 'Week 2 (Oct 8-14)'
            END as period,
            d.name as department_name,
            COUNT(DISTINCT t.id) as transaction_count,
            SUM(tl.qty) as units_sold,
            ROUND(SUM(tl.amount), 2) as total_sales
        FROM transaction_lines tl
        JOIN transactions t ON tl.transaction_id = t.id
        JOIN departments d ON d.store_id = t.store_id AND d.code = tl.dept_code
        WHERE (t.business_date BETWEEN ? AND ? OR t.business_date BETWEEN ? AND ?)
          AND t.status = 'COMPLETED' AND tl.line_type = 'ITEM' AND tl.status != 'VOID'
          AND LOWER(d.name) LIKE ?
    """
    params = [
        week_a_start, week_a_end, week_b_start, week_b_end,
        week_a_start, week_a_end, week_b_start, week_b_end,
        f"%{department.lower()}%"
    ]
    if store_id:
        sql += " AND t.store_id = ?"
        params.append(store_id)
    sql += " GROUP BY period, d.name ORDER BY period ASC"

    rows = conn.execute(sql, params).fetchall()
    data = [dict(r) for r in rows]

    if len(data) >= 2:
        w1 = data[0]["total_sales"]
        w2 = data[1]["total_sales"]
        diff = round(w2 - w1, 2)
        pct = round((diff / w1) * 100, 1) if w1 > 0 else 0.0
        direction = "increased" if diff >= 0 else "decreased"
        ans = f"{department} sales {direction} by ${abs(diff):.2f} ({abs(pct):.1f}%), going from ${w1:.2f} in Week 1 to ${w2:.2f} in Week 2."
    elif len(data) == 1:
        ans = f"{department} sales recorded ${data[0]['total_sales']:.2f} with {data[0]['units_sold']} units sold in {data[0]['period']}."
    else:
        ans = f"No sales recorded for department '{department}' during the selected period."

    return {
        "tool_called": "compare_department_sales",
        "parameters": {
            "department": department,
            "week_1": f"{week_a_start} to {week_a_end}",
            "week_2": f"{week_b_start} to {week_b_end}",
            "store_id": store_id or "All stores"
        },
        "sql_query": sql.strip(),
        "answer": ans,
        "results": data
    }

# ---------------------------------------------------------------------------
# Tool 2: Store Revenue & Transaction Summary
# ---------------------------------------------------------------------------
def tool_store_revenue_summary(
    conn,
    store_id: Optional[str] = None,
    date: Optional[str] = None,
    start_date: str = "2026-10-01",
    end_date: str = "2026-10-14"
) -> Dict[str, Any]:
    """Retrieves overall net sales, taxes, grand total, and transaction counts."""
    sql = """
        SELECT
            t.store_id,
            s.store_name,
            COUNT(DISTINCT t.id) as total_transactions,
            ROUND(SUM(t.net_amount), 2) as net_sales,
            ROUND(SUM(t.tax_amount), 2) as tax_collected,
            ROUND(SUM(t.total_amount), 2) as grand_total,
            ROUND(AVG(t.total_amount), 2) as avg_basket
        FROM transactions t
        JOIN stores s ON s.store_id = t.store_id
        WHERE t.status = 'COMPLETED'
    """
    params = []
    if date:
        sql += " AND t.business_date = ?"
        params.append(date)
    else:
        sql += " AND t.business_date BETWEEN ? AND ?"
        params.extend([start_date, end_date])

    if store_id:
        sql += " AND t.store_id = ?"
        params.append(store_id)

    sql += " GROUP BY t.store_id, s.store_name ORDER BY grand_total DESC"

    rows = conn.execute(sql, params).fetchall()
    data = [dict(r) for r in rows]

    if data:
        lines = []
        for d in data:
            date_str = f"on {date}" if date else f"from {start_date} to {end_date}"
            lines.append(f"{d['store_name']} ({d['store_id']}) {date_str} generated ${d['grand_total']:,.2f} in total sales across {d['total_transactions']:,} transactions (Avg basket: ${d['avg_basket']:.2f}).")
        ans = " ".join(lines)
    else:
        ans = "No completed transactions found for the specified store and date range."

    return {
        "tool_called": "store_revenue_summary",
        "parameters": {"store_id": store_id or "All stores", "date": date or f"{start_date} to {end_date}"},
        "sql_query": sql.strip(),
        "answer": ans,
        "results": data
    }

# ---------------------------------------------------------------------------
# Tool 3: Tender & Payment Methods Breakdown
# ---------------------------------------------------------------------------
def tool_tender_breakdown(
    conn,
    store_id: Optional[str] = None,
    date: Optional[str] = None,
    start_date: str = "2026-10-01",
    end_date: str = "2026-10-14"
) -> Dict[str, Any]:
    """Breaks down revenue by payment method (Cash, Card, Mobile, Account, Gift)."""
    sql = """
        SELECT
            UPPER(COALESCE(json_extract(tl.extra_data, '$.type'), json_extract(tl.extra_data, '$.method'), tl.description, 'OTHER')) as tender_type,
            COUNT(DISTINCT t.id) as transaction_count,
            ROUND(SUM(tl.amount), 2) as total_amount
        FROM transaction_lines tl
        JOIN transactions t ON tl.transaction_id = t.id
        WHERE tl.line_type = 'TENDER' AND t.status = 'COMPLETED'
    """
    params = []
    if date:
        sql += " AND t.business_date = ?"
        params.append(date)
    else:
        sql += " AND t.business_date BETWEEN ? AND ?"
        params.extend([start_date, end_date])

    if store_id:
        sql += " AND t.store_id = ?"
        params.append(store_id)

    sql += " GROUP BY tender_type ORDER BY total_amount DESC"

    rows = conn.execute(sql, params).fetchall()
    data = [dict(r) for r in rows]

    total_sum = sum(d["total_amount"] for d in data) if data else 0.0
    for d in data:
        d["share_percent"] = round((d["total_amount"] / total_sum * 100), 1) if total_sum > 0 else 0.0

    if data:
        top = data[0]
        ans = f"Primary payment tender was {top['tender_type']} totaling ${top['total_amount']:,.2f} ({top['share_percent']}%), out of ${total_sum:,.2f} total tender volume."
    else:
        ans = "No tender transactions found for the specified period."

    return {
        "tool_called": "tender_breakdown",
        "parameters": {"store_id": store_id or "All stores", "date": date or f"{start_date} to {end_date}"},
        "sql_query": sql.strip(),
        "answer": ans,
        "results": data
    }

# ---------------------------------------------------------------------------
# Tool 4: Register (Counter) vs Kiosk (Self-Checkout) Comparison
# ---------------------------------------------------------------------------
def tool_device_comparison(
    conn,
    store_id: Optional[str] = None,
    date: Optional[str] = None
) -> Dict[str, Any]:
    """Compares cashier registers (R*) with self-checkout kiosks (K*)."""
    sql = """
        SELECT
            CASE
                WHEN t.device_id LIKE 'K%' THEN 'Self-Checkout Kiosk'
                ELSE 'Cashier Counter Register'
            END as checkout_type,
            COUNT(DISTINCT t.id) as transaction_count,
            ROUND(SUM(t.total_amount), 2) as total_revenue,
            ROUND(AVG(t.total_amount), 2) as avg_basket
        FROM transactions t
        WHERE t.status = 'COMPLETED'
    """
    params = []
    if date:
        sql += " AND t.business_date = ?"
        params.append(date)
    if store_id:
        sql += " AND t.store_id = ?"
        params.append(store_id)

    sql += " GROUP BY checkout_type ORDER BY total_revenue DESC"

    rows = conn.execute(sql, params).fetchall()
    data = [dict(r) for r in rows]

    if len(data) >= 2:
        ans = f"{data[0]['checkout_type']} led volume with {data[0]['transaction_count']:,} transactions (${data[0]['total_revenue']:,.2f}), while {data[1]['checkout_type']} handled {data[1]['transaction_count']:,} transactions (${data[1]['total_revenue']:,.2f})."
    elif len(data) == 1:
        ans = f"{data[0]['checkout_type']} handled {data[0]['transaction_count']:,} transactions totaling ${data[0]['total_revenue']:,.2f}."
    else:
        ans = "No device transaction logs found."

    return {
        "tool_called": "device_comparison",
        "parameters": {"store_id": store_id or "All stores", "date": date or "All dates"},
        "sql_query": sql.strip(),
        "answer": ans,
        "results": data
    }

# ---------------------------------------------------------------------------
# Tool 5: Refunds & Returns Summary
# ---------------------------------------------------------------------------
def tool_refunds_summary(
    conn,
    store_id: Optional[str] = None,
    date: Optional[str] = None
) -> Dict[str, Any]:
    """Summarizes customer returns and refund amounts."""
    sql = """
        SELECT
            t.store_id,
            COUNT(DISTINCT t.id) as refund_count,
            ROUND(SUM(ABS(t.total_amount)), 2) as total_refunded
        FROM transactions t
        WHERE t.type = 'REFUND'
    """
    params = []
    if date:
        sql += " AND t.business_date = ?"
        params.append(date)
    if store_id:
        sql += " AND t.store_id = ?"
        params.append(store_id)
    sql += " GROUP BY t.store_id"

    rows = conn.execute(sql, params).fetchall()
    data = [dict(r) for r in rows]

    total_ref = sum(d["total_refunded"] for d in data) if data else 0.0
    total_count = sum(d["refund_count"] for d in data) if data else 0

    ans = f"Recorded {total_count} customer refunds totaling ${total_ref:.2f} across the requested period."
    return {
        "tool_called": "refunds_summary",
        "parameters": {"store_id": store_id or "All stores", "date": date or "All dates"},
        "sql_query": sql.strip(),
        "answer": ans,
        "results": data
    }

# ---------------------------------------------------------------------------
# Tool 6: Price & Catalog Lookup
# ---------------------------------------------------------------------------
def tool_price_lookup(
    conn,
    search_term: str,
    store_id: Optional[str] = None
) -> Dict[str, Any]:
    """Searches store catalog for product prices and departments."""
    sql = """
        SELECT
            i.item_code,
            i.description,
            d.name as department_name,
            ROUND(i.price, 2) as current_price,
            i.store_id
        FROM items i
        LEFT JOIN departments d ON d.store_id = i.store_id AND d.code = i.dept_code
        WHERE LOWER(i.description) LIKE ?
    """
    params = [f"%{search_term.lower()}%"]
    if store_id:
        sql += " AND i.store_id = ?"
        params.append(store_id)
    sql += " LIMIT 10"

    rows = conn.execute(sql, params).fetchall()
    data = [dict(r) for r in rows]

    if data:
        top = data[0]
        ans = f"Found '{top['description']}' (Item {top['item_code']}) priced at ${top['current_price']:.2f} in {top['department_name'] or 'General'}."
    else:
        ans = f"No catalog items found matching '{search_term}'."

    return {
        "tool_called": "price_lookup",
        "parameters": {"search_term": search_term, "store_id": store_id or "All stores"},
        "sql_query": sql.strip(),
        "answer": ans,
        "results": data
    }

# ---------------------------------------------------------------------------
# Tool 7: Voids by Staff
# ---------------------------------------------------------------------------
def tool_voids_by_staff(
    conn,
    start_date: str = "2026-10-01",
    end_date: str = "2026-10-14",
    store_id: Optional[str] = None
) -> Dict[str, Any]:
    """Finds staff members ranked by number of voided lines."""
    sql = """
        SELECT
            e.staff_id,
            COALESCE(s.name, 'Kiosk / Unattended') as staff_name,
            e.store_id,
            COUNT(*) as void_count,
            ROUND(SUM(e.amount), 2) as total_void_amount
        FROM events e
        LEFT JOIN staff s ON s.store_id = e.store_id AND s.staff_id = e.staff_id
        WHERE e.event_type = 'VOID_LINE'
          AND e.business_date BETWEEN ? AND ?
    """
    params = [start_date, end_date]
    if store_id:
        sql += " AND e.store_id = ?"
        params.append(store_id)
    sql += " GROUP BY e.store_id, e.staff_id ORDER BY void_count DESC"

    rows = conn.execute(sql, params).fetchall()
    data = [dict(r) for r in rows]

    if data:
        top = data[0]
        ans = f"Staff member {top['staff_name']} (ID {top['staff_id']} at {top['store_id']}) had the most voids in October with {top['void_count']} voided lines totaling ${top['total_void_amount']:.2f}."
    else:
        ans = "No line voids recorded in the specified date range."

    return {
        "tool_called": "voids_by_staff",
        "parameters": {"start_date": start_date, "end_date": end_date, "store_id": store_id or "All stores"},
        "sql_query": sql.strip(),
        "answer": ans,
        "results": data
    }

# ---------------------------------------------------------------------------
# Tool 8: Top Selling Items
# ---------------------------------------------------------------------------
def tool_top_selling_items(
    conn,
    start_date: str = "2026-10-01",
    end_date: str = "2026-10-14",
    store_id: Optional[str] = None,
    limit: int = 10
) -> Dict[str, Any]:
    """Finds top selling items by revenue and quantity."""
    sql = """
        SELECT
            tl.item_code,
            tl.description,
            d.name as department_name,
            ROUND(SUM(tl.qty), 1) as total_units_sold,
            ROUND(SUM(tl.amount), 2) as total_revenue
        FROM transaction_lines tl
        JOIN transactions t ON tl.transaction_id = t.id
        LEFT JOIN departments d ON d.store_id = t.store_id AND d.code = tl.dept_code
        WHERE t.business_date BETWEEN ? AND ? AND t.status = 'COMPLETED'
          AND tl.line_type = 'ITEM' AND tl.status != 'VOID'
    """
    params = [start_date, end_date]
    if store_id:
        sql += " AND t.store_id = ?"
        params.append(store_id)
    sql += " GROUP BY tl.item_code, tl.description ORDER BY total_revenue DESC LIMIT ?"
    params.append(limit)

    rows = conn.execute(sql, params).fetchall()
    data = [dict(r) for r in rows]

    if data:
        top = data[0]
        ans = f"The top-selling item is '{top['description']}' generating ${top['total_revenue']:.2f} across {top['total_units_sold']} units sold."
    else:
        ans = "No sales recorded in the specified period."

    return {
        "tool_called": "top_selling_items",
        "parameters": {"start_date": start_date, "end_date": end_date, "limit": limit, "store_id": store_id or "All stores"},
        "sql_query": sql.strip(),
        "answer": ans,
        "results": data
    }

# ---------------------------------------------------------------------------
# Tool 9: Cash Variances
# ---------------------------------------------------------------------------
def tool_cash_variances(
    conn,
    start_date: str = "2026-10-01",
    end_date: str = "2026-10-14",
    store_id: Optional[str] = None
) -> Dict[str, Any]:
    """Finds shifts with cash drawer variances (counted cash != expected cash)."""
    sql = """
        SELECT
            store_id, business_date, shift_no, opening_float,
            counted_cash, expected_cash, cash_variance
        FROM shift_summaries
        WHERE business_date BETWEEN ? AND ?
          AND cash_variance != 0.00
    """
    params = [start_date, end_date]
    if store_id:
        sql += " AND store_id = ?"
        params.append(store_id)
    sql += " ORDER BY ABS(cash_variance) DESC"

    rows = conn.execute(sql, params).fetchall()
    data = [dict(r) for r in rows]

    if data:
        ans = f"Found {len(data)} shifts with cash variances. Largest variance was store {data[0]['store_id']} on {data[0]['business_date']} shift {data[0]['shift_no']} with a variance of ${data[0]['cash_variance']:.2f}."
    else:
        ans = "All shift drawers balanced perfectly with zero cash variance in the period."

    return {
        "tool_called": "cash_variances",
        "parameters": {"start_date": start_date, "end_date": end_date, "store_id": store_id or "All stores"},
        "sql_query": sql.strip(),
        "answer": ans,
        "results": data
    }

# ---------------------------------------------------------------------------
# Safe SQL Execution Helper
# ---------------------------------------------------------------------------
def execute_safe_sql(conn, sql: str) -> Optional[List[Dict[str, Any]]]:
    """Validates that a generated query is strictly a read-only SELECT and executes it safely."""
    clean = sql.strip().strip(";").strip()
    upper = clean.upper()
    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        return None
    for forbidden in ["INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "PRAGMA", "ATTACH", "DETACH", "REPLACE"]:
        if re.search(r"\b" + forbidden + r"\b", upper):
            return None
    try:
        if "LIMIT" not in upper:
            clean += " LIMIT 25"
        rows = conn.execute(clean).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return None

# ---------------------------------------------------------------------------
# Main Routing Function
# ---------------------------------------------------------------------------
def answer_plain_english_question(conn, question: str) -> Dict[str, Any]:
    """
    Routes plain-English owner questions to safe query tools or AI Text-to-SQL.
    Never defaults to an unrelated question when an unknown question is received.
    """
    q = question.lower().strip()

    # 1. Filter unanswerable out-of-scope questions (using whole word boundaries)
    unanswerable_patterns = [r"\bfoot traffic\b", r"\bweather\b", r"\bfuture\b", r"\bforecast\b", r"\bshoes?\b", r"\bhair\b", r"\bclothing\b", r"\bcamera\b", r"\bparking\b", r"\bcars?\b", r"\bvehicles?\b"]
    if any(re.search(pattern, q) for pattern in unanswerable_patterns):
        return {
            "can_answer": False,
            "answer": "The available database only contains point-of-sale transaction logs, price lists, shift summaries, and invoices from October 1 to October 14, 2026. It does not track foot traffic, customer physical characteristics, weather, or future dates.",
            "tool_called": None,
            "parameters": {},
            "sql_query": None,
            "results": []
        }

    # 2. Try dynamic Hugging Face Text-to-SQL if configured
    if is_hf_configured():
        ai_sql = call_hf_generate_sql(question)
        if ai_sql:
            results = execute_safe_sql(conn, ai_sql)
            if results is not None and len(results) > 0:
                summary = call_hf_synthesize_answer(question, ai_sql, results) or f"Found {len(results)} matching records."
                return {
                    "can_answer": True,
                    "tool_called": "ai_text_to_sql",
                    "parameters": {"question": question},
                    "sql_query": ai_sql,
                    "answer": summary,
                    "results": results,
                    "ai_model": f"Hugging Face ({HF_CHAT_MODEL})"
                }

    # 3. Extract entities (store and date)
    store_id = None
    if "bl01" in q or "riverside" in q:
        store_id = "BL01"
    elif "bl02" in q or "old town" in q:
        store_id = "BL02"

    date_match = re.search(r"2026-10-(0[1-9]|1[0-4])", q)
    specific_date = date_match.group(0) if date_match else None
    if not specific_date:
        oct_match = re.search(r"(?:october|oct)\s*([1-9]|1[0-4])\b", q)
        if oct_match:
            day_num = int(oct_match.group(1))
            specific_date = f"2026-10-{day_num:02d}"

    # 4. Route to dedicated deterministic tools based on question semantics

    # A. Price Check / Catalog lookup
    if any(k in q for k in ["price of", "how much is", "cost of", "how much does", "price for", "item price"]):
        term = re.sub(r".*?(price of|how much is|cost of|how much does|price for)\s+", "", q)
        term = term.replace("cost", "").replace("?", "").strip()
        res = tool_price_lookup(conn, term, store_id=store_id)
        res["can_answer"] = True

    # B. Tender / Payment breakdown
    elif any(k in q for k in ["tender", "payment", "paid in cash", "cash vs", "card vs", "credit card", "apple pay", "mobile wallet", "gift card payment", "house account"]):
        res = tool_tender_breakdown(conn, store_id=store_id, date=specific_date)
        res["can_answer"] = True

    # C. Register vs Kiosk / Self-checkout comparison
    elif any(k in q for k in ["kiosk", "self-checkout", "self checkout", "counter vs", "register vs", "register r"]):
        res = tool_device_comparison(conn, store_id=store_id, date=specific_date)
        res["can_answer"] = True

    # D. Refunds & Returns
    elif any(k in q for k in ["refund", "return", "refunded"]):
        res = tool_refunds_summary(conn, store_id=store_id, date=specific_date)
        res["can_answer"] = True

    # E. Department Sales (matches ANY department: Produce, Dairy, Bakery, Grocery, Deli, Snacks, etc.)
    elif any(dept.lower() in q for dept in ["produce", "dairy", "grocery", "deli", "bakery", "beverage", "coffee", "tea", "snacks", "beer", "household", "meat", "sandwiches"]) or ("department" in q and "sales" in q):
        matched_dept = "Bakery"
        for candidate in ["Produce", "Dairy", "Grocery", "Deli", "Bakery", "Beverage", "Coffee", "Tea", "Snacks", "Beer", "Household", "Meat", "Sandwiches"]:
            if candidate.lower() in q:
                matched_dept = candidate
                break
        res = tool_compare_department_sales(conn, department=matched_dept, store_id=store_id)
        res["can_answer"] = True

    # F. Total Revenue / Sales / Turnover
    elif any(k in q for k in ["revenue", "total sales", "net sales", "how much did we make", "earnings", "make on", "sales on", "sales for", "performance"]):
        res = tool_store_revenue_summary(conn, store_id=store_id, date=specific_date)
        res["can_answer"] = True

    # G. Voids & Cashier Exceptions
    elif any(k in q for k in ["void", "staff", "cashier", "employee", "sweetheart"]):
        res = tool_voids_by_staff(conn, store_id=store_id)
        res["can_answer"] = True

    # H. Top Selling Items
    elif any(k in q for k in ["top", "best", "most sold", "popular", "highest revenue", "bestseller"]):
        res = tool_top_selling_items(conn, store_id=store_id)
        res["can_answer"] = True

    # I. Cash Drawer Variances / Float
    elif any(k in q for k in ["shortage", "variance", "drawer", "float", "short", "overage", "cash count"]):
        res = tool_cash_variances(conn, store_id=store_id)
        res["can_answer"] = True

    # J. Unrecognized Question -> Clear Guidance (NEVER defaults to Bakery!)
    else:
        return {
            "can_answer": False,
            "answer": f"I couldn't find data matching your question: '{question}'.\n\nYou can ask about:\n• Store sales & revenue (e.g. 'What were total sales at Riverside on October 5?')\n• Department comparisons ('How did Produce sales do this week?')\n• Payment methods ('How much was paid in cash vs card?')\n• Register vs kiosk volume ('How many sales on kiosks?')\n• Product price lookups ('What is the price of Honey?')\n• Cashier voids & exceptions ('Which staff had the most voids?')",
            "tool_called": None,
            "parameters": {"question": question},
            "sql_query": None,
            "results": [],
            "ai_model": "Guidance Router"
        }

    # If Hugging Face is configured, synthesize an executive summary
    if is_hf_configured() and res.get("sql_query") and res.get("results"):
        hf_summary = call_hf_synthesize_answer(question, res["sql_query"], res["results"])
        if hf_summary:
            res["answer"] = hf_summary
            res["ai_model"] = f"Hugging Face ({HF_CHAT_MODEL})"
        else:
            res["ai_model"] = "Deterministic Tool Router (HF Fallback)"
    else:
        res["ai_model"] = "Deterministic Tool Router"

    return res
