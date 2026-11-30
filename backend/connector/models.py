"""Normalized internal data models for connector ingestion."""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import List, Optional, Dict, Any

@dataclass
class ParsedLine:
    line_no: int
    line_type: str  # ITEM, GIFT_CARD, TAX, TENDER, CASH_DROP
    item_code: Optional[str] = None
    variant: Optional[str] = None
    description: Optional[str] = None
    dept_code: Optional[str] = None
    qty: Decimal = Decimal("0.000")
    unit_price: Decimal = Decimal("0.00")
    amount: Decimal = Decimal("0.00")
    tax_group: Optional[str] = None
    taxable_amount: Optional[Decimal] = None
    status: str = "OK"  # OK, VOID, CANCELLED
    extra_data: Dict[str, Any] = field(default_factory=dict)
    is_flagged: bool = False
    flag_reason: Optional[str] = None

@dataclass
class ParsedTransaction:
    store_id: str
    seq: int
    type: str  # SALE, REFUND, NO_SALE, CASH_DROP
    status: str  # COMPLETED, CANCELLED
    device_id: str
    staff_id: str
    shift_no: int
    started_at: str
    ended_at: str
    business_date: str
    batch_seq: int
    format_version: str
    file_source: str
    original_seq: Optional[int] = None
    net_amount: Decimal = Decimal("0.00")
    tax_amount: Decimal = Decimal("0.00")
    gift_card_loads: Decimal = Decimal("0.00")
    total_amount: Decimal = Decimal("0.00")
    lines: List[ParsedLine] = field(default_factory=list)
    is_flagged: bool = False
    flag_reasons: List[str] = field(default_factory=list)

@dataclass
class ParsedBatch:
    store_id: str
    business_date: str
    batch_seq: int
    format_version: str
    created_at: str
    record_count: int
    file_source: str
    transactions: List[ParsedTransaction] = field(default_factory=list)

@dataclass
class ParsedShiftSummary:
    store_id: str
    business_date: str
    shift_no: int
    closed_at: str
    opening_float: Decimal
    counted_cash: Decimal
    file_source: str
    raw_data: Dict[str, Any]

@dataclass
class ParsedEODSummary:
    store_id: str
    business_date: str
    closed_at: str
    transactions_count: int
    net_sales: Decimal
    tax: Decimal
    gift_card_loads: Decimal
    grand_total: Decimal
    file_source: str
    raw_data: Dict[str, Any]

@dataclass
class ParsedItemResult:
    code: str
    variant: str
    action: str
    result: str  # APPLIED or REJECTED
    error_code: Optional[str] = None
    message: Optional[str] = None

@dataclass
class ParsedChangeAck:
    change_id: str
    store_id: str
    processed_at: str
    result: str  # APPLIED, PARTIAL, REJECTED, ALREADY_APPLIED
    file_source: str
    item_results: List[ParsedItemResult] = field(default_factory=list)

@dataclass
class ParsedChangeReject:
    change_id: str
    store_id: str
    processed_at: str
    error_code: str
    message: str
    file_source: str
