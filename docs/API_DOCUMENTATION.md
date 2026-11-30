# REST API Documentation

The Brightleaf Market Retail Operations Platform provides a comprehensive RESTful API built on **FastAPI**.
Interactive OpenAPI (Swagger) documentation and request testing is available at:
- **Interactive Swagger UI**: `http://localhost:8000/docs`
- **ReDoc Documentation**: `http://localhost:8000/redoc`
- **OpenAPI Schema (JSON)**: `http://localhost:8000/openapi.json`

All monetary amounts in request and response payloads are represented as exact numeric strings or numbers to two decimal places (e.g. `"14.99"`).

---

## 1. System & Health Endpoints

### `GET /api/health`
Checks backend service availability and database connectivity.
- **Response `200 OK`**:
```json
{
  "status": "healthy",
  "database": "connected",
  "stores": 2,
  "timestamp": "2026-11-26T16:20:00.000000"
}
```

### `GET /api/system/stats`
Returns system ingestion counts, total transactions recorded, reconciled days, and quarantine counts.
- **Response `200 OK`**:
```json
{
  "total_transactions": 2842,
  "files_imported": 284,
  "quarantined_files": 1,
  "reconciled_days": 28,
  "active_stores": ["BL01", "BL02"]
}
```

---

## 2. Operations Dashboard & Transactions Explorer

### `GET /api/dashboard/summary`
Retrieves daily KPI aggregates, department sales breakdown, and tender distribution for a given store and business date.
- **Query Parameters**:
  - `store_id` (optional, string): e.g. `"BL01"` or `"BL02"`. Omit to view combined all-store metrics.
  - `business_date` (optional, string `YYYY-MM-DD`): e.g. `"2026-10-05"`. Defaults to most recent available date.
- **Response `200 OK`**:
```json
{
  "store_id": "BL01",
  "business_date": "2026-10-05",
  "kpis": {
    "total_sales": 3284.50,
    "net_sales": 3088.15,
    "tax_amount": 196.35,
    "transactions_count": 105,
    "average_basket": 31.28,
    "void_count": 2,
    "refund_count": 1,
    "flagged_transactions": 0
  },
  "department_breakdown": [
    {"code": "21", "name": "Grocery", "sales": 1420.30, "percentage": 46.0},
    {"code": "22", "name": "Produce", "sales": 840.10, "percentage": 27.2},
    {"code": "23", "name": "Dairy", "sales": 512.75, "percentage": 16.6},
    {"code": "25", "name": "Bakery", "sales": 315.00, "percentage": 10.2}
  ],
  "tender_breakdown": [
    {"type": "CASH", "total": 850.50, "percentage": 25.9},
    {"type": "CARD", "total": 2134.00, "percentage": 65.0},
    {"type": "ACCOUNT", "total": 300.00, "percentage": 9.1}
  ]
}
```

### `GET /api/dashboard/hourly-sales`
Returns sales and customer transaction volume bucketed by hour of day (0-23).
- **Query Parameters**:
  - `store_id` (optional, string)
  - `business_date` (optional, string `YYYY-MM-DD`)
- **Response `200 OK`**:
```json
[
  {"hour": 8, "label": "08:00", "sales": 120.45, "tx_count": 5},
  {"hour": 9, "label": "09:00", "sales": 345.10, "tx_count": 12},
  {"hour": 12, "label": "12:00", "sales": 680.90, "tx_count": 24}
]
```

### `GET /api/dashboard/security-watchlist`
Returns transactions flagged for security review (e.g. line voids, high refunds, cancelled cash drops).
- **Query Parameters**:
  - `store_id` (optional, string)
  - `business_date` (optional, string)
- **Response `200 OK`**:
```json
[
  {
    "id": 1420,
    "store_id": "BL01",
    "seq": 101215,
    "type": "SALE",
    "business_date": "2026-10-06",
    "staff_id": "S102",
    "flag_reasons": "Line item Honey ($6.49) VOIDED",
    "total_amount": 24.50
  }
]
```

