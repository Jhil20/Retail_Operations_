"""Free Hugging Face Serverless Inference API Client for Retail Operations."""

import os
import re
import json
import logging
from typing import Dict, Any, List, Optional
import httpx

from backend.config import HUGGINGFACE_API_KEY, HF_CHAT_MODEL, HF_VISION_MODEL

logger = logging.getLogger(__name__)

# Hugging Face Serverless endpoints
HF_ROUTER_URL = "https://router.huggingface.co/hf-inference/v1/chat/completions"
HF_INFERENCE_BASE = "https://api-inference.huggingface.co/models"

def get_hf_headers() -> Dict[str, str]:
    """Builds authorization header with Hugging Face token."""
    token = HUGGINGFACE_API_KEY.strip()
    if not token:
        return {}
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }

def is_hf_configured() -> bool:
    """Checks whether a Hugging Face API key/token is available."""
    return bool(HUGGINGFACE_API_KEY and len(HUGGINGFACE_API_KEY.strip()) > 5)

def call_hf_chat(
    messages: List[Dict[str, str]],
    model: Optional[str] = None,
    max_tokens: int = 600,
    temperature: float = 0.1
) -> Optional[str]:
    """
    Calls Hugging Face free Serverless Inference API using OpenAI-compatible chat endpoint.
    Default free models: Qwen/Qwen2.5-7B-Instruct or meta-llama/Llama-3.2-3B-Instruct.
    """
    if not is_hf_configured():
        logger.debug("Hugging Face API key not configured; skipping HF remote call.")
        return None

    target_model = model or HF_CHAT_MODEL
    headers = get_hf_headers()

    payload = {
        "model": target_model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature
    }

    try:
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(HF_ROUTER_URL, headers=headers, json=payload)
            if resp.status_code == 200:
                data = resp.json()
                return data["choices"][0]["message"]["content"]
            
            # Fallback to direct model inference endpoint if router returns 404 or specific code
            alt_url = f"{HF_INFERENCE_BASE}/{target_model}"
            prompt_text = "\n".join([f"{m['role'].upper()}: {m['content']}" for m in messages]) + "\nASSISTANT:"
            alt_resp = client.post(
                alt_url,
                headers=headers,
                json={"inputs": prompt_text, "parameters": {"max_new_tokens": max_tokens, "temperature": temperature}}
            )
            if alt_resp.status_code == 200:
                res = alt_resp.json()
                if isinstance(res, list) and len(res) > 0:
                    generated = res[0].get("generated_text", "")
                    if "ASSISTANT:" in generated:
                        return generated.split("ASSISTANT:")[-1].strip()
                    return generated
                return str(res)
            
            logger.warning(f"Hugging Face API returned status {resp.status_code}: {resp.text[:200]}")
            return None
    except Exception as e:
        logger.warning(f"Failed to communicate with Hugging Face API: {e}")
        return None

def extract_json_from_text(text: str) -> Optional[Dict[str, Any]]:
    """Extracts first valid JSON object or array from LLM response text."""
    if not text:
        return None
    text = text.strip()
    
    # Try direct parse
    try:
        return json.loads(text)
    except Exception:
        pass

    # Try extracting markdown ```json ... ``` block
    match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if match:
        try:
            return json.loads(match.group(1))
        except Exception:
            pass

    # Try finding outermost { ... }
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(text[start:end+1])
        except Exception:
            pass

    return None

