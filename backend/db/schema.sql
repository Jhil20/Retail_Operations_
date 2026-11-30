-- Brightleaf Market Retail Operations Platform Schema
-- Exact decimal representation: Money stored as DECIMAL(10, 2), quantities as DECIMAL(10, 3)
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS stores (
    store_id TEXT PRIMARY KEY,
    store_name TEXT NOT NULL,
    address TEXT,
    city TEXT,
    state TEXT,
    timezone TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS devices (
    store_id TEXT NOT NULL REFERENCES stores(store_id),
    device_id TEXT NOT NULL,
    device_type TEXT NOT NULL, -- 'COUNTER' or 'SELF_CHECKOUT'
    display_name TEXT,
    PRIMARY KEY (store_id, device_id)
);

CREATE TABLE IF NOT EXISTS staff (
    store_id TEXT NOT NULL REFERENCES stores(store_id),
    staff_id TEXT NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL,
    PRIMARY KEY (store_id, staff_id)
);

CREATE TABLE IF NOT EXISTS departments (
    store_id TEXT NOT NULL REFERENCES stores(store_id),
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    default_tax_group TEXT,
    min_age INTEGER DEFAULT 0,
    PRIMARY KEY (store_id, code)
);

CREATE TABLE IF NOT EXISTS tax_groups (
    store_id TEXT NOT NULL REFERENCES stores(store_id),
    code TEXT NOT NULL,
    rate_percent DECIMAL(5, 2) NOT NULL,
    description TEXT,
    PRIMARY KEY (store_id, code)
);

CREATE TABLE IF NOT EXISTS items (
    store_id TEXT NOT NULL REFERENCES stores(store_id),
    item_code TEXT NOT NULL,
    variant TEXT NOT NULL DEFAULT '000',
    description TEXT NOT NULL,
    dept_code TEXT,
    price DECIMAL(10, 2) NOT NULL,
    tax_group TEXT,
    min_age INTEGER DEFAULT 0,
    unit TEXT DEFAULT 'EA',
    containers INTEGER DEFAULT 0,
    active TEXT DEFAULT 'Y',
    PRIMARY KEY (store_id, item_code, variant)
);

CREATE TABLE IF NOT EXISTS business_accounts (
    account_id TEXT PRIMARY KEY,
    business_name TEXT NOT NULL,
    home_store TEXT NOT NULL REFERENCES stores(store_id),
    credit_limit DECIMAL(10, 2) NOT NULL,
    terms TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ACTIVE'
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    store_id TEXT NOT NULL REFERENCES stores(store_id),
    seq INTEGER NOT NULL,
    type TEXT NOT NULL, -- 'SALE', 'REFUND', 'NO_SALE', 'CASH_DROP'
    status TEXT NOT NULL, -- 'COMPLETED', 'CANCELLED'
    device_id TEXT NOT NULL,
    staff_id TEXT NOT NULL,
    shift_no INTEGER NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    business_date TEXT NOT NULL,
    batch_seq INTEGER NOT NULL,
    format_version TEXT NOT NULL,
    file_source TEXT NOT NULL,
    original_seq INTEGER,
    net_amount DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    tax_amount DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    gift_card_loads DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    total_amount DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    is_flagged BOOLEAN DEFAULT 0,
    flag_reasons TEXT,
    UNIQUE (store_id, seq)
);

CREATE TABLE IF NOT EXISTS transaction_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    line_no INTEGER NOT NULL,
    line_type TEXT NOT NULL, -- 'ITEM', 'GIFT_CARD', 'TAX', 'TENDER', 'CASH_DROP'
    item_code TEXT,
    variant TEXT,
    description TEXT,
    dept_code TEXT,
    qty DECIMAL(10, 3) DEFAULT 0,
    unit_price DECIMAL(10, 2) DEFAULT 0.00,
    amount DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    tax_group TEXT,
    taxable_amount DECIMAL(10, 2),
    status TEXT DEFAULT 'OK', -- 'OK', 'VOID'
    extra_data TEXT, -- JSON attributes
    is_flagged BOOLEAN DEFAULT 0,
    flag_reason TEXT
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    store_id TEXT NOT NULL REFERENCES stores(store_id),
    business_date TEXT NOT NULL,
    transaction_id INTEGER REFERENCES transactions(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    event_type TEXT NOT NULL, -- 'VOID_LINE', 'CANCELLED_TRANSACTION', 'REFUND', 'NO_SALE', 'CASH_DROP'
    device_id TEXT NOT NULL,
    staff_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    amount DECIMAL(10, 2) DEFAULT 0.00,
    details TEXT
);

CREATE TABLE IF NOT EXISTS shift_summaries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    store_id TEXT NOT NULL REFERENCES stores(store_id),
    business_date TEXT NOT NULL,
    shift_no INTEGER NOT NULL,
    closed_at TEXT NOT NULL,
    opening_float DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    counted_cash DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    expected_cash DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    cash_variance DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    file_source TEXT NOT NULL,
    raw_data TEXT,
    UNIQUE (store_id, business_date, shift_no)
);