### `GET /api/transactions/search`
Paginated search and filtering across POS transactions.
- **Query Parameters**:
  - `store_id` (optional, string)
  - `date_from` (optional, string `YYYY-MM-DD`)
  - `date_to` (optional, string `YYYY-MM-DD`)
  - `type` (optional, string: `SALE`, `REFUND`, `NO_SALE`, `CASH_DROP`)
  - `status` (optional, string: `COMPLETED`, `CANCELLED`)
  - `min_amount` (optional, float)
  - `max_amount` (optional, float)
  - `limit` (default: 50, max: 200)
  - `offset` (default: 0)
- **Response `200 OK`**:
```json
{
  "total": 120,
  "limit": 50,
  "offset": 0,
  "transactions": [
    {
      "id": 101,
      "store_id": "BL01",
      "seq": 100001,
      "type": "SALE",
      "status": "COMPLETED",
      "device_id": "REG-01",
      "staff_id": "S101",
      "shift_no": 1,
      "business_date": "2026-10-01",
      "total_amount": 18.75,
      "is_flagged": false
    }
  ]
}
```

### `GET /api/transactions/{id}`
Returns complete transaction header, all line items (items, tax, tender), and associated security event audit trail.
- **Response `200 OK`**:
```json
{
  "transaction": {
    "id": 101,
    "store_id": "BL01",
    "seq": 100001,
    "type": "SALE",
    "status": "COMPLETED",
    "net_amount": 17.50,
    "tax_amount": 1.25,
    "total_amount": 18.75,
    "started_at": "2026-10-01T08:14:02",
    "ended_at": "2026-10-01T08:14:45",
    "file_source": "TLOG_BL01_000001.xml"
  },
  "lines": [
    {
      "line_no": 1,
      "line_type": "ITEM",
      "item_code": "100234",
      "description": "Organic Whole Milk 1 Gallon",
      "dept_code": "23",
      "qty": 1.0,
      "unit_price": 4.99,
      "amount": 4.99,
      "status": "OK"
    },
    {
      "line_no": 2,
      "line_type": "TENDER",
      "amount": 18.75,
      "extra_data": {"type": "CARD", "cardType": "VISA", "authCode": "981244"}
    }
  ],
  "events": []
}
```

---

## 3. End-of-Day Reconciliation & Audit

### `GET /api/reconciliation/days`
Lists reconciliation status for all store-days.
- **Query Parameters**:
  - `store_id` (optional, string)
- **Response `200 OK`**:
```json
[
  {
    "store_id": "BL01",
    "business_date": "2026-10-04",
    "status": "MISMATCH",
    "computed_grand_total": 3099.59,
    "reported_grand_total": 3109.59,
    "is_internally_consistent": false,
    "explanation": "Hub Internal Arithmetic Mismatch: Reported Grand Total is $3109.59, but Net Sales ($2743.52) + Tax ($156.07) + Gift Cards ($200.00) = $3099.59 (Difference of +$10.00)."
  },
  {
    "store_id": "BL01",
    "business_date": "2026-10-05",
    "status": "MATCHED",
    "computed_grand_total": 3284.50,
    "reported_grand_total": 3284.50,
    "is_internally_consistent": true,
    "explanation": "Reconciliation matched successfully."
  }
]
```

### `GET /api/reconciliation/{store_id}/{business_date}`
Fetches the granular reconciliation drilldown, comparing computed POS transaction lines against reported EOD summaries by department, tender type, tax group, and shift cash.
- **Response `200 OK`**:
```json
{
  "store_id": "BL02",
  "business_date": "2026-10-03",
  "status": "MISMATCH",
  "computed": {
    "net_sales": 2840.10,
    "tax": 142.00,
    "gift_card_loads": 25.00,
    "grand_total": 3007.10
  },
  "reported": {
    "net_sales": 2865.10,
    "tax": 142.00,
    "gift_card_loads": 0.00,
    "grand_total": 3007.10
  },
  "discrepancies": [
    {
      "category": "Department 90 Rogue Entry",
      "computed": 0.00,
      "reported": 25.00,
      "difference": -25.00,
      "cause": "Hub erroneously classified $25.00 gift card load into merchandise department 90."
    }
  ],
  "shifts": [
    {
      "shift_no": 1,
      "opening_float": 150.00,
      "counted_cash": 420.50,
      "expected_cash": 420.50,
      "cash_variance": 0.00
    }
  ]
}
```

