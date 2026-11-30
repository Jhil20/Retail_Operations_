"""Business accounts API router: accounts catalog and monthly statements."""

from fastapi import APIRouter, Query, HTTPException
from typing import Optional, List, Dict, Any
from backend.db.database import get_db
from backend.accounts.manager import get_business_accounts, get_monthly_statement

router = APIRouter(prefix="/api/accounts", tags=["Business Accounts"])

@router.get("")
def list_accounts(store_id: Optional[str] = Query(None)):
    with get_db() as conn:
        accounts = get_business_accounts(conn, store_id)
        return accounts

@router.get("/{account_id}/statement")
def get_statement(
    account_id: str,
    year: int = Query(2026),
    month: int = Query(10)
):
    with get_db() as conn:
        statement = get_monthly_statement(conn, account_id, year, month)
        if "error" in statement:
            raise HTTPException(status_code=404, detail=statement["error"])
        return statement