CREATE TABLE IF NOT EXISTS eod_summaries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    store_id TEXT NOT NULL REFERENCES stores(store_id),
    business_date TEXT NOT NULL,
    closed_at TEXT NOT NULL,
    transactions_count INTEGER NOT NULL,
    net_sales DECIMAL(10, 2) NOT NULL,
    tax DECIMAL(10, 2) NOT NULL,
    gift_card_loads DECIMAL(10, 2) NOT NULL,
    grand_total DECIMAL(10, 2) NOT NULL,
    file_source TEXT NOT NULL,
    raw_data TEXT,
    UNIQUE (store_id, business_date)
);

CREATE TABLE IF NOT EXISTS eod_reconciliations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    store_id TEXT NOT NULL REFERENCES stores(store_id),
    business_date TEXT NOT NULL,
    reconciled_at TEXT NOT NULL,
    status TEXT NOT NULL, -- 'MATCHED', 'MISMATCH', 'REVIEW_REQUIRED'
    computed_transactions INTEGER NOT NULL,
    reported_transactions INTEGER NOT NULL,
    computed_net_sales DECIMAL(10, 2) NOT NULL,
    reported_net_sales DECIMAL(10, 2) NOT NULL,
    computed_tax DECIMAL(10, 2) NOT NULL,
    reported_tax DECIMAL(10, 2) NOT NULL,
    computed_gift_card_loads DECIMAL(10, 2) NOT NULL,
    reported_gift_card_loads DECIMAL(10, 2) NOT NULL,
    computed_grand_total DECIMAL(10, 2) NOT NULL,
    reported_grand_total DECIMAL(10, 2) NOT NULL,
    is_internally_consistent BOOLEAN NOT NULL DEFAULT 1,
    discrepancies TEXT, -- JSON detailed breakdown
    explanation TEXT,
    UNIQUE (store_id, business_date)
);

CREATE TABLE IF NOT EXISTS import_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_name TEXT NOT NULL UNIQUE,
    file_path TEXT NOT NULL,
    file_format TEXT NOT NULL, -- 'XML_V2', 'JSON_V3'
    file_type TEXT NOT NULL, -- 'TLOG', 'SHIFT', 'EOD', 'PRICELIST', 'ACK', 'REJ'
    store_id TEXT,
    business_date TEXT,
    imported_at TEXT NOT NULL,
    status TEXT NOT NULL, -- 'ACCEPTED', 'DUPLICATE_SKIPPED', 'QUARANTINED', 'PARTIALLY_ACCEPTED'
    records_accepted INTEGER NOT NULL DEFAULT 0,
    duplicates_skipped INTEGER NOT NULL DEFAULT 0,
    rows_flagged INTEGER NOT NULL DEFAULT 0,
    error_message TEXT
);

CREATE TABLE IF NOT EXISTS quarantine_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_name TEXT NOT NULL UNIQUE,
    file_path TEXT NOT NULL,
    quarantined_at TEXT NOT NULL,
    reason TEXT NOT NULL,
    raw_content_preview TEXT,
    resolved BOOLEAN DEFAULT 0,
    resolution_notes TEXT
);

CREATE TABLE IF NOT EXISTS price_changes (
    change_id TEXT PRIMARY KEY,
    store_id TEXT NOT NULL REFERENCES stores(store_id),
    created_at TEXT NOT NULL,
    sent_at TEXT,
    status TEXT NOT NULL DEFAULT 'PENDING', -- 'PENDING', 'APPLIED', 'PARTIAL', 'REJECTED'
    file_name TEXT NOT NULL,
    error_code TEXT,
    message TEXT,
    items_count INTEGER DEFAULT 0,
    items_data TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS purchases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_number TEXT NOT NULL,
    supplier_name TEXT NOT NULL,
    invoice_date TEXT NOT NULL,
    subtotal DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    fees DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    discounts DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    total_amount DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    status TEXT NOT NULL DEFAULT 'SAVED',
    file_name TEXT,
    raw_extraction TEXT,
    lines TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- Indexes for lightning fast queries
CREATE INDEX IF NOT EXISTS idx_transactions_store_date ON transactions(store_id, business_date);
CREATE INDEX IF NOT EXISTS idx_transactions_seq ON transactions(store_id, seq);
CREATE INDEX IF NOT EXISTS idx_transactions_type ON transactions(type, status);
CREATE INDEX IF NOT EXISTS idx_events_store_date ON events(store_id, business_date);
CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type);
CREATE INDEX IF NOT EXISTS idx_lines_tx_id ON transaction_lines(transaction_id);
CREATE INDEX IF NOT EXISTS idx_items_dept ON items(store_id, dept_code);