def call_hf_extract_invoice_data(
    invoice_text: str,
    file_name: str,
    model: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """
    Uses a free Hugging Face model to parse raw invoice text into structured JSON.
    Guarded downstream by deterministic math validation.
    """
    if not is_hf_configured() or not invoice_text.strip():
        return None

    system_prompt = (
        "You are an expert retail invoice parser for Brightleaf Market. "
        "Extract the following fields from the invoice text as JSON:\n"
        "{\n"
        '  "supplier_name": "Supplier company name",\n'
        '  "invoice_number": "Invoice ID or number",\n'
        '  "invoice_date": "YYYY-MM-DD",\n'
        '  "due_date": "YYYY-MM-DD or null",\n'
        '  "terms": "Net 30, COD, etc. or null",\n'
        '  "bill_to": "Brightleaf Market location or null",\n'
        '  "lines": [\n'
        '    {\n'
        '      "item_code": "Barcode or supplier code or null",\n'
        '      "description": "Item description",\n'
        '      "cases": 1.0,\n'
        '      "units_per_case": 1,\n'
        '      "case_cost": 0.00,\n'
        '      "line_total": 0.00,\n'
        '      "handwritten_note": "Any handwritten notes or adjustments, e.g. 3 recd vs 4 printed"\n'
        "    }\n"
        "  ],\n"
        '  "subtotal": 0.00,\n'
        '  "fees": 0.00,\n'
        '  "fee_description": "Delivery, container deposit, etc.",\n'
        '  "discounts": 0.00,\n'
        '  "total": 0.00,\n'
        '  "adjustment_note": "Explanation of any adjustments"\n'
        "}\n"
        "Output ONLY raw valid JSON. Do not add conversational text or markdown explanation."
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Invoice filename: {file_name}\n\nInvoice Text Content:\n{invoice_text[:3500]}"}
    ]

    response_text = call_hf_chat(messages, model=model, max_tokens=1500, temperature=0.0)
    if response_text:
        parsed = extract_json_from_text(response_text)
        if parsed and isinstance(parsed, dict) and "lines" in parsed:
            return parsed

    return None

def call_hf_synthesize_answer(
    question: str,
    sql_query: str,
    results: List[Dict[str, Any]],
    model: Optional[str] = None
) -> Optional[str]:
    """
    Uses free Hugging Face chat model to write a concise, conversational answer for store owners
    based on the exact verified SQL query results.
    """
    if not is_hf_configured():
        return None

    system_prompt = (
        "You are an executive operations analyst for Brightleaf Market grocery stores. "
        "The user will provide a business question, the SQL query executed on the store database, "
        "and the exact verified result rows. "
        "Write a concise, professional 1-2 sentence conversational answer summarizing the findings. "
        "Include exact dollar figures and percentages from the data. Do NOT invent or alter any numbers."
    )

    data_snippet = json.dumps(results[:15], indent=2)
    user_prompt = f"Question: {question}\n\nSQL: {sql_query}\n\nData Rows:\n{data_snippet}"

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt}
    ]

    ans = call_hf_chat(messages, model=model, max_tokens=250, temperature=0.1)
    return ans.strip() if ans else None

def call_hf_generate_sql(question: str, model: Optional[str] = None) -> Optional[str]:
    """
    Translates an open-ended store owner question into a valid read-only SQLite query.
    Enforces strict SELECT statements and adds LIMIT if necessary.
    """
    if not is_hf_configured():
        return None

    schema_prompt = (
        "You are an expert SQL engineer for SQLite. Write a single read-only SQL SELECT query to answer the user's question about Brightleaf Market.\n"
        "DATABASE SCHEMA:\n"
        "- stores(store_id TEXT PRIMARY KEY, store_name TEXT, timezone TEXT) [BL01=Riverside, BL02=Old Town]\n"
        "- devices(store_id, device_id, device_type) [R*=counter, K*=self_checkout kiosk]\n"
        "- staff(store_id, staff_id, name, role)\n"
        "- departments(store_id, code, name) [Grocery, Produce, Deli, Bakery, Dairy, Snacks, Beverage, Household, etc.]\n"
        "- items(store_id, item_code, description, dept_code, price)\n"
        "- transactions(id, store_id, seq, type, status, device_id, staff_id, shift_no, business_date, net_amount, tax_amount, total_amount)\n"
        "  * type: 'SALE', 'REFUND', 'NO_SALE', 'CASH_DROP'\n"
        "  * status: 'COMPLETED', 'CANCELLED'\n"
        "  * business_date format: YYYY-MM-DD (between '2026-10-01' and '2026-10-14')\n"
        "- transaction_lines(id, transaction_id, line_no, line_type, item_code, description, dept_code, qty, unit_price, amount, status, extra_data)\n"
        "  * line_type: 'ITEM', 'GIFT_CARD', 'TAX', 'TENDER'\n"
        "  * For sales by item/dept: filter tl.line_type = 'ITEM' AND tl.status != 'VOID' AND t.status = 'COMPLETED'\n"
        "- events(id, store_id, business_date, seq, event_type, device_id, staff_id, amount)\n"
        "- shift_summaries(store_id, business_date, shift_no, counted_cash, expected_cash, cash_variance)\n\n"
        "RULES:\n"
        "1. Return ONLY the raw SQL query. No markdown formatting, no ```sql, no explanation.\n"
        "2. ONLY use SELECT or WITH. Never INSERT, UPDATE, DELETE, DROP, ALTER, PRAGMA.\n"
        "3. Always add 'LIMIT 25' at the end if the query is not an aggregate query.\n"
    )

    messages = [
        {"role": "system", "content": schema_prompt},
        {"role": "user", "content": f"User Question: {question}"}
    ]

    sql = call_hf_chat(messages, model=model, max_tokens=300, temperature=0.0)
    if not sql:
        return None

    sql = sql.strip().replace("```sql", "").replace("```", "").strip()
    upper_sql = sql.upper()
    if not (upper_sql.startswith("SELECT") or upper_sql.startswith("WITH")):
        return None
    for forbidden in ["INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "PRAGMA", "ATTACH"]:
        if forbidden in upper_sql:
            return None
    if ";" in sql:
        sql = sql.split(";")[0].strip()
    return sql
