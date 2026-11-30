"""Pricelist matching engine: exact code match + fuzzy description matching."""

import re
from typing import List, Dict, Any, Optional, Tuple

def normalize_text(text: str) -> str:
    """Normalizes text for fuzzy token matching."""
    if not text:
        return ""
    # Lowercase, strip punctuation, normalize spaces
    cleaned = re.sub(r"[^a-zA-Z0-9\s]", " ", text.lower())
    return " ".join(cleaned.split())

def token_similarity(s1: str, s2: str) -> float:
    """
    Computes token-based Jaccard and containment similarity between two strings.
    Handles retail abbreviations (e.g. 'CROIS BUTTER' vs 'Butter Croissant').
    """
    n1 = normalize_text(s1)
    n2 = normalize_text(s2)
    if not n1 or not n2:
        return 0.0
    if n1 == n2:
        return 1.0

    t1 = set(n1.split())
    t2 = set(n2.split())

    # Abbreviation expansion map
    abbrevs = {
        "crois": "croissant", "choc": "chocolate", "muffin": "muffin",
        "blueb": "blueberry", "cinn": "cinnamon", "pln": "plain",
        "evry": "everything", "whl": "whole", "mlk": "milk", "grk": "greek",
        "yog": "yogurt", "ched": "cheddar", "sltd": "salted", "crm": "cream",
        "chs": "cheese", "dz": "dozen", "ban": "banana", "wht": "white",
        "lf": "loaf", "ea": "each", "pk": "pack", "cs": "case", "oz": "oz"
    }

    t1_expanded = {abbrevs.get(t, t) for t in t1}
    t2_expanded = {abbrevs.get(t, t) for t in t2}

    intersection = t1_expanded.intersection(t2_expanded)
    union = t1_expanded.union(t2_expanded)
    jaccard = len(intersection) / len(union) if union else 0.0

    # Prefix/containment bonus
    prefix_matches = 0
    for w1 in t1:
        for w2 in t2:
            if len(w1) >= 3 and len(w2) >= 3 and (w1.startswith(w2) or w2.startswith(w1)):
                prefix_matches += 1
                break

    containment = prefix_matches / max(len(t1), len(t2))
    score = max(jaccard, containment)

    return round(score, 3)

def match_invoice_line(
    conn,
    item_code: Optional[str],
    description: str,
    store_id: str = "BL01"
) -> Dict[str, Any]:
    """
    Matches an invoice line to catalog items.
    Priority 1: Exact item code match (100% confidence).
    Priority 2: Fuzzy description match on catalog items.
    Returns matched item details, confidence score, and top candidate alternatives.
    """
    # 1. Exact item code match
    if item_code:
        clean_code = str(item_code).strip()
        row = conn.execute("""
            SELECT item_code, variant, description, dept_code, price, tax_group, active
            FROM items
            WHERE item_code = ?
            ORDER BY (CASE WHEN store_id = ? THEN 1 ELSE 2 END), variant ASC
            LIMIT 1
        """, (clean_code, store_id)).fetchone()

        if row:
            return {
                "matched": True,
                "confidence": 1.0,
                "match_type": "EXACT_CODE",
                "item_code": row["item_code"],
                "variant": row["variant"],
                "description": row["description"],
                "dept_code": row["dept_code"],
                "current_price": float(row["price"]),
                "tax_group": row["tax_group"],
                "candidates": []
            }

    # 2. Fuzzy description matching across all catalog items
    catalog = conn.execute("""
        SELECT DISTINCT item_code, variant, description, dept_code, price, tax_group
        FROM items
        WHERE active = 'Y'
    """).fetchall()

    scored_candidates = []
    for item in catalog:
        score = token_similarity(description, item["description"])
        if score > 0.2:
            scored_candidates.append({
                "confidence": score,
                "item_code": item["item_code"],
                "variant": item["variant"],
                "description": item["description"],
                "dept_code": item["dept_code"],
                "current_price": float(item["price"]),
                "tax_group": item["tax_group"]
            })

    scored_candidates.sort(key=lambda x: x["confidence"], reverse=True)

    if scored_candidates and scored_candidates[0]["confidence"] >= 0.5:
        top = scored_candidates[0]
        return {
            "matched": True,
            "confidence": top["confidence"],
            "match_type": "FUZZY_DESCRIPTION",
            "item_code": top["item_code"],
            "variant": top["variant"],
            "description": top["description"],
            "dept_code": top["dept_code"],
            "current_price": top["current_price"],
            "tax_group": top["tax_group"],
            "candidates": scored_candidates[1:4]
        }
    else:
        return {
            "matched": False,
            "confidence": scored_candidates[0]["confidence"] if scored_candidates else 0.0,
            "match_type": "NEW_ITEM",
            "item_code": item_code,
            "variant": "000",
            "description": description,
            "dept_code": None,
            "current_price": None,
            "tax_group": None,
            "candidates": scored_candidates[:3]
        }