### `POST /api/reconciliation/run`
Triggers an on-demand reconciliation re-computation for all or specific store-days.
- **Request Body**:
```json
{
  "store_id": "BL01",
  "business_date": "2026-10-06"
}
```
- **Response `200 OK`**:
```json
{
  "status": "completed",
  "reconciled_days": 1
}
```

---

## 4. Pricelist Management & Business Accounts

### `GET /api/pricelist/catalog`
Fetches items from the active store catalog.
- **Query Parameters**:
  - `store_id` (required, e.g. `"BL01"`)
  - `dept_code` (optional)
  - `search` (optional)
- **Response `200 OK`**:
```json
[
  {
    "store_id": "BL01",
    "item_code": "100234",
    "variant": "000",
    "description": "Organic Whole Milk 1 Gallon",
    "dept_code": "23",
    "price": 4.99,
    "tax_group": "TX_GROC",
    "active": "Y"
  }
]
```

### `POST /api/pricelist/preview-bulk`
Previews new prices with retail rounding rules applied before submitting changes.
- **Request Body**:
```json
{
  "store_id": "BL01",
  "percent_change": 5.0,
  "fixed_change": null,
  "rounding_mode": "end_in_9",
  "dept_code": "21"
}
```
- **Response `200 OK`**:
```json
{
  "items_affected": 42,
  "preview": [
    {
      "item_code": "100101",
      "description": "Fair Trade Coffee Beans 12oz",
      "old_price": 12.50,
      "raw_calculated_price": 13.125,
      "new_price": 13.19,
      "difference": 0.69
    }
  ]
}
```

### `POST /api/pricelist/submit-change`
Validates against Hub rules (E301-E410) and writes an atomic ChangeFile (`.tmp` -> `.xml`) into Hub `inbox/`.
- **Request Body**:
```json
{
  "store_id": "BL01",
  "items": [
    {
      "action": "UPDATE",
      "item_code": "100101",
      "variant": "000",
      "price": 13.19
    }
  ]
}
```
- **Response `200 OK`**:
```json
{
  "change_id": "CHG-BL01-20261126-162000",
  "file_name": "PRICE_BL01_20261126162000.xml",
  "status": "PENDING",
  "items_count": 1,
  "message": "ChangeFile created and atomically moved to inbox."
}
```

### `GET /api/pricelist/changes`
Lists change files submitted to the Hub and their current status (`PENDING`, `APPLIED`, `PARTIAL`, `REJECTED`).
- **Query Parameters**:
  - `store_id` (optional)
- **Response `200 OK`**:
```json
[
  {
    "change_id": "CHG-BL01-20261126-162000",
    "store_id": "BL01",
    "file_name": "PRICE_BL01_20261126162000.xml",
    "created_at": "2026-11-26T16:20:00",
    "status": "APPLIED",
    "items_count": 1
  }
]
```

### `GET /api/accounts/list`
Lists business charge accounts, credit limits, terms, and current unpaid balances.
- **Query Parameters**:
  - `store_id` (optional)
- **Response `200 OK`**:
```json
[
  {
    "account_id": "BA-0001",
    "business_name": "Riverside Community Center",
    "home_store": "BL01",
    "credit_limit": 5000.00,
    "current_balance": 842.10,
    "available_credit": 4157.90,
    "terms": "NET30",
    "status": "ACTIVE"
  }
]
```

### `GET /api/accounts/{account_id}/statement`
Generates an itemized monthly statement showing starting balance, date-ordered transaction purchases, payments, and ending balance.
- **Query Parameters**:
  - `year` (integer, e.g. `2026`)
  - `month` (integer, e.g. `10`)
