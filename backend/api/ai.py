"""AI Features API router: Natural language Q&A (5B) and Loss prevention (5C)."""

from fastapi import APIRouter, Query, Body, HTTPException
from typing import Optional, Dict, Any
from backend.db.database import get_db
from backend.ai.query_tools import answer_plain_english_question
from backend.ai.loss_prevention import generate_loss_prevention_summary

router = APIRouter(prefix="/api/ai", tags=["AI Operations (Modules 5B & 5C)"])

@router.post("/ask")
def ask_stores_endpoint(
    payload: Dict[str, Any] = Body(..., example={"question": "How did bakery sales do this week compared with last week?"})
):
    question = payload.get("question", "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    with get_db() as conn:
        result = answer_plain_english_question(conn, question)
        return result

@router.get("/loss-prevention")
def get_loss_prevention(
    store_id: Optional[str] = Query("BL01"),
    date: Optional[str] = Query("2026-10-06")
):
    with get_db() as conn:
        res = generate_loss_prevention_summary(conn, store_id=store_id, business_date=date)
        return res
