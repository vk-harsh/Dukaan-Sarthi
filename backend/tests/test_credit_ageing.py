"""Night 5A M2 tests: exact FIFO customer credit ageing in integer paise."""

from __future__ import annotations

from datetime import datetime, time as dtime, timedelta

from bi_engine.bi_insights import generate_bi_insights
from bi_engine.ingestion import create_ingestion_skill
from bi_engine.op_store import OperationalStore
from bi_engine.shop_ops import ShopOperationsService


def _make_shop(tmp_path):
    store = OperationalStore(str(tmp_path / "shop.db"))
    ing = create_ingestion_skill(str(tmp_path / "shop.duckdb"))
    ops = ShopOperationsService(store, ing)
    return store, ing, ops


def _add_entry(store, customer: str, action: str, amount_paise: int, ts: float, undone: int = 0):
    with store.transaction() as conn:
        conn.execute(
            "INSERT INTO khata_entries (customer, action, item, quantity, unit, amount_paise, source_type, source_ref, created_at, is_undone) "
            "VALUES (?, ?, '', 1.0, 'unit', ?, 'manual', '', ?, ?)",
            (customer, action, amount_paise, ts, undone),
        )


def test_recent_credit_not_counted_as_overdue(tmp_path):
    store, ing, ops = _make_shop(tmp_path)
    try:
        now_ts = datetime(2026, 12, 21, 12, 0).timestamp()
        _add_entry(store, "Ramesh", "udhaar_debit", 50000, now_ts - 45 * 86400)   # ₹500 (45d old)
        _add_entry(store, "Ramesh", "udhaar_debit", 100000, now_ts - 1 * 86400)   # ₹1,000 (1d old)

        ageing = ops.khata_ageing(now=now_ts)
        assert ageing["total_outstanding"] == 1500.0
        assert ageing["overdue_30_plus"] == 500.0
        assert ageing["overdue_30_plus_accounts"] == 1
        assert ageing["buckets"] == {"0_7": 1000.0, "8_30": 0.0, "31_60": 500.0, "61_90": 0.0, "over_90": 0.0}
        assert ageing["allocation_method"] == "fifo"

        # Insight must report ₹500 (not ₹1,500)
        insights = generate_bi_insights(ops, now=datetime(2026, 12, 21, 12, 0), lang="en")
        credit_ins = [i for i in insights["insights"] if i["id"] == "credit_aging_30"]
        assert len(credit_ins) == 1
        assert "₹500" in credit_ins[0]["title"]
        assert "₹1,500" not in credit_ins[0]["title"]
    finally:
        store.close()
        ing.conn.close()


def test_fifo_partial_repayment_and_boundaries(tmp_path):
    store, ing, ops = _make_shop(tmp_path)
    try:
        now_ts = datetime(2026, 12, 21, 12, 0).timestamp()
        # Sita: ₹400 (100d), ₹300 (65d), ₹200 (30d exact), ₹100 (31d exact); repaid ₹500
        # FIFO clears ₹400 (100d) + ₹100 of ₹300 (65d) -> remaining ₹200 (65d), ₹100 (31d), ₹200 (30d)
        _add_entry(store, "Sita", "udhaar_debit", 40000, now_ts - 100 * 86400)
        _add_entry(store, "Sita", "udhaar_debit", 30000, now_ts - 65 * 86400)
        _add_entry(store, "Sita", "udhaar_debit", 10000, now_ts - 31 * 86400)
        _add_entry(store, "Sita", "udhaar_debit", 20000, now_ts - 30 * 86400)
        _add_entry(store, "Sita", "udhaar_payment", 50000, now_ts - 5 * 86400)

        # Undone entry must be ignored completely
        _add_entry(store, "Sita", "udhaar_debit", 99900, now_ts - 120 * 86400, undone=1)

        # Advance payment customer (paid more than debited)
        _add_entry(store, "Mohan", "udhaar_debit", 10000, now_ts - 10 * 86400)
        _add_entry(store, "Mohan", "udhaar_payment", 25000, now_ts - 2 * 86400)

        # Fractional paise customer
        _add_entry(store, "Geeta", "udhaar_debit", 10033, now_ts - 40 * 86400)
        _add_entry(store, "Geeta", "udhaar_debit", 5067, now_ts - 2 * 86400)
        _add_entry(store, "Geeta", "udhaar_payment", 4025, now_ts - 1 * 86400)
        # FIFO leaves 60.08 (40d -> 31_60) + 50.67 (2d -> 0_7) = 110.75

        # Fully settled customer must not appear
        _add_entry(store, "Settled", "udhaar_debit", 50000, now_ts - 50 * 86400)
        _add_entry(store, "Settled", "udhaar_payment", 50000, now_ts - 1 * 86400)

        res = ops.khata_ageing(now=now_ts)
        assert round(sum(res["buckets"].values()), 2) == res["total_outstanding"]
        assert round(res["buckets"]["31_60"] + res["buckets"]["61_90"] + res["buckets"]["over_90"], 2) == res["overdue_30_plus"]
        assert res["advance_credit"] == 150.0
        assert res["overdue_30_plus_accounts"] == 2
        assert {c["customer"] for c in res["customers"]} == {"Sita", "Geeta"}

        by_name = {c["customer"]: c for c in res["customers"]}
        assert by_name["Sita"]["balance"] == 500.0
        assert by_name["Sita"]["overdue_30_plus"] == 300.0  # ₹200 (65d) + ₹100 (31d); day 30 stays in 8_30
        assert by_name["Sita"]["buckets"]["8_30"] == 200.0
        assert by_name["Sita"]["buckets"]["31_60"] == 100.0
        assert by_name["Sita"]["buckets"]["61_90"] == 200.0

        assert by_name["Geeta"]["balance"] == 110.75
        assert by_name["Geeta"]["overdue_30_plus"] == 60.08
        assert by_name["Geeta"]["buckets"]["0_7"] == 50.67
        assert by_name["Geeta"]["buckets"]["31_60"] == 60.08
    finally:
        store.close()
        ing.conn.close()