- **Response `200 OK`**:
```json
{
  "account_id": "BA-0001",
  "business_name": "Riverside Community Center",
  "period": "2026-10",
  "starting_balance": 0.00,
  "total_charges": 842.10,
  "total_payments": 0.00,
  "ending_balance": 842.10,
  "transactions": [
    {
      "date": "2026-10-02 14:15",
      "seq": 100142,
      "description": "POS Charge - Receipt #100142",
      "amount": 125.40
    }
  ]
}
```

---

## 5. AI Features

### `POST /api/invoices/extract`
Processes a supplier delivery invoice (PDF or JPG image). Parses header fields, deterministically checks line arithmetic, matches items to catalog, calculates current margin, and suggests target price.
- **Request**: Multipart Form Data (`file`: uploaded document).
- **Response `200 OK`**:
```json
{
  "invoice_number": "CBC-55190",
  "supplier_name": "Cascade Beverage Company",
  "invoice_date": "2026-10-02",
  "subtotal": 314.50,
  "fees": 15.00,
  "discounts": 0.00,
  "total_amount": 329.50,
  "math_verified": true,
  "lines": [
    {
      "line_no": 1,
      "supplier_item_code": "SP-7712",
      "description": "Sparkling Mineral Water 12pk",
      "quantity": 10,
      "unit_cost": 14.50,
      "line_total": 145.00,
      "matched_item_code": "100412",
      "matched_description": "Sparkling Water 12-Pack",
      "match_confidence": 0.95,
      "current_retail_price": 18.99,
      "current_margin_percent": 23.64,
      "target_price_30_margin": 20.71,
      "suggested_price": 20.79
    }
  ]
}
```

### `POST /api/ai/ask`
Answers operational and sales questions in natural language by dynamically generating safe, parameter-validated SQL, executing it, and returning the structured data table alongside the generated query.
- **Request Body**:
```json
{
  "question": "Which staff member performed the most voids at BL01?",
  "store_id": "BL01"
}
```
- **Response `200 OK`**:
```json
{
  "answer": "Staff S102 recorded the highest number of voids (4 void lines totaling $24.75).",
  "sql": "SELECT staff_id, COUNT(*) AS void_count, SUM(amount) AS total_void_amount FROM events WHERE store_id = 'BL01' AND event_type = 'VOID_LINE' GROUP BY staff_id ORDER BY void_count DESC LIMIT 1;",
  "columns": ["staff_id", "void_count", "total_void_amount"],
  "rows": [
    ["S102", 4, 24.75]
  ]
}
```

### `GET /api/ai/loss-prevention-summary`
Executes heuristic surveillance rules on event logs to identify void clusters, orphan refunds, abnormal drawer openings, and cash drop cancellations with direct links to offending transaction IDs.
- **Query Parameters**:
  - `store_id` (optional)
  - `business_date` (optional)
- **Response `200 OK`**:
```json
{
  "risk_level": "MEDIUM",
  "summary": "1 void cluster and 1 orphan refund detected.",
  "anomalies": [
    {
      "type": "VOID_CLUSTER",
      "severity": "MEDIUM",
      "staff_id": "S102",
      "description": "3 void operations performed within 8 minutes.",
      "transaction_ids": [1420, 1422, 1425]
    }
  ]
}
```

---

## 6. Hub Simulator Control

### `GET /api/simulator/status`
Returns status of the decoupled Hub Simulator, directory paths, and pending file queues.

### `POST /api/simulator/poll`
Commands the Hub simulator to scan `inbox/`, process ChangeFiles, validate spec rules E301-E410, and emit ACK/REJ files to `outbox/`.

### `POST /api/simulator/re-emit`
Commands the simulator to re-emit an existing transaction log to test platform idempotency.
- **Request Body**:
```json
{
  "source_file": "TLOG_BL01_000001.xml"
}
```

### `POST /api/simulator/emit-damaged`
Generates a corrupt or truncated XML file in `outbox/` to test quarantine isolation.
- **Request Body**:
```json
{
  "target_filename": "TLOG_BL01_DAMAGED_TEST.xml"
}
```
