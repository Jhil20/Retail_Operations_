"""Daily loss prevention anomaly detector and narrative generator (Module 5C)."""

import json
from decimal import Decimal
from typing import Dict, Any, List, Optional
from backend.db.database import get_db

def generate_loss_prevention_summary(
    conn,
    store_id: Optional[str] = None,
    business_date: Optional[str] = None
) -> Dict[str, Any]:
    """
    Detects security anomalies with code and rules first,
    ranks by risk level, and generates an executive summary with transaction links.
    """
    date_filter = business_date or "2026-10-06"
    store_filter = store_id or "BL01"

    incidents: List[Dict[str, Any]] = []

    # 1. Check for clusters of line voids
    void_rows = conn.execute("""
        SELECT e.staff_id, s.name as staff_name, e.device_id, COUNT(*) as count, SUM(e.amount) as total_amt,
               GROUP_CONCAT(e.seq) as seq_list
        FROM events e
        LEFT JOIN staff s ON s.store_id = e.store_id AND s.staff_id = e.staff_id
        WHERE e.event_type = 'VOID_LINE' AND e.store_id = ? AND e.business_date = ?
        GROUP BY e.staff_id, e.device_id
        HAVING count >= 2
    """, (store_filter, date_filter)).fetchall()

    for r in void_rows:
        seqs = [int(s) for s in r["seq_list"].split(",")]
        incidents.append({
            "severity": "HIGH" if r["count"] >= 4 else "MEDIUM",
            "category": "VOID_CLUSTER",
            "title": f"Cluster of Line Voids ({r['count']} voids)",
            "description": f"Staff {r['staff_name']} (ID {r['staff_id']}) on device {r['device_id']} performed {r['count']} item line voids totaling ${r['total_amt']:.2f}.",
            "transaction_seqs": seqs,
            "staff_id": r["staff_id"],
            "device_id": r["device_id"],
            "amount": float(r["total_amt"])
        })

    # 2. Check for No-Sale drawer openings
    nosale_rows = conn.execute("""
        SELECT e.staff_id, s.name as staff_name, e.device_id, COUNT(*) as count,
               GROUP_CONCAT(e.seq) as seq_list
        FROM events e
        LEFT JOIN staff s ON s.store_id = e.store_id AND s.staff_id = e.staff_id
        WHERE e.event_type = 'NO_SALE' AND e.store_id = ? AND e.business_date = ?
        GROUP BY e.staff_id, e.device_id
    """, (store_filter, date_filter)).fetchall()

    for r in nosale_rows:
        seqs = [int(s) for s in r["seq_list"].split(",")]
        incidents.append({
            "severity": "MEDIUM",
            "category": "NO_SALE_ACTIVITY",
            "title": f"No-Sale Drawer Openings ({r['count']} events)",
            "description": f"Cash drawer opened {r['count']} time(s) without a transaction by staff {r['staff_name']} (ID {r['staff_id']}) on register {r['device_id']}.",
            "transaction_seqs": seqs,
            "staff_id": r["staff_id"],
            "device_id": r["device_id"],
            "amount": 0.00
        })

    # 3. Check for refunds without matching original sale
    refund_rows = conn.execute("""
        SELECT t.seq, t.staff_id, s.name as staff_name, t.device_id, t.net_amount, t.original_seq
        FROM transactions t
        LEFT JOIN staff s ON s.store_id = t.store_id AND s.staff_id = t.staff_id
        WHERE t.type = 'REFUND' AND t.store_id = ? AND t.business_date = ?
    """, (store_filter, date_filter)).fetchall()

    for r in refund_rows:
        orig = r["original_seq"]
        matched = False
        if orig:
            m = conn.execute(
                "SELECT 1 FROM transactions WHERE store_id = ? AND seq = ?", (store_filter, orig)
            ).fetchone()
            matched = bool(m)

        if not matched:
            incidents.append({
                "severity": "HIGH",
                "category": "ORPHAN_REFUND",
                "title": f"Refund Without Verified Original Sale (Tx #{r['seq']})",
                "description": f"Refund of ${abs(float(r['net_amount'])):.2f} processed by {r['staff_name']} (ID {r['staff_id']}) on register {r['device_id']} referencing non-existent original sale #{orig or 'None'}.",
                "transaction_seqs": [r["seq"]],
                "staff_id": r["staff_id"],
                "device_id": r["device_id"],
                "amount": abs(float(r["net_amount"]))
            })

    # 4. Check for Cancelled Cash Drops
    drop_rows = conn.execute("""
        SELECT t.seq, t.staff_id, s.name as staff_name, t.device_id, tl.amount, tl.extra_data
        FROM transactions t
        JOIN transaction_lines tl ON t.id = tl.transaction_id
        LEFT JOIN staff s ON s.store_id = t.store_id AND s.staff_id = t.staff_id
        WHERE tl.line_type = 'CASH_DROP' AND tl.status = 'CANCELLED'
          AND t.store_id = ? AND t.business_date = ?
    """, (store_filter, date_filter)).fetchall()

    for r in drop_rows:
        incidents.append({
            "severity": "HIGH",
            "category": "CANCELLED_CASH_DROP",
            "title": f"Cancelled Safe Cash Drop (Tx #{r['seq']})",
            "description": f"A cash drop of ${float(r['amount']):.2f} to safe was initiated on register {r['device_id']} by {r['staff_name']} but marked CANCELLED.",
            "transaction_seqs": [r["seq"]],
            "staff_id": r["staff_id"],
            "device_id": r["device_id"],
            "amount": float(r["amount"])
        })

    # 5. Check for Shift Cash Shortages
    shift_rows = conn.execute("""
        SELECT shift_no, opening_float, counted_cash, expected_cash, cash_variance
        FROM shift_summaries
        WHERE store_id = ? AND business_date = ? AND cash_variance < -5.00
    """, (store_filter, date_filter)).fetchall()

    for s in shift_rows:
        incidents.append({
            "severity": "HIGH" if s["cash_variance"] < -20.00 else "MEDIUM",
            "category": "CASH_SHORTAGE",
            "title": f"Cash Drawer Shortage (Shift {s['shift_no']})",
            "description": f"Shift {s['shift_no']} closed with cash short by ${abs(float(s['cash_variance'])):.2f} (Counted ${float(s['counted_cash']):.2f} vs Expected ${float(s['expected_cash']):.2f}).",
            "transaction_seqs": [],
            "staff_id": None,
            "device_id": None,
            "amount": abs(float(s["cash_variance"]))
        })

    # Sort incidents by severity
    severity_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    incidents.sort(key=lambda x: severity_order.get(x["severity"], 4))

    # Generate synthesized executive narrative
    summary_lines = []
    summary_lines.append(f"**Loss Prevention Daily Briefing — {store_filter} ({date_filter})**")
    if incidents:
        summary_lines.append(f"Detected **{len(incidents)} unusual security event(s)** requiring owner attention:")
        for idx, inc in enumerate(incidents, start=1):
            tx_links = " ".join([f"[Tx #{seq}](/transactions?seq={seq})" for seq in inc["transaction_seqs"]])
            link_part = f" Behind it: {tx_links}." if tx_links else ""
            summary_lines.append(f"{idx}. **[{inc['severity']}] {inc['title']}**: {inc['description']}{link_part}")
    else:
        summary_lines.append("No unusual loss prevention events or cash drawer variances detected for this business day. All register activity operated within normal variance thresholds.")

    return {
        "store_id": store_filter,
        "business_date": date_filter,
        "incident_count": len(incidents),
        "high_severity_count": sum(1 for i in incidents if i["severity"] in ("CRITICAL", "HIGH")),
        "incidents": incidents,
        "narrative": "\n\n".join(summary_lines)
    }
