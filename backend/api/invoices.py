"""Supplier invoices API router: extraction, code validation, margins, purchase save."""

import os
import shutil
import json
from datetime import datetime
from pathlib import Path
from fastapi import APIRouter, UploadFile, File, Form, Query, HTTPException, Body
from typing import Optional, List, Dict, Any

from backend.config import INVOICES_DIR, DATA_DIR
from backend.db.database import get_db
from backend.ai.invoice_extractor import process_and_validate_invoice

router = APIRouter(prefix="/api/invoices", tags=["Invoices (Module 5A)"])

@router.get("/samples")
def list_sample_invoices():
    """Lists the 6 provided sample supplier invoices."""
    if not INVOICES_DIR.exists():
        return []

    samples = []
    for f in INVOICES_DIR.iterdir():
        if f.is_file() and not f.name.startswith("."):
            samples.append({
                "file_name": f.name,
                "file_size": f.stat().st_size,
                "file_type": "PDF" if f.suffix.lower() == ".pdf" else "PHOTO",
                "supplier_hint": f.name.split("_")[0]
            })
    return sorted(samples, key=lambda x: x["file_name"])

@router.post("/extract")
async def extract_invoice_endpoint(
    sample_name: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    target_margin: float = Form(40.0),
    store_id: str = Form("BL01")
):
    """
    Extracts invoice data from either an uploaded file or one of the provided samples.
    Validates with code, computes unit costs, matches catalog items, calculates margins.
    """
    if file:
        upload_path = DATA_DIR / "uploads" / file.filename
        upload_path.parent.mkdir(parents=True, exist_ok=True)
        with open(upload_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        target_path = upload_path
    elif sample_name:
        target_path = INVOICES_DIR / sample_name
        if not target_path.exists():
            raise HTTPException(status_code=404, detail=f"Sample invoice '{sample_name}' not found.")
    else:
        raise HTTPException(status_code=400, detail="Must provide either an uploaded file or sample_name.")

    with get_db() as conn:
        result = process_and_validate_invoice(target_path, conn, target_margin=target_margin, store_id=store_id)
        return result

@router.post("/save-purchase")
def save_purchase(
    payload: Dict[str, Any] = Body(...)
):
    """Saves a reviewed supplier invoice into the purchases table."""
    inv_no = payload.get("invoice_number", "UNKNOWN")
    supp = payload.get("supplier_name", "UNKNOWN")
    inv_date = payload.get("invoice_date", datetime.now().strftime("%Y-%m-%d"))
    subtotal = payload.get("subtotal", 0.0)
    fees = payload.get("fees", 0.0)
    discounts = payload.get("discounts", 0.0)
    total = payload.get("total", 0.0)
    file_name = payload.get("file_name", "")
    lines = payload.get("lines", [])

    with get_db() as conn:
        cur = conn.execute("""
            INSERT INTO purchases (
                invoice_number, supplier_name, invoice_date, subtotal,
                fees, discounts, total_amount, status, file_name,
                raw_extraction, lines, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            inv_no, supp, inv_date, subtotal, fees, discounts, total,
            "SAVED", file_name, json.dumps(payload), json.dumps(lines),
            datetime.now().isoformat()
        ))
        purchase_id = cur.lastrowid
        return {
            "status": "SAVED",
            "purchase_id": purchase_id,
            "message": f"Invoice {inv_no} saved successfully as purchase."
        }

@router.get("/purchases")
def list_purchases():
    with get_db() as conn:
        rows = conn.execute("""
            SELECT id, invoice_number, supplier_name, invoice_date, subtotal, fees, discounts, total_amount, status, created_at
            FROM purchases
            ORDER BY created_at DESC
        """).fetchall()
        return [dict(r) for r in rows]
