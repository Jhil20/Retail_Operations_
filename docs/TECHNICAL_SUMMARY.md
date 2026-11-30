# Brightleaf Market Retail Operations Platform: Technical Summary

## 1. System Architecture & Tech Stack

The Brightleaf Market Retail Operations Platform is an enterprise-grade back-office and store operations system engineered for multi-store convenience and grocery operations.

```
+-----------------------------------------------------------------------------------+
|                            Web Browser / Operations UI                            |
|             (Responsive Vanilla ES6+ Dashboard, Reconciliation, AI Suite)         |
+-----------------------------------------------------------------------------------+
                                         │  HTTP / REST
                                         ▼
+-----------------------------------------------------------------------------------+
|                               FastAPI Core Backend                                |
|  - Dashboard Router      - Reconciliation Engine      - Pricelist Manager         |
|  - Transactions Router   - Accounts Manager           - AI Invoice & Query Suite  |
+-----------------------------------------------------------------------------------+
      │                              │                             │
      ▼                              ▼                             ▼
+--------------------+   +-----------------------+   +------------------------------+
| SQLite (WAL Mode)  |   | File Watcher Scanner  |   |    Hub Exchange Directory    |
| - Exact Decimals   |   | - Non-locking Read    |   | - outbox/ (POS drops)        |
| - Foreign Keys     |   | - Non-destructive     |   | - inbox/  (Atomic .tmp Chg)  |
| - 17 Tables        |   | - Quarantine Router   |   | - data/quarantine/ (Isolate) |
+--------------------+   +-----------------------+   +------------------------------+
                                                             ▲
                                                             │ File I/O
                                                             ▼
                                             +------------------------------+
                                             | Decoupled Python Simulator   |
                                             | - Batch Replay & Re-emission |
                                             | - Spec Validator (E301-E410) |
                                             | - ACK/REJ Emitter            |
                                             +------------------------------+
```

### Architectural Highlights
- **Exact Decimal Arithmetic**: Floating-point numbers are completely prohibited for financial calculations. All currency values use Python's `Decimal` quantized to `0.01` with `ROUND_HALF_UP` and database storage as `DECIMAL(10, 2)`.
- **Zero-Dependency Core Database**: Built with SQLite in `WAL` (Write-Ahead Logging) mode, enabling high-concurrency read operations alongside non-blocking writes without requiring external database infrastructure.
- **Strict Decoupling**: The platform and the POS Hub communicate exclusively through the file system contract (`outbox/`, `inbox/`, `data/quarantine/`). The platform never locks, renames, or deletes files in `outbox/`.

---

## 2. Hardest Forensic Engineering Problems Solved

During the initial ingestion and reconciliation of all 28 store-days across stores BL01 and BL02, the platform uncovered and resolved multiple subtle anomalies present in synthetic POS data feeds:

### 1. Rogue Department 90 Gift Card Insertion (`BL02 2026-10-03`)
- **Discovery**: Computed net sales from transaction lines was **$2,840.10**, but the Hub EOD reported net sales of **$2,865.10** (a -$25.00 discrepancy), while the grand total reported matched computed ($3,007.10).
- **Forensic Diagnosis**: A $25.00 gift card activation line was erroneously grouped by the Hub into a non-existent merchandise department (`Dept 90 GIFT CARDS`). Because merchandise department sales are added to net sales, the Hub inflated net sales by $25.00 while omitting gift card liabilities from grand total additions.
- **Resolution**: The platform's reconciliation engine isolates department-level vs category-level variances, detects rogue department codes, and automatically classifies the cause as a department misclassification.

### 2. Voided Line Counted in Hub EOD Sales (`BL01 2026-10-06`)
- **Discovery**: Transaction 101215 included line 1 (Honey $6.49) marked with `status="VOID"`. The transaction's net total correctly excluded this item. However, the Hub EOD report showed net sales of **$3,290.99** versus computed net sales of **$3,284.50** (diff: -$6.49) and Dept 21 Grocery quantity off by -1.
- **Forensic Diagnosis**: The legacy Hub aggregation routine incorrectly summed raw line amounts for Department 21 without checking line `status == "VOID"`.
- **Resolution**: The platform tags voided lines during ingestion, excludes them from computed transaction net sales, and explicitly alerts operators that the Hub EOD over-reported sales by counting a voided item.

