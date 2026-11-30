"""Main FastAPI Application for Brightleaf Market Operations Platform."""

import asyncio
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from backend.config import BASE_DIR, OUTBOX_PATH, INBOX_PATH
from backend.db.database import init_db, get_db
from backend.db.seed import seed_master_data
from backend.connector.watcher import scan_outbox
from backend.reconciliation.engine import run_all_reconciliations

# Import API routers
from backend.api.dashboard import router as dashboard_router
from backend.api.transactions import router as transactions_router
from backend.api.reconciliation import router as reconciliation_router
from backend.api.pricelist import router as pricelist_router
from backend.api.accounts import router as accounts_router
from backend.api.invoices import router as invoices_router
from backend.api.ai import router as ai_router
from backend.api.simulator_control import router as simulator_router

app = FastAPI(
    title="Brightleaf Market — Retail Operations Platform",
    description="Multi-store operations platform integrating in-store hubs via safe file exchange, live reconciliation, central price management, and deterministic AI invoice processing.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# CORS middleware for development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API Routers
app.include_router(dashboard_router)
app.include_router(transactions_router)
app.include_router(reconciliation_router)
app.include_router(pricelist_router)
app.include_router(accounts_router)
app.include_router(invoices_router)
app.include_router(ai_router)
app.include_router(simulator_router)

# Mount static frontend
STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

@app.get("/")
def serve_index():
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return {"message": "Brightleaf Market Operations Platform API is running. Visit /docs for OpenAPI documentation."}

@app.get("/api/health")
def health_check():
    return {
        "status": "HEALTHY",
        "platform": "Brightleaf Retail Operations Platform",
        "hub_outbox": str(OUTBOX_PATH),
        "hub_inbox": str(INBOX_PATH)
    }

async def background_hub_watcher():
    """Periodic background watcher that checks for newly arrived files."""
    while True:
        try:
            scan_outbox()
        except Exception:
            pass
        await asyncio.sleep(15)  # Scan every 15 seconds

@app.on_event("startup")
async def startup_event():
    # Initialize DB & Seed master data
    init_db()
    seed_master_data()
    # Initial scan of outbox
    scan_outbox()
    # Initial reconciliation run
    with get_db() as conn:
        run_all_reconciliations(conn)
    # Start background watcher
    asyncio.create_task(background_hub_watcher())

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000, reload=True)
