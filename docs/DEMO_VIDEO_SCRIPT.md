# 5–10 Minute Demo Video Walkthrough Script
## Brightleaf Market — Retail Operations Platform

This script provides an exact, minute-by-minute walkthrough to record your 5–10 minute submission demo video. It includes the screen setup, voiceover talking points, and specific click paths to showcase all 6 modules.

---

### 🎬 Pre-Recording Checklist & Screen Setup

1. **Browser Tab 1**: Open `http://localhost:8000` (Platform Operations Dashboard).
2. **Browser Tab 2**: Open `http://localhost:8000/docs` (Interactive Swagger API documentation).
3. **Terminal 1**: Running the backend: `python -m uvicorn backend.main:app --port 8000`.
4. **Terminal 2**: Ready to run tests: `python -m pytest tests -v`.
5. **Resolution**: 1080p (1920x1080) with clean browser zoom (100%).

---

### ⏱️ Timeline & Step-by-Step Script

```
0:00 ─── 1:15  | Introduction & Architecture Overview
1:15 ─── 2:45  | Live Operations Dashboard & Transactions Explorer (Modules 1 & 2)
2:45 ─── 4:45  | End-of-Day Reconciliation & Forensic Discrepancies (Module 3)
4:45 ─── 6:15  | Pricelist Management & House Accounts (Module 4)
6:15 ─── 8:15  | Guarded AI Suite: Invoices, Q&A, Loss Prevention (Module 5)
8:15 ─── 9:15  | POS Hub Simulator & Automated Test Suite (Module 6)
9:15 ─── 10:00 | Engineering Guarantees & Conclusion
```

---

#### 1. Introduction & Architecture (0:00 – 1:15)
* **On Screen**: Dashboard landing page at `http://localhost:8000`.
* **What to Say**:
  > *"Hello everyone! Today I’m presenting the Brightleaf Market Retail Operations Platform, built for Store BL01 Riverside and Store BL02 Old Town.*
  > 
  > *In real-world grocery operations, in-store cash registers and POS hubs communicate via flat files dropping every couple of hours. These files are often messy, corrupted by power cuts, or use mixed formats like XML v2.1 and modern JSON v3.0.*
  > 
  > *This platform acts as an enterprise bridge: it non-destructively ingests POS drops, enforces exact banking-grade decimal arithmetic, isolates corrupted files to quarantine, automatically reconciles daily books with root-cause diagnostics, and provides guarded AI features for supplier invoices, store queries, and loss prevention."*

---

#### 2. Live Dashboard & Transactions Explorer (1:15 – 2:45)
* **On Screen**: Click through the **Dashboard** and **Transactions** tabs.
* **Actions**:
  1. Switch **Store** from `BL01 Riverside` to `BL02 Old Town` and pick Date `2026-10-05`.
  2. Point to the **KPI Cards**: Net Sales, Tax, Basket Size ($31.28), Voids, and Refunds.
  3. Scroll to the **Hourly Sales Curve** (highlighting the lunchtime and evening customer rush) and the **Department Breakdown** chart (Produce, Dairy, Grocery, Bakery).
  4. Switch to the **Transactions Tab**:
     * In the search box, filter by Register `R1` or Cashier `202`.
     * Click a transaction row to expand it—show line items, unit prices, applied tax groups (`T0`, `T1`, `T2`), and tender details.
* **What to Say**:
  > *"Here on the Operations Dashboard, we have real-time visibility across stores. Net sales strictly exclude voided lines and gift card loads, honoring retail accounting rules.*
  > 
  > *In the Transactions Explorer, managers can search any receipt by cashier, register, or time, and inspect line items, discounts, and payment tenders down to the penny."*

---

#### 3. EOD Reconciliation & Forensic Discrepancy Diagnostics (2:45 – 4:45)
* **On Screen**: Switch to the **EOD Reconciliation** tab.
* **Actions**:
  1. **Show Clean Reconciliation**: Select `BL01` on `2026-10-01` -> shows green **MATCHED** badge.
  2. **Forensic Case 1 (Rogue Dept 90)**:
     * Select **BL02** on **2026-10-03**.
     * Point out the -$25.00 variance and read the automated explanation:
       * *Hub assigned a $25 gift card load to merchandise Dept 90, inflating net sales while zeroing gift card liability.*
  3. **Forensic Case 2 (POS Upstream Math Bug)**:
     * Select **BL01** on **2026-10-04**.
     * Point out the +$10.00 discrepancy and highlight `is_internally_consistent = False`.
       * *Hub reported Net Sales ($2,743.52) + Tax ($156.07) + GC ($200.00) = $3,099.59, but printed $3,109.59.*
  4. **Forensic Case 3 (Voided Item Counted in Sales)**:
     * Select **BL01** on **2026-10-06**.
     * Highlight that receipt 101215 had a $6.49 jar of honey voided, but the register mistakenly counted it into grocery sales.
  5. **Forensic Case 4 (Corrupt Quarantined Batch)**:
     * Select **BL02** on **2026-10-07** -> flagged as **REVIEW_REQUIRED** because a truncated batch (`TLOG_BL02_000047.xml`) was isolated to quarantine.