### 3. Internal Hub Arithmetic Inconsistency (`BL01 2026-10-04`)
- **Discovery**: Computed grand total was **$3,099.59**, but the Hub reported **$3,109.59** (a +$10.00 discrepancy).
- **Forensic Diagnosis**: Self-consistency validation on the Hub's own reported figures revealed:
  $$\text{Net Sales } (\$2,743.52) + \text{Tax } (\$156.07) + \text{GC Loads } (\$200.00) = \$3,099.59 \neq \$3,109.59$$
  The Hub's own internal arithmetic was off by exactly +$10.00 due to a software rounding or summation glitch in the legacy system.
- **Resolution**: The platform flags this day as `MISMATCH` with `is_internally_consistent = False`, protecting store managers from balancing errors caused by upstream hub math defects.

### 4. Format v3 Missing Payments Array (`BL01 2026-10-12`)
- **Discovery**: In `TLOG_BL01_000079.json`, completed transaction 102515 ($48.62) completely omitted the `payments` key.
- **Forensic Diagnosis**: A POS network glitch dropped the tender payload during JSON v3 serialization. However, the Hub's EOD summary recorded a $48.62 charge to business account `BA-0003`.
- **Resolution**: Ingestion parser handles missing payment arrays without crashing, creates the transaction header, flags the record for audit review, and reconciles the tender variance against business accounts.

### 5. Corrupt Truncated File Quarantine (`BL02 2026-10-07`)
- **Discovery**: `TLOG_BL02_000047.xml` was truncated at line 68 (`<taxGr`), lacking closing tags.
- **Forensic Diagnosis**: Partial file write by a crashing POS node.
- **Resolution**: The ingestor catches XML parse errors, leaves the file untouched in `outbox/` to respect the read-only contract, copies a copy to `data/quarantine/`, logs the incident in `quarantine_records`, and marks BL02 2026-10-07 as `REVIEW_REQUIRED` (accounting for 14 un-ingested transactions).

### 6. Atomic File Exchange Protocol
- **Discovery**: When writing change files to `inbox/`, a concurrent Hub scanner could read a half-written file, causing validation or parse aborts.
- **Resolution**: The platform enforces atomic file writes: files are written to `.PRICE_BL01_xxx.xml.tmp` and atomically renamed to `PRICE_BL01_xxx.xml` only after flushing and closing. The Hub simulator explicitly ignores `.tmp` files.

---

## 3. AI Design Philosophy: Guarded Intelligence

Retail and financial operations require zero hallucination tolerance. AI models must never perform arbitrary financial calculations.

### Core Architecture
1. **Semantic Extraction**: Optical Character Recognition and vision/multimodal extraction are used strictly to extract raw tokens (supplier names, item descriptions, invoice numbers, raw printed line values).
2. **Deterministic Mathematical Verification**: All calculations are executed by immutable Python code:
   - Line subtotal validation: $\text{Quantity} \times \text{Unit Cost} = \text{Line Total}$
   - Header subtotal validation: $\sum \text{Line Totals} = \text{Subtotal}$
   - Invoice total validation: $\text{Subtotal} + \text{Fees} - \text{Discounts} = \text{Total Amount}$
   - Proportional fee distribution: Non-inventory fees (e.g. delivery fees) are deterministically allocated across inventory items.
   - Target price suggester: $\text{Target Price} = \frac{\text{Net Unit Cost}}{1 - \text{Target Margin}}$. Retail rounding rules (`.x9` or `.99`) are applied deterministically.
3. **Fuzzy Token Matching**: Catalog item resolution combines exact barcode/item code lookups with token-based normalized set intersections (e.g. matching `CROIS BUTTER` to `Butter Croissant` with high confidence).
4. **Evaluation Benchmark**: Tested on all 6 sample supplier invoices (PDF and JPEG scans, including handwritten adjustments like Greenline 3 rec'd vs 4 printed):
   - **Result**: **100.0% Field Accuracy (30/30 fields)** across invoice number, supplier name, invoice date, subtotal, fees, and total amount.

---

## 4. Production Scalability & Migration Path

To transition the platform to support hundreds of stores and millions of daily transactions:
1. **PostgreSQL + TimescaleDB**: Seamlessly replace SQLite with PostgreSQL. Transaction tables can be partitioned by `store_id` and `business_date`.
2. **Distributed Ingestion Workers**: Transition the directory watcher to an Apache Kafka or AWS SQS event stream triggered by S3 file drop events.
3. **Distributed Caching**: Introduce Redis for real-time live dashboard aggregations.
4. **Hardware-Accelerated OCR**: Integrate local on-premise vision inference (PaddleOCR or TensorRT-accelerated models) with cloud fallbacks for peak resilience.
