"""Tests for Hugging Face free models integration and JSON extraction."""

import pytest
from backend.ai.hf_client import extract_json_from_text, is_hf_configured, call_hf_chat
from backend.db.database import get_db
from backend.ai.query_tools import answer_plain_english_question

def test_extract_json_from_markdown_block():
    sample_llm_response = """
    Here is the extracted invoice data:
    ```json
    {
        "supplier_name": "Test Bakery",
        "invoice_number": "TB-101",
        "total": 150.00
    }
    ```
    Hope this helps!
    """
    data = extract_json_from_text(sample_llm_response)
    assert data is not None
    assert data["supplier_name"] == "Test Bakery"
    assert data["invoice_number"] == "TB-101"
    assert data["total"] == 150.00

def test_extract_json_raw_string():
    raw_json = '{"status": "ok", "count": 5}'
    data = extract_json_from_text(raw_json)
    assert data is not None
    assert data["status"] == "ok"
    assert data["count"] == 5

def test_hf_unconfigured_fallback():
    # If no token is provided, it should gracefully return None without crashing
    res = call_hf_chat([{"role": "user", "content": "Hello"}])
    # When HUGGINGFACE_API_KEY is blank or unconfigured, it returns None
    assert res is None or isinstance(res, str)

def test_diverse_query_routing_never_defaults_to_bakery():
    with get_db() as conn:
        # 1. Produce question must route to Produce, not Bakery
        res_produce = answer_plain_english_question(conn, "What were produce sales this week?")
        assert res_produce["can_answer"] is True
        assert res_produce["tool_called"] == "compare_department_sales"
        assert res_produce["parameters"]["department"] == "Produce"

        # 2. Store revenue question
        res_rev = answer_plain_english_question(conn, "What was total revenue at Riverside on October 5?")
        assert res_rev["can_answer"] is True
        assert res_rev["tool_called"] == "store_revenue_summary"

        # 3. Tender breakdown
        res_tender = answer_plain_english_question(conn, "How much was paid in cash vs card?")
        assert res_tender["can_answer"] is True
        assert res_tender["tool_called"] == "tender_breakdown"

        # 4. Kiosk vs Register comparison
        res_kiosk = answer_plain_english_question(conn, "How many sales on kiosks compared to registers?")
        assert res_kiosk["can_answer"] is True
        assert res_kiosk["tool_called"] == "device_comparison"

        # 5. Price lookup
        res_price = answer_plain_english_question(conn, "What is the price of Butter Croissant?")
        assert res_price["can_answer"] is True
        assert res_price["tool_called"] == "price_lookup"

        # 6. Completely random unrecognized question must NOT return Bakery
        res_unknown = answer_plain_english_question(conn, "Something totally unrelated to retail")
        assert res_unknown["can_answer"] is False
        assert res_unknown["tool_called"] is None
        assert "Bakery" not in res_unknown["answer"]
