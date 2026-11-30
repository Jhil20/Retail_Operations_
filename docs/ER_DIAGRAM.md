# Entity Relationship Diagram & Relational Data Model

The Brightleaf Market Retail Operations Platform uses a relational SQLite database (configured in WAL mode with enforced foreign keys) designed for multi-store POS operations, auditability, and exact decimal arithmetic.

---

## 1. Relational ER Diagram

```mermaid
erDiagram
    stores ||--o{ devices : "operates"
    stores ||--o{ staff : "employs"
    stores ||--o{ departments : "defines"
    stores ||--o{ tax_groups : "configures"
    stores ||--o{ items : "catalogs"
    stores ||--o{ business_accounts : "services"
    stores ||--o{ transactions : "records"
    stores ||--o{ events : "audits"
    stores ||--o{ shift_summaries : "closes"
    stores ||--o{ eod_summaries : "reports"
    stores ||--o{ eod_reconciliations : "reconciles"
    stores ||--o{ price_changes : "transmits"

    transactions ||--|{ transaction_lines : "contains"
    transactions ||--o{ events : "originates"

    stores {
        string store_id PK
        string store_name
        string address
        string city
        string state
        string timezone
    }

    devices {
        string store_id PK, FK
        string device_id PK
        string device_type
        string display_name
    }

    staff {
        string store_id PK, FK
        string staff_id PK
        string name
        string role
    }

    departments {
        string store_id PK, FK
        string code PK
        string name
        string default_tax_group
        integer min_age
    }

    tax_groups {
        string store_id PK, FK
        string code PK
        decimal rate_percent
        string description
    }

    items {
        string store_id PK, FK
        string item_code PK
        string variant PK
        string description
        string dept_code
        decimal price
        string tax_group
        integer min_age
        string unit
        integer containers
        string active
    }

    business_accounts {
        string account_id PK
        string business_name
        string home_store FK
        decimal credit_limit
        string terms
        string status
    }

    transactions {
        integer id PK
        string store_id FK
        integer seq
        string type
        string status
        string device_id
        string staff_id
        integer shift_no
        string started_at
        string ended_at
        string business_date
        integer batch_seq
        string format_version
        string file_source
        integer original_seq
        decimal net_amount
        decimal tax_amount
        decimal gift_card_loads
        decimal total_amount
        boolean is_flagged
        string flag_reasons
    }

    transaction_lines {
        integer id PK
        integer transaction_id FK
        integer line_no
        string line_type
        string item_code
        string variant
        string description
        string dept_code
        decimal qty
        decimal unit_price
        decimal amount
        string tax_group
        decimal taxable_amount
        string status
        string extra_data
        boolean is_flagged
        string flag_reason
    }

    events {
        integer id PK
        string store_id FK
        string business_date
        integer transaction_id FK
        integer seq
        string event_type
        string device_id
        string staff_id
        string timestamp
        decimal amount
        string details
    }

    shift_summaries {
        integer id PK
        string store_id FK
        string business_date
        integer shift_no
        string closed_at
        decimal opening_float
        decimal counted_cash
        decimal expected_cash
        decimal cash_variance
        string file_source
        string raw_data
    }

    eod_summaries {
        integer id PK
        string store_id FK
        string business_date
        string closed_at
        integer transactions_count
        decimal net_sales
        decimal tax
        decimal gift_card_loads
        decimal grand_total
        string file_source
        string raw_data
    }

    eod_reconciliations {
        integer id PK
        string store_id FK
        string business_date
        string reconciled_at
        string status
        integer computed_transactions
        integer reported_transactions
        decimal computed_net_sales
        decimal reported_net_sales
        decimal computed_tax
        decimal reported_tax
        decimal computed_gift_card_loads
        decimal reported_gift_card_loads
        decimal computed_grand_total
        decimal reported_grand_total
        boolean is_internally_consistent
        string discrepancies
        string explanation
    }

    import_audit_logs {
        integer id PK
        string file_name UK
        string file_path
        string file_format
        string file_type
        string store_id
        string business_date
        string imported_at
        string status
        integer records_accepted
        integer duplicates_skipped
        integer rows_flagged
        string error_message
    }

    quarantine_records {
        integer id PK
        string file_name UK
        string file_path
        string quarantined_at
        string reason
        string raw_content_preview
        boolean resolved
        string resolution_notes
    }

    price_changes {
        string change_id PK
        string store_id FK
        string created_at
        string sent_at
        string status
        string file_name
        string error_code
        string message
        integer items_count
        string items_data
    }

    purchases {
        integer id PK
        string invoice_number
        string supplier_name
        string invoice_date
        decimal subtotal
        decimal fees
        decimal discounts
        decimal total_amount
        string status
        string file_name
        string raw_extraction
        string lines
        string created_at
    }
```

---

## 2. Duplicate Detection & Ingestion Strategy

In retail store operations, POS terminals generate transaction sequences that may be re-transmitted during network failover, offline buffering, or batch replay. Furthermore, hub file drops can re-emit identical files (e.g. `TLOG_BL02_000052-1.xml`) or overlapping transaction batches (e.g. `TLOG_BL01_000032.xml` and `TLOG_BL01_000033.xml`).

Our duplicate detection and ingestion strategy functions at three distinct layers:

### Layer 1: File-Level Audit & Checkpoint Deduplication
- Every processed file is recorded in `import_audit_logs` with a unique constraint on `file_name`.
- Before parsing a file, the ingestor checks if `file_name` has already been recorded with status `ACCEPTED`.
- If an exact re-emission file arrives (e.g., `TLOG_BL02_000052-1.xml`), the ingestor identifies that its batch sequence and contents have already been imported, marking the file as `DUPLICATE_SKIPPED` in `import_audit_logs` without altering existing database state.

### Layer 2: Sequence-Level Atomic Deduplication
- POS transaction integrity is governed by the compound unique constraint `UNIQUE(store_id, seq)` on the `transactions` table.
- When an overlapping batch arrives (e.g. Batch 33 repeating sequences `101023`–`101026` from Batch 32):
  1. The ingestor checks for the existence of `(store_id, seq)` prior to inserting each transaction.
  2. Already-imported sequences are skipped, incrementing `duplicates_skipped`.
  3. Truly new transactions (e.g. `101027`+) are cleanly inserted, incrementing `records_accepted`.
  4. The audit log classifies the file as `PARTIALLY_ACCEPTED`, detailing exactly how many transactions were new and how many were skipped duplicates.

### Layer 3: Safe Non-Destructive Outbox Surveillance
- The background directory watcher (`backend/connector/watcher.py`) treats the Hub `outbox/` directory as read-only.
- It **never** moves, renames, locks, or deletes files in `outbox/`.
- File state is tracked entirely in `import_audit_logs`.
- If a corrupt, truncated, or unparseable file is detected (such as `TLOG_BL02_000047.xml` truncated at `<taxGr`), the watcher leaves the original file untouched in `outbox/`, copies a forensic snapshot to `data/quarantine/`, logs an entry in `quarantine_records`, and records `status="QUARANTINED"` in `import_audit_logs`.
