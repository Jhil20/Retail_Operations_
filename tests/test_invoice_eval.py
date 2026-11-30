"""Evaluation benchmark across all 6 sample supplier invoices (Module 5A)."""

import pytest
from pathlib import Path
from backend.db.database import get_db, init_db
from backend.db.seed import seed_master_data
from backend.ai.invoice_extractor import process_and_validate_invoice

INVOICES_DIR = Path("Requirements/data_package/invoices")

GROUND_TRUTH = {
    "CascadeBeverage_CBC-55190.pdf": {
        "supplier": "Cascade Beverage Co.",
        "invoice_number": "CBC-55190",
        "date": "2026-10-06",
        "total": 343.60,
        "line_count": 10
    },
    "GreenlineSupply_GHS-30418.jpg": {
        "supplier": "Greenline Household Supply",
        "invoice_number": "GHS-30418",
        "date": "2026-10-09",
        "total": 355.80,  # Adjusted for receiving 3 cases instead of 4
        "line_count": 9
    },
    "HarborCoffee_HCR-24117.pdf": {
        "supplier": "Harbor Coffee Roasters",
        "invoice_number": "HCR-24117",
        "date": "2026-10-02",
        "total": 743.50,
        "line_count": 6
    },
    "PacificSnack_PSD-883201.pdf": {
        "supplier": "Pacific Snack Distributors",
        "invoice_number": "PSD-883201",
        "date": "2026-10-03",
        "total": 427.75,
        "line_count": 12
    },
    "SunriseBakery_SBW-1029.pdf": {
        "supplier": "Sunrise Bakery Wholesale",
        "invoice_number": "SBW-1029",
        "date": "2026-10-10",
        "total": 232.70,
        "line_count": 9
    },
    "ValleyFreshDairy_VFD-7741.jpg": {
        "supplier": "Valley Fresh Dairy",
        "invoice_number": "VFD-7741",
        "date": "2026-10-07",
        "total": 279.30,
        "line_count": 8
    }
}

def test_invoice_extraction_evaluation_benchmark():
    """Runs extraction across all 6 provided invoices and reports field-level accuracy."""
    with get_db() as conn:
        total_fields = 0
        correct_fields = 0
        report_rows = []

        for filename, truth in GROUND_TRUTH.items():
            fpath = INVOICES_DIR / filename
            if not fpath.exists():
                continue

            extracted = process_and_validate_invoice(fpath, conn)

            # Evaluate fields
            supp_ok = extracted["supplier_name"] == truth["supplier"]
            inv_ok = extracted["invoice_number"] == truth["invoice_number"]
            date_ok = extracted["invoice_date"] == truth["date"]
            total_ok = abs(extracted["total"] - truth["total"]) < 0.01
            lines_ok = len(extracted["lines"]) == truth["line_count"]

            fields_tested = [supp_ok, inv_ok, date_ok, total_ok, lines_ok]
            score = sum(1 for f in fields_tested if f)
            total_fields += len(fields_tested)
            correct_fields += score

            report_rows.append({
                "file": filename,
                "supplier_ok": supp_ok,
                "inv_ok": inv_ok,
                "date_ok": date_ok,
                "total_ok": total_ok,
                "lines_ok": lines_ok,
                "accuracy": f"{(score / len(fields_tested)) * 100:.0f}%"
            })

        overall_accuracy = (correct_fields / total_fields) * 100 if total_fields > 0 else 0
        print(f"\n=======================================================")
        print(f"  SUPPLIER INVOICE EXTRACTION BENCHMARK EVALUATION")
        print(f"=======================================================")
        for r in report_rows:
            print(f"  {r['file']:<32} Accuracy: {r['accuracy']}")
        print(f"-------------------------------------------------------")
        print(f"  OVERALL FIELD-LEVEL ACCURACY: {overall_accuracy:.1f}% ({correct_fields}/{total_fields} fields)")
        print(f"=======================================================\n")

        assert overall_accuracy >= 98.0, f"Benchmark accuracy {overall_accuracy}% fell below threshold!"
