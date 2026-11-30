# Brightleaf Market — Multi-Store Retail Operations Platform

An enterprise back-office and retail operations platform built for **Brightleaf Market** (Store BL01 Riverside and Store BL02 Old Town). The platform seamlessly bridges legacy file-based Point of Sale (POS) Hub systems with modern relational accounting, real-time executive dashboards, automated reconciliation diagnostics, and deterministic AI intelligence.

---

## 🌟 Key Features

1. **Robust POS Hub File Connector (Module 1)**:
   - Ingests both **XML v2.1** (with minor cents conversion) and **JSON v3.0** formats.
   - Non-destructive, non-locking file scanner: **never moves, renames, locks, or deletes files in `outbox/`**.
   - Strict idempotency: file-level hash/name checking and atomic sequence-level duplicate skipping (`UNIQUE(store_id, seq)`).
   - Forensic quarantine engine for damaged or truncated files (`data/quarantine/`).
   - Audit logging and master reference cross-validation (flagging unknown devices, staff, or departments).

2. **Operations Dashboard & Transactions Explorer (Module 2)**:
   - Live multi-store KPI monitoring (Total Sales, Net Sales, Tax, Baskets, Voids, Refunds).
   - Hourly sales distribution and transaction volume curves.
   - Department and tender distribution breakdown.
   - Real-time security watchlist for voided items and cancelled transactions.
   - High-performance paginated transaction explorer with granular filter controls and JSON inspector.

3. **End-of-Day Reconciliation & Forensic Discrepancy Diagnostics (Module 3)**:
   - Automated recomputation of exact net sales, taxes, gift card loads, and grand totals from raw transaction lines.
   - Detailed reconciliation comparison across all departments, tenders, taxes, and shift cash.
   - Hub internal arithmetic verification (detects upstream math glitches).
   - Automated root-cause explanations for discrepancies:
     - Detects rogue Department 90 Gift Card inclusions (e.g. BL02 2026-10-03).
     - Identifies voided lines erroneously included in Hub EOD sales (e.g. BL01 2026-10-06).
     - Flags missing transaction spans caused by quarantined files (e.g. BL02 2026-10-07).
     - Identifies missing tender arrays on v3 transaction logs (e.g. BL01 2026-10-12).

4. **Pricelist Management & Business Accounts (Module 4)**:
   - Interactive store catalog browser.
   - Bulk price adjustments with rounding strategies (`end_in_9` / `.x9`, `.99`, or exact).
   - Live before-and-after preview table with margin calculations.
   - Spec rule validator enforcing POS constraints (E312, E315, E318, E320, E321, E330, E331, E410).
   - Atomic file generator writing `.PRICE_xxx.xml.tmp` and renaming atomically to `PRICE_xxx.xml` in `inbox/`.
   - Business account charge management and itemized monthly PDF/statement generator.