* **What to Say**:
  > *"Reconciliation is where our platform truly shines. Rather than just reporting a mismatch, our forensic diagnostic engine re-sums raw transaction lines using exact decimals and isolates the root cause automatically—whether it's upstream register math glitches, rogue gift card departments, or voided items counted in error."*

---

#### 4. Pricelist Management & House Accounts (4:45 – 6:15)
* **On Screen**: Click **Price List & Changes**, then **Business Accounts**.
* **Actions**:
  1. Filter catalog by **Bakery**.
  2. Enter `+5%` adjustment, select **"End in 9"** rounding.
  3. Show the live **Preview Table**: old price, new price ($4.49), cost, and calculated gross profit margin.
  4. Mention the **Atomic File Exchange**: Explain that changes are written as `.PRICE_xxx.xml.tmp` and renamed atomically so registers never read a partial file.
  5. Switch to **Business Accounts**: Show local B2B accounts (e.g. Riverside Roasters), current balances against credit limits, and click **"Generate Statement"** to view an itemized monthly billing statement.
* **What to Say**:
  > *"For store pricing, managers can apply markups across departments with retail psychological rounding—ending in .99 or .x9—and immediately preview profit margins. Changes are delivered to POS hubs using an atomic temporary rename protocol.*
  > 
  > *In Business Accounts, we track local commercial accounts in real time and generate monthly itemized statements."*

---

#### 5. Guarded AI Intelligence Suite (6:15 – 8:15)
* **On Screen**: Walk through Tabs 6, 7, and 8.
* **Actions**:
  1. **AI Invoices (5A)**:
     * Show the new **Drag & Drop Upload Zone**. Select a delivery invoice or click `GreenlineSupply_GHS-30418.jpg`.
     * Watch the file thumbnail and metadata appear, then click **`Scan & Extract Invoice`**.
     * Show the results:
       * Reads handwritten driver adjustments (*"3 rec'd"* instead of 4).
       * **Deterministic math verification**: line totals, subtotal, and vendor totals checked with code. Point out the Cascade Beverage $10.00 vendor overcharge.
       * Fuzzy matches item barcodes and calculates suggested retail prices for target margins.
  2. **Ask Your Stores (5B)**:
     * Type: *"What were total sales at Riverside on October 5?"* -> Instant response with exact dollar figures and data table.
     * Type: *"How much was paid in cash vs card?"* -> Shows tender breakdown ($34.8k Card vs $15.2k Cash).
     * Show the underlying parameterized SQL query, highlighting injection safety.
  3. **Loss Prevention (5C)**:
     * Show the automated surveillance watchlist: Cashier void clusters, No-Sale drawer openings, and orphan cash refunds.
* **What to Say**:
  > *"Our AI design follows a strict 'Guarded AI' philosophy: open-source models extract visual tokens, but immutable Python code performs all arithmetic—eliminating AI hallucination risk completely.*
  > 
  > *With 'Ask Your Stores', non-technical managers can query store performance in plain English, backed by verified SQL queries and Hugging Face serverless synthesis.*
  > 
  > *Loss Prevention actively monitors cash drawers for sweethearting and cashier theft patterns."*

---

#### 6. POS Hub Simulator & Automated Tests (8:15 – 9:15)
* **On Screen**: Switch to your terminal.
* **Actions**:
  1. Run the test suite:
     ```powershell
     python -m pytest tests -v
     ```
  2. Point out that all **21 tests pass with 100% green status** (parsers, idempotency, quarantine, reconciliation discrepancies, pricing rules, and the 100% invoice evaluation benchmark).
  3. Show the Hub Simulator running in a split terminal:
     ```powershell
     python simulator/hub_simulator.py --watch
     ```
* **What to Say**:
  > *"The platform includes a decoupled POS Hub Simulator that mimics physical registers, validates change file rules E301-E410, and emits ACK/REJ files. Our comprehensive test suite runs 21 unit and integration tests with 100% passing results."*

---

#### 7. Architecture Summary & Wrap-up (9:15 – 10:00)
* **On Screen**: Switch to `http://localhost:8000/docs` (Swagger UI) or show the Technical Summary.
* **What to Say**:
  > *"To summarize: Brightleaf Market Retail Operations provides banking-grade accuracy, non-destructive legacy POS integration, forensic accounting diagnostics, and guarded AI.*
  > 
  > *Our production roadmap includes transitioning SQLite WAL to distributed TimescaleDB/PostgreSQL and moving the directory watcher to Kafka/SQS event streams for multi-region scale.*
  > 
  > *Thank you for your time!"*

---

### 💡 Video Recording Tips
* **Tool to use**: OBS Studio, Loom, or Windows Game Bar (`Win + G`).
* **Audio**: Speak clearly at a moderate pace; no background music needed.
* **Pacing**: If you finish early (e.g. at 6–7 minutes), that is well within the 5–10 minute requirement! Quality and clarity are more important than padding time.
