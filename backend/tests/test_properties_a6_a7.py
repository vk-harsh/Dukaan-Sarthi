"""
Property-based tests for Phase 9 A6 (Udhaar risk monotonicity/bounds)
and A7 (Integer paise money correctness, GST exactness, MRP & margin invariants).
"""

import random
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from bi_engine.ingestion import create_ingestion_skill
from bi_engine.ml_engine import create_ml_engine
from bi_engine.money import compute_invoice_line_paise, paise_to_rupees, to_paise


def _make_single_party_csv(path: Path, due_days: int, due_amount: float, due_bills: int, total_bills: int) -> None:
    lines = ["date,invoice_no,customer_name,product_name,quantity,unit_price,total_amount,payment_status,due_days,due_amount"]
    for i in range(total_bills):
        is_due = i < due_bills
        dd = due_days if is_due else 0
        da = due_amount / max(1, due_bills) if is_due else 0.0
        st = "Overdue" if is_due else "Paid"
        lines.append(f"2026-06-{(i % 28) + 1:02d},INV-{i},Sharma Ji,Atta,1,100,{max(da, 100):.2f},{st},{dd},{da:.2f}")
    path.write_text("\n".join(lines), encoding="utf-8")


def test_a6_udhaar_score_bounds_monotonicity_and_bucket_partition(tmp_path):
    rng = random.Random(42)
    ing = create_ingestion_skill(str(tmp_path / "u_prop.duckdb"))
    ml = create_ml_engine(ing)

    for trial in range(25):
        base_days = rng.randint(1, 60)
        base_amt = round(rng.uniform(50.0, 15000.0), 2)
        total_b = rng.randint(2, 10)
        due_b = rng.randint(1, total_b)

        p_base = tmp_path / f"b_{trial}.csv"
        p_more_days = tmp_path / f"d_{trial}.csv"
        p_more_amt = tmp_path / f"a_{trial}.csv"
        _make_single_party_csv(p_base, base_days, base_amt, due_b, total_b)
        _make_single_party_csv(p_more_days, base_days + rng.randint(1, 30), base_amt, due_b, total_b)
        _make_single_party_csv(p_more_amt, base_days, base_amt + rng.uniform(100.0, 5000.0), due_b, total_b)

        ing.ingest_file(str(p_base), table_name="t_base")
        ing.ingest_file(str(p_more_days), table_name="t_days")
        ing.ingest_file(str(p_more_amt), table_name="t_amt")

        r_base = ml.udhaar_risk("t_base")
        r_days = ml.udhaar_risk("t_days")
        r_amt = ml.udhaar_risk("t_amt")

        s_base = r_base["customers"][0]["risk_score"]
        s_days = r_days["customers"][0]["risk_score"]
        s_amt = r_amt["customers"][0]["risk_score"]

        assert 0.0 <= s_base <= 100.0
        assert 0.0 <= s_days <= 100.0
        assert 0.0 <= s_amt <= 100.0
        assert s_days >= s_base, f"Increasing due_days decreased score: {s_days} < {s_base}"
        assert s_amt >= s_base, f"Increasing due_amount decreased score: {s_amt} < {s_base}"

        # Bucket partition invariant: sum of bucket counts/amounts == total overdue
        b = r_base["buckets"]
        assert b["0_15"]["count"] + b["15_30"]["count"] + b["30_plus"]["count"] == due_b
        bucket_sum = round(b["0_15"]["amount"] + b["15_30"]["amount"] + b["30_plus"]["amount"], 2)
        assert abs(bucket_sum - r_base["total_overdue_amount"]) <= 0.02
        assert "heuristic" in r_base["scoring_note"].lower()


def test_a7_random_invoice_paise_and_gst_report_exactness(tmp_path):
    rng = random.Random(2026)
    rates = [0, 5, 12, 18, 28]
    rows = ["date,invoice_no,product_name,quantity,unit_price,gst_rate,gst_amount,total_amount,stock,mrp,cost_price"]

    raw_gross_p = 0
    raw_gst_p = 0
    for i in range(150):
        price = round(rng.uniform(1.05, 999.99), 2)
        qty = rng.randint(1, 15)
        rate = rng.choice(rates)
        disc = rng.choice([0, 2.5, 5, 10])
        inclusive = rng.choice([False, True])

        line = compute_invoice_line_paise(price, qty, rate, disc, gst_inclusive=inclusive)
        # Exact integer-paise identities
        assert line["taxable_paise"] + line["cgst_paise"] + line["sgst_paise"] == line["total_paise"]
        assert line["cgst_paise"] + line["sgst_paise"] == line["gst_paise"]

        raw_gross_p += line["total_paise"]
        raw_gst_p += line["gst_paise"]
        mrp = round(price * rng.uniform(1.01, 1.25), 2)
        cost = round(price * rng.uniform(0.65, 0.88), 2)
        rows.append(
            f"2026-06-{(i % 28) + 1:02d},INV-{i:04d},SKU-{i % 10},{qty},{price:.2f},{rate},"
            f"{paise_to_rupees(line['gst_paise']):.2f},{paise_to_rupees(line['total_paise']):.2f},"
            f"{rng.randint(1, 100)},{mrp:.2f},{cost:.2f}"
        )

    csv_p = tmp_path / "inv.csv"
    csv_p.write_text("\n".join(rows), encoding="utf-8")
    ing = create_ingestion_skill(str(tmp_path / "inv.duckdb"))
    ing.ingest_file(str(csv_p), table_name="inv_tbl")
    ml = create_ml_engine(ing)

    gst = ml.gst_summary("inv_tbl")
    assert to_paise(gst["totals"]["total_gross"]) == raw_gross_p
    assert to_paise(gst["totals"]["total_gst"]) == raw_gst_p
    assert (
        to_paise(gst["totals"]["total_taxable"])
        + to_paise(gst["totals"]["cgst"])
        + to_paise(gst["totals"]["sgst"])
        == to_paise(gst["totals"]["total_gross"])
    )

    # MRP & margin floor invariant on random catalog pricing
    pricing = ml.suggest_pricing("inv_tbl", top_n=20, max_increase_pct=15.0, min_margin_pct=8.0)
    for s in pricing["suggestions"]:
        if s.get("mrp") is not None:
            assert s["suggested_price"] <= s["mrp"] + 1e-9
        if s.get("cost_price") is not None:
            floor = round(s["cost_price"] * 1.08, 2)
            assert s["suggested_price"] + 0.02 >= min(floor, s["mrp"] or floor)