5. **Guarded AI Features (Module 5)**:
   - **5A: Supplier Invoice Capture**:
     - Ingests delivery invoices (PDF and JPEG scans).
     - Handles handwritten adjustments (e.g. Greenline 3 rec'd vs 4 printed).
     - Enforces **deterministic mathematical verification** (subtotal, fee distribution, line totals, margins).
     - Fuzzy item code matching against live store catalog.
     - **Evaluation Benchmark: 100.0% field-level accuracy (30/30 fields)** across all 6 sample invoices.
   - **5B: Ask Your Stores**:
     - Natural language queries translated into parameter-validated SQL.
     - Returns clear conversational answers accompanied by the exact SQL query and interactive tabular data.
   - **5C: Loss Prevention Surveillance**:
     - Rule-based pattern detection for void clusters, orphan refunds, abnormal drawer openings, and cancelled cash drops.
     - Directly links security alerts to POS transaction sequences.

6. **Decoupled POS Hub Simulator (Module 6)**:
   - Standalone Python CLI tool (`simulator/hub_simulator.py`) running independently of the web platform.
   - Automatically polls `inbox/`, validates ChangeFiles, and writes `ACK_xxx.xml` or `REJ_xxx.xml` to `outbox/`.
   - Replay engine capable of re-emitting historical batches and emitting damaged/truncated files to test platform resilience.

---

## 🏗️ Architecture

```
                                  +---------------------------------------+
                                  |      Web Browser / Operations UI      |
                                  |  (Vanilla ES6+, CSS Grid, Modern UI)  |
                                  +---------------------------------------+
                                                      │
                                                      ▼ HTTP / REST
+-------------------------------------------------------------------------------------------------------------+
|                                              FastAPI Backend                                                |
|                                                                                                             |
|  +---------------------+   +---------------------+   +---------------------+   +-------------------------+  |
|  |  Dashboard & Search |   |   Reconciliation    |   | Pricelist & Accounts|   | AI Suite (OCR / Queries)|  |
|  +---------------------+   +---------------------+   +---------------------+   +-------------------------+  |
|                                                      │                                                       |
|                                                      ▼                                                       |
|               +-------------------------------------------------------------+                               |
|               |                 SQLite WAL Relational Store                 |                               |
|               |        (17 Tables, Exact Decimal Arithmetic, WAL Mode)       |                               |
|               +-------------------------------------------------------------+                               |
+-------------------------------------------------------------------------------------------------------------+
                                                       ▲
                                                       │ Reads / Writes
+------------------------------------+                 │                 +------------------------------------+
|        Decoupled POS Hub           |                 │                 |     Safe Non-Locking Watcher       |
|      (simulator/hub_simulator.py)  |                 │                 |   (backend/connector/watcher.py)   |
|                                    |                 │                 |                                    |
|   - Replays outbox batches         |                 │                 |  - Scans outbox/ non-destructively |
|   - Polls inbox/ for ChangeFiles   | <─ (Exchange) ──┴── (Exchange) ─> |  - Deduplicates transactions       |
|   - Validates rules E301-E410      |                                   |  - Routes corrupt files to         |
|   - Emits ACK / REJ files          |                                   |    data/quarantine/                |
+------------------------------------+                                   +------------------------------------+
```

---

## 🚀 Quick Start Guide

### 1. Prerequisites
- Python 3.11 or higher
- Git

### 2. Installation
Clone the repository and install the dependencies:
```powershell
git clone <repo-url>
cd Retail_Operations_Zygeist
pip install -r requirements.txt
```

### 3. Initialize Database & Seed Master Data
Seed stores, devices, staff, departments, tax groups, items, and business accounts:
```powershell
python -m backend.db.seed
```

### 4. Run Automated Test Suite
Run the 21 comprehensive unit, integration, and benchmark tests:
```powershell
python -m pytest tests -v
```
All 21 tests pass with 100% green status, including:
- Dual-format parsers (XML v2.1 and JSON v3.0 with minor cents)
- File-level & transaction-level idempotency
- Truncated file quarantine engine
- Forensic EOD discrepancy diagnosis (math glitches, rogue departments, voided items)
- Price list rounding (`.x9`, `.99`) and atomic rename protocol
- Free Hugging Face AI integration and Text-to-SQL routing
- **Supplier Invoice Extraction Evaluation Benchmark** achieving **100.0% accuracy** (30/30 fields) across all 6 sample delivery invoices.

### 5. AI Configuration (Free Hugging Face Serverless)
The platform is pre-configured to use **Hugging Face's Free Serverless Inference API** (no OpenAI key or credit card required):
1. Copy or edit the `.env` file in the project root:
   ```ini
   HUGGINGFACE_API_KEY=hf_your_free_token_here
   HF_CHAT_MODEL=Qwen/Qwen2.5-7B-Instruct
   HF_VISION_MODEL=Qwen/Qwen2-VL-7B-Instruct
   ```
2. Get your free token at [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens) (takes 30 seconds).
3. **Offline Zero-Dependency Mode**: If left blank, the platform automatically runs in 100% offline deterministic mode with zero crashes.

### 6. Launch the Platform Server
Start the FastAPI server with live reloading:
```powershell
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```
Open your browser and navigate to:
- **Operations Dashboard**: [http://localhost:8000](http://localhost:8000)
- **Interactive API Documentation (Swagger UI)**: [http://localhost:8000/docs](http://localhost:8000/docs)
- **ReDoc Documentation**: [http://localhost:8000/redoc](http://localhost:8000/redoc)

### 7. Run the Decoupled POS Hub Simulator
In a separate terminal, run the standalone Hub Simulator:
```powershell
# Mode A: Watch inbox/ for ChangeFiles and emit ACK/REJ files
python simulator/hub_simulator.py --watch --poll-interval 2.0

# Mode B: Replay past outbox batches in real time to simulate live store cash registers
python simulator/hub_simulator.py --replay --speed 60.0
```

---

## 📊 Discrepancy Forensic Findings

During ingestion and reconciliation across all 28 store-days, the platform uncovered the following synthetic data anomalies:

| Date | Store | Reported Grand Total | Computed Grand Total | Variance | Root Cause Explanation |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **2026-10-03** | **BL02** | $3,007.10 | $3,007.10 | $0.00 Net Sales: -$25.00 | **Rogue Dept 90**: Hub assigned a $25.00 gift card load to rogue merchandise Dept 90, inflating net sales while zeroing GC liability. |
| **2026-10-04** | **BL01** | $3,109.59 | $3,099.59 | +$10.00 | **Hub Internal Math Bug**: Hub's reported net sales ($2,743.52) + tax ($156.07) + GC ($200.00) = $3,099.59, but reported total was $3,109.59. |
| **2026-10-06** | **BL01** | $3,290.99 | $3,284.50 | -$6.49 | **Voided Line in EOD**: Tx 101215 had line 1 (Honey $6.49) marked VOID. Tx excluded it, but Hub EOD counted it into Dept 21 Grocery. |
| **2026-10-07** | **BL02** | $2,780.20 | $2,425.10 | -$355.10 | **Corrupt File Quarantined**: `TLOG_BL02_000047.xml` truncated at `<taxGr`. 14 txs un-ingested; flagged as `REVIEW_REQUIRED`. |
| **2026-10-12** | **BL01** | $3,450.20 | $3,450.20 | $0.00 | **Missing Tender in JSON v3**: Tx 102515 omitted payments array in TLOG, but EOD charged BA-0003 for $48.62. |

---

## 📑 Detailed Documentation Links

- **[Demo Video Script & Walkthrough](file:///D:/Retail_Operations_Zygeist/docs/DEMO_VIDEO_SCRIPT.md)**: Minute-by-minute presentation guide and click-through script for recording the 5–10 minute demonstration.
- **[ER Diagram & Relational Data Model](file:///D:/Retail_Operations_Zygeist/docs/ER_DIAGRAM.md)**: Full Mermaid entity diagram, schema specification, and duplicate detection strategy.
- **[REST API Documentation](file:///D:/Retail_Operations_Zygeist/docs/API_DOCUMENTATION.md)**: Exhaustive endpoint documentation with request/response schemas and example JSON payloads.
- **[Technical Summary](file:///D:/Retail_Operations_Zygeist/docs/TECHNICAL_SUMMARY.md)**: In-depth report covering architecture, forensic engineering case studies, AI design philosophy, and production roadmap.

---

## 🔒 Assumptions & Known Limitations

1. **POS Hub File Permissions**: In production deployments on Unix/Linux systems, the Hub directory exchange (`outbox/` and `inbox/`) is typically mounted via SMB or NFS share. The platform assumes read-only access to `outbox/` and write access to `inbox/`.
2. **Offline Network Resilience**: If an EOD report arrives before a delayed TLOG batch has finished processing, the reconciliation engine temporarily marks the day as `REVIEW_REQUIRED` until subsequent batches arrive, at which point re-running reconciliation automatically reconciles the day to `MATCHED`.
3. **Exact Decimal Quantization**: All internal monetary values are quantized to standard two-decimal places (`Decimal("0.01")`). Quantities are recorded with up to three decimal places (`Decimal("0.001")`) to accurately support weighted produce items.
