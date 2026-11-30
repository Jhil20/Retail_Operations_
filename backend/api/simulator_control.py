"""Simulator control and import audit API router."""

from fastapi import APIRouter, Query, Body, HTTPException
from typing import Optional, Dict, Any, List
from pathlib import Path
from backend.db.database import get_db
from backend.connector.watcher import scan_outbox
from simulator.hub_simulator import HubSimulator

router = APIRouter(prefix="/api/simulator", tags=["Simulator & Ingestion Audit"])

@router.post("/scan")
def trigger_outbox_scan(outbox_dir: Optional[str] = None):
    """Triggers connector watcher to scan outbox and ingest new files safely."""
    path = Path(outbox_dir) if outbox_dir else None
    if path:
        res = scan_outbox(outbox_dir=path)
    else:
        res = scan_outbox()
    return res

@router.post("/re-emit")
def trigger_re_emit(
    payload: Dict[str, Any] = Body(..., example={"filename": "TLOG_BL01_000001.xml"})
):
    """Asks simulator to re-emit an already sent file to test idempotency live."""
    filename = payload.get("filename", "TLOG_BL01_000001.xml")
    sim = HubSimulator()
    emitted = sim.re_emit_file(filename)
    if not emitted:
        raise HTTPException(status_code=404, detail=f"File {filename} not found.")

    # Automatically trigger scan so platform ingests it immediately
    scan_res = scan_outbox(outbox_dir=sim.outbox_dir)
    return {
        "status": "RE_EMITTED",
        "file": filename,
        "emitted_to": str(emitted),
        "platform_scan_result": scan_res
    }

@router.post("/emit-damaged")
def trigger_emit_damaged(
    payload: Dict[str, Any] = Body(default={}, example={"filename": "TLOG_BL01_999999_DAMAGED.xml"})
):
    """Asks simulator to emit an intentionally damaged file to test quarantine live."""
    filename = payload.get("filename", "TLOG_BL01_999999_DAMAGED.xml")
    sim = HubSimulator()
    emitted = sim.emit_damaged_file(filename)

    # Automatically trigger scan so platform quarantines it
    scan_res = scan_outbox(outbox_dir=sim.outbox_dir)
    return {
        "status": "EMITTED_DAMAGED",
        "file": filename,
        "emitted_to": str(emitted),
        "platform_scan_result": scan_res
    }

@router.get("/audit/logs")
def get_audit_logs(limit: int = Query(100), offset: int = Query(0)):
    """Returns import audit logs: file, format, counts accepted, duplicates skipped, rows flagged."""
    with get_db() as conn:
        total = conn.execute("SELECT COUNT(*) as count FROM import_audit_logs").fetchone()["count"]
        rows = conn.execute("""
            SELECT id, file_name, file_format, file_type, store_id, business_date,
                   imported_at, status, records_accepted, duplicates_skipped, rows_flagged, error_message
            FROM import_audit_logs
            ORDER BY imported_at DESC LIMIT ? OFFSET ?
        """, (limit, offset)).fetchall()
        return {
            "total": total,
            "logs": [dict(r) for r in rows]
        }

@router.get("/audit/quarantine")
def get_quarantined_files():
    """Returns all files currently quarantined with parse error reasons."""
    with get_db() as conn:
        rows = conn.execute("""
            SELECT id, file_name, file_path, quarantined_at, reason, raw_content_preview, resolved
            FROM quarantine_records
            ORDER BY quarantined_at DESC
        """).fetchall()
        return [dict(r) for r in rows]
