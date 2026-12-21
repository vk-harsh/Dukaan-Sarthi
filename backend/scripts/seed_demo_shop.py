"""
Deterministic 90-day synthetic retail demonstration dataset generator for Dukaan Sarthi.

Creates a realistic Indian general store ("Sarthi General Store") inside an EXPLICITLY
ISOLATED DUKAAN_DATA_DIR using real domain services (InventoryService, PurchaseService,
ShopOperationsService, ReturnService).

Safety guarantees:
- Refuses to modify any existing non-empty database unless --reset-isolated-demo is passed
  AND the directory contains the .sarthi_demo_marker file written by this script.
- Uses a fixed random seed (--seed, default 42) and configurable reference date (--end-date).
- Never generates real phone numbers, real GSTINs, credentials, or API keys.
- Reconciles bills, returns, customer credit balances, and stock movements cleanly.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import shutil
import sys
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Tuple

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from bi_engine.ingestion import create_ingestion_skill
from bi_engine.live_analytics import LiveAnalytics
from bi_engine.op_store import OperationalStore
from bi_engine.purchases import PurchaseService
from bi_engine.returns import ReturnService
from bi_engine.shop_ops import ShopOperationsService

MARKER_FILE = ".sarthi_demo_marker"

# (name, category, unit, sale_price, cost_price, mrp, gst_rate, reorder_level, opening_stock, mode)
# mode: "normal" | "fast" | "slow" | "low_target" | "out_target"
CATALOG_SPEC: List[Tuple[str, str, str, float, float, float, float, float, float, str]] = [
    # Rice & Flour (7)
    ("Aashirvaad Atta 10kg", "Rice & Flour", "bag", 435, 382, 460, 0, 6, 40, "fast"),
    ("Aashirvaad Atta 5kg", "Rice & Flour", "bag", 228, 198, 245, 0, 8, 50, "fast"),
    ("India Gate Basmati 5kg", "Rice & Flour", "bag", 560, 480, 610, 5, 5, 25, "normal"),
    ("Sona Masoori Rice 10kg", "Rice & Flour", "bag", 520, 455, 560, 0, 5, 28, "normal"),
    ("Fortune Chakki Atta 5kg", "Rice & Flour", "bag", 215, 185, 235, 0, 6, 30, "normal"),
    ("Besan 1kg", "Rice & Flour", "kg", 98, 82, 110, 0, 10, 35, "normal"),
    ("Sooji Rava 500g", "Rice & Flour", "pkt", 34, 27, 40, 0, 12, 40, "normal"),
    # Pulses & Grains (7)
    ("Toor Dal 1kg", "Pulses & Grains", "kg", 158, 134, 175, 0, 10, 45, "fast"),
    ("Moong Dal Yellow 1kg", "Pulses & Grains", "kg", 132, 110, 148, 0, 8, 32, "normal"),
    ("Chana Dal 1kg", "Pulses & Grains", "kg", 96, 79, 110, 0, 8, 35, "normal"),
    ("Masoor Dal 1kg", "Pulses & Grains", "kg", 104, 86, 118, 0, 6, 30, "normal"),
    ("Rajma Chitra 500g", "Pulses & Grains", "pkt", 88, 72, 99, 0, 6, 24, "normal"),
    ("Kabuli Chana 500g", "Pulses & Grains", "pkt", 82, 66, 95, 0, 6, 22, "normal"),
    ("Poha Thick 500g", "Pulses & Grains", "pkt", 38, 30, 45, 0, 10, 38, "normal"),
    # Cooking Oil & Ghee (7)
    ("Fortune Sunflower Oil 1L", "Cooking Oil & Ghee", "ltr", 148, 128, 165, 5, 10, 50, "fast"),
    ("Saffola Gold Oil 1L", "Cooking Oil & Ghee", "ltr", 185, 158, 205, 5, 8, 32, "normal"),
    ("Dhara Mustard Oil 1L", "Cooking Oil & Ghee", "ltr", 162, 140, 178, 5, 8, 30, "low_target"),
    ("Amul Pure Ghee 1L", "Cooking Oil & Ghee", "ltr", 615, 548, 650, 12, 4, 16, "normal"),
    ("Gowardhan Ghee 500ml", "Cooking Oil & Ghee", "pkt", 325, 286, 350, 12, 4, 18, "normal"),
    ("Groundnut Oil 1L", "Cooking Oil & Ghee", "ltr", 210, 182, 230, 5, 5, 18, "slow"),
    ("Dalda Vanaspati 500g", "Cooking Oil & Ghee", "pkt", 76, 65, 85, 5, 6, 24, "slow"),
    # Grocery Essentials (8)
    ("Tata Salt 1kg", "Grocery", "pkt", 28, 23, 30, 0, 15, 80, "fast"),
    ("Madhur Sugar 1kg", "Grocery", "kg", 48, 41, 54, 5, 20, 90, "fast"),
    ("Catch Turmeric 200g", "Grocery", "pkt", 62, 48, 72, 5, 8, 30, "normal"),
    ("Everest Red Chilli 200g", "Grocery", "pkt", 78, 61, 90, 5, 8, 28, "normal"),
    ("MDH Garam Masala 100g", "Grocery", "pkt", 86, 68, 98, 5, 6, 25, "normal"),
    ("Jeera Whole 100g", "Grocery", "pkt", 68, 52, 78, 5, 8, 26, "normal"),
    ("Kissan Mixed Jam 500g", "Grocery", "jar", 175, 146, 195, 12, 4, 16, "normal"),
    ("Maggi Noodles 4-Pack", "Grocery", "pkt", 56, 48, 60, 12, 15, 70, "fast"),
    # Dairy (6)
    ("Amul Taaza Milk 1L", "Dairy", "ltr", 72, 65, 74, 0, 15, 80, "fast"),
    ("Amul Butter 100g", "Dairy", "pkt", 58, 51, 60, 12, 10, 50, "fast"),
    ("Amul Cheese Cubes 200g", "Dairy", "pkt", 136, 118, 145, 12, 6, 24, "normal"),
    ("Mother Dairy Dahi 400g", "Dairy", "cup", 36, 30, 40, 5, 10, 35, "normal"),
    ("Fresh Paneer 200g", "Dairy", "pkt", 92, 76, 100, 0, 6, 22, "out_target"),
    ("Amul Milk Powder 500g", "Dairy", "pkt", 235, 204, 255, 5, 4, 16, "slow"),
    # Biscuits (6)
    ("Parle-G Gold 250g", "Biscuits", "pkt", 25, 20, 28, 18, 20, 95, "fast"),
    ("Britannia Good Day 200g", "Biscuits", "pkt", 40, 33, 45, 18, 15, 65, "fast"),
    ("Marie Gold 250g", "Biscuits", "pkt", 35, 28, 40, 18, 12, 55, "normal"),
    ("Hide & Seek Choco 120g", "Biscuits", "pkt", 38, 31, 42, 18, 10, 45, "normal"),
    ("Oreo Vanilla 120g", "Biscuits", "pkt", 34, 28, 35, 18, 10, 42, "normal"),
    ("Krackjack 200g", "Biscuits", "pkt", 32, 26, 35, 18, 8, 38, "normal"),
    # Snacks (6)
    ("Haldiram Bhujia 200g", "Snacks", "pkt", 55, 44, 60, 12, 12, 50, "fast"),
    ("Lays Classic Salted 50g", "Snacks", "pkt", 20, 16, 20, 12, 20, 90, "fast"),
    ("Kurkure Masala 90g", "Snacks", "pkt", 20, 16, 20, 12, 18, 80, "normal"),
    ("Bikaji Moong Dal 200g", "Snacks", "pkt", 58, 46, 65, 12, 8, 32, "normal"),
    ("Roasted Peanuts 200g", "Snacks", "pkt", 48, 38, 55, 5, 6, 25, "normal"),
    ("Popcorn Classic 90g", "Snacks", "pkt", 30, 23, 35, 12, 8, 28, "slow"),
    # Beverages (7)
    ("Tata Tea Gold 500g", "Beverages", "pkt", 295, 252, 320, 5, 8, 35, "fast"),
    ("Red Label Tea 250g", "Beverages", "pkt", 142, 120, 155, 5, 8, 34, "normal"),
    ("Nescafe Classic 50g", "Beverages", "jar", 178, 150, 195, 18, 6, 24, "normal"),
    ("Bournvita 500g", "Beverages", "jar", 245, 212, 268, 18, 5, 20, "normal"),
    ("Real Mango Juice 1L", "Beverages", "pkt", 118, 96, 130, 12, 8, 32, "normal"),
    ("Coca-Cola 750ml", "Beverages", "btl", 40, 33, 45, 28, 15, 65, "fast"),
    ("Bisleri Water 1L", "Beverages", "btl", 20, 15, 20, 18, 24, 100, "low_target"),
    # Personal Care (6)
    ("Dettol Soap 4-Pack", "Personal Care", "pkt", 148, 124, 165, 18, 8, 36, "normal"),
    ("Dove Soap 3-Pack", "Personal Care", "pkt", 162, 136, 180, 18, 6, 28, "normal"),
    ("Colgate Strong Teeth 200g", "Personal Care", "pcs", 116, 95, 130, 18, 8, 40, "fast"),
    ("Clinic Plus Shampoo 175ml", "Personal Care", "btl", 108, 88, 120, 18, 6, 28, "normal"),
    ("Parachute Coconut Oil 200ml", "Personal Care", "btl", 94, 78, 105, 18, 8, 32, "normal"),
    ("Ponds Talc Powder 100g", "Personal Care", "pcs", 98, 79, 110, 18, 5, 18, "slow"),
    # Household Cleaning (6)
    ("Surf Excel Easy Wash 1kg", "Household Cleaning", "pkt", 142, 120, 155, 18, 8, 42, "fast"),
    ("Tide Plus Lemon 1kg", "Household Cleaning", "pkt", 128, 108, 140, 18, 8, 36, "normal"),
    ("Vim Dishwash Bar 3-Pack", "Household Cleaning", "pkt", 30, 24, 35, 18, 12, 50, "normal"),
    ("Harpic Power Plus 500ml", "Household Cleaning", "btl", 106, 86, 115, 18, 6, 28, "normal"),
    ("Lizol Floor Cleaner 500ml", "Household Cleaning", "btl", 112, 91, 125, 18, 6, 26, "normal"),
    ("Scotch-Brite Scrub Pad", "Household Cleaning", "pcs", 22, 16, 25, 18, 10, 45, "normal"),
    # Stationery (6)
    ("Classmate Notebook 172p", "Stationery", "pcs", 65, 50, 72, 12, 10, 40, "normal"),
    ("Cello Gripper Pen Blue", "Stationery", "pcs", 10, 7, 12, 18, 25, 110, "fast"),
    ("Apsara Pencil Box", "Stationery", "box", 55, 42, 65, 12, 6, 22, "normal"),
    ("Fevicol MR 100g", "Stationery", "pcs", 44, 34, 50, 18, 6, 24, "low_target"),
    ("Natraj Eraser Pack", "Stationery", "pkt", 25, 18, 30, 12, 6, 20, "slow"),
    ("Brown Tape 2 inch", "Stationery", "pcs", 38, 28, 45, 18, 5, 18, "slow"),
]

CUSTOMERS = [
    ("Ramesh Sharma", "9000010001"), ("Sunita Verma", "9000010002"), ("Ajay Gupta", "9000010003"),
    ("Priya Nair", "9000010004"), ("Vikram Singh", "9000010005"), ("Meena Joshi", "9000010006"),
    ("Karan Malhotra", "9000010007"), ("Anjali Deshmukh", "9000010008"), ("Suresh Yadav", "9000010009"),
    ("Pooja Kulkarni", "9000010010"), ("Deepak Tiwari", "9000010011"), ("Kavita Agarwal", "9000010012"),
    ("Nitin Patel", "9000010013"), ("Rekha Mishra", "9000010014"), ("Rohit Bansal", "9000010015"),
    ("Neha Kapoor", "9000010016"), ("Harish Chandra", "9000010017"), ("Seema Choudhary", "9000010018"),
    ("Manoj Pandey", "9000010019"), ("Geeta Rao", "9000010020"), ("Arjun Menon", "9000010021"),
    ("Smita Jain", "9000010022"), ("Pankaj Thakur", "9000010023"), ("Ritu Saxena", "9000010024"),
    ("Dinesh Chauhan", "9000010025"), ("Komal Bhatia", "9000010026"), ("Rajeev Iyer", "9000010027"),
    ("Shalini Dubey", "9000010028"), ("Alok Srivastava", "9000010029"), ("Divya Reddy", "9000010030"),
]

SUPPLIERS = [
    ("Annapurna Grains Wholesale", "9000090001", "07SYNTH0001A1Z1", "Grain Mandi, Sector 4"),
    ("Bharat FMCG Distributors", "9000090002", "07SYNTH0002A1Z2", "Industrial Area Phase 2"),
    ("FreshDairy Co-op Agency", "9000090003", "07SYNTH0003A1Z3", "Milk Depot Road"),
    ("Shree Snacks & Beverages", "9000090004", "07SYNTH0004A1Z4", "Wholesale Plaza"),
    ("Swachh Care Traders", "9000090005", "07SYNTH0005A1Z5", "Central Market"),
    ("Vidya Stationery Mart", "9000090006", "07SYNTH0006A1Z6", "College Road"),
]


def _pick_hour(rng: random.Random) -> Tuple[int, int]:
    """Realistic Indian kirana store hours with morning (9–11) and evening (17–20) peaks."""
    buckets = [8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21]
    weights = [2, 6, 8, 7, 5, 4, 3, 3, 5, 9, 12, 11, 7, 3]
    hour = rng.choices(buckets, weights=weights, k=1)[0]
    minute = rng.randint(0, 59)
    return hour, minute


def _backdate_bill(conn, invoice_no: str, bdate: str, ts: float) -> None:
    conn.execute("UPDATE bills SET business_date = ?, created_at = ? WHERE invoice_no = ?", (bdate, ts, invoice_no))
    conn.execute("UPDATE bills SET cancel_business_date = ?, cancelled_at = ? WHERE invoice_no = ? AND is_cancelled = 1", (bdate, ts, invoice_no))
    conn.execute(
        "UPDATE stock_movements SET created_at = ? WHERE source_ref = ? AND reason IN ('sale', 'sale_cancel')",
        (ts, invoice_no),
    )
    conn.execute("UPDATE daybook_entries SET business_date = ?, created_at = ? WHERE source_ref = ?", (bdate, ts, invoice_no))
    conn.execute("UPDATE khata_entries SET created_at = ? WHERE source_ref = ?", (ts, invoice_no))


def _ensure_safe_dir(data_root: Path, reset: bool) -> None:
    db_file = data_root / "data" / "dukaan_op.sqlite"
    marker = data_root / MARKER_FILE
    if db_file.exists():
        if not reset:
            raise RuntimeError(
                f"Refusing to overwrite existing database at {db_file}. "
                "Use an empty isolated directory, or pass --reset-isolated-demo on a marked demo folder."
            )
        if not marker.exists():
            raise RuntimeError(
                f"Refusing to reset {data_root} because {MARKER_FILE} is missing. "
                "This protects real shop data from accidental deletion."
            )
        shutil.rmtree(data_root / "data", ignore_errors=True)
    data_root.mkdir(parents=True, exist_ok=True)
    (data_root / "data").mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps({"demo": True, "shop": "Sarthi General Store"}), encoding="utf-8")


def generate_demo_shop(
    data_root: Path,
    seed: int = 42,
    days: int = 90,
    end_date: date | None = None,
    reset: bool = False,
) -> Dict[str, Any]:
    _ensure_safe_dir(data_root, reset=reset)
    rng = random.Random(seed)
    today = end_date or date.today()
    start_day = today - timedelta(days=days - 1)

    op_db = data_root / "data" / "dukaan_op.sqlite"
    duck_db = data_root / "data" / "dukaan.duckdb"
    os.environ["DUKAAN_DATA_DIR"] = str(data_root)

    store = OperationalStore(str(op_db))
    ingestion = create_ingestion_skill(str(duck_db))
    ops = ShopOperationsService(store, ingestion)
    purchases = PurchaseService(store, ops.inventory, ops)
    returns = ReturnService(ops)

    # Shop profile (clearly fictional synthetic info)
    ops.update_shop_profile({
        "shop_name": "Sarthi General Store (Demo)",
        "address": "12 Market Lane, Demo Nagar",
        "phone": "9000000000",
        "gstin": "07SYNTH0000D1Z0",
        "bill_footer": "Synthetic Demo Receipt - Thank you!",
        "assistant_name": "Sarthi",
    })

    # Seed suppliers & customers
    supplier_ids = [purchases.create_supplier(n, m, g, a)["id"] for n, m, g, a in SUPPLIERS]
    customer_names = []
    for name, mobile in CUSTOMERS:
        ops.create_customer(name=name, mobile=mobile, address="Demo Nagar", confirmed=True)
        customer_names.append(name)

    # Seed products (opening stock set safely before 90-day history)
    products: List[Dict[str, Any]] = []
    for idx, (name, cat, unit, sale, cost, mrp, gst, reorder, opening, mode) in enumerate(CATALOG_SPEC, start=1):
        p = ops.inventory.create_product({
            "product_name": name,
            "sku": f"SGS-{idx:03d}",
            "barcode": f"89090000{idx:04d}",
            "category": cat,
            "unit": unit,
            "unit_price": sale,
            "cost_price": cost,
            "mrp": mrp,
            "gst_rate": gst,
            "reorder_level": reorder,
            "opening_stock": opening * 2 if mode not in ("slow", "out_target", "low_target") else opening,
            "track_stock": True,
        })
        p["_mode"] = mode
        products.append(p)

    # Backdate opening stock movements to start_day - 1
    opening_ts = datetime.combine(start_day - timedelta(days=1), dtime(9, 0)).timestamp()
    with store.transaction() as conn:
        conn.execute("UPDATE products SET created_at = ?, updated_at = ?", (opening_ts, opening_ts))
        conn.execute("UPDATE stock_movements SET created_at = ? WHERE reason = 'opening'", (opening_ts,))

    # Build weighted pool for realistic velocity
    active_pool = [p for p in products if p["_mode"] != "slow"]
    slow_pool = [p for p in products if p["_mode"] == "slow"]
    weights = [3.2 if p["_mode"] == "fast" else (1.0 if p["_mode"] == "normal" else 0.7) for p in active_pool]

    # Track live stock locally so we restock realistically via PurchaseService (never impossible stock)
    stock_cache: Dict[int, float] = {}
    for p in products:
        row = ops.inventory.find_row(product_id=p["id"])
        stock_cache[p["id"]] = float(row["stock_milli"]) / 1000.0

    bill_count = 0
    return_count = 0
    cancel_count = 0
    purchase_count = 0
    credit_repayments = 0
    saved_invoices_for_return: List[Tuple[str, str, float]] = []

    for offset in range(days):
        cur_day = start_day + timedelta(days=offset)
        bdate = cur_day.isoformat()
        weekday = cur_day.weekday()  # 0=Mon, 5=Sat, 6=Sun

        # Gentle upward trend + weekend lift + deterministic noise
        seasonal = 1.0 + 0.14 * math.sin((offset / max(1, days)) * math.pi * 2.0) + 0.10 * (offset / max(1, days))
        weekend_mult = 1.32 if weekday in (5, 6) else (1.10 if weekday == 4 else 1.0)
        target_bills = max(4, int(round(rng.uniform(7, 11) * seasonal * weekend_mult)))
        if cur_day == today:
            # Make "today" look actively in-progress so forecast bands remain visible & natural
            target_bills = rng.randint(3, 5)

        # Replenish low stock every ~10 days using real PurchaseService
        if offset > 0 and offset % 10 == 0:
            to_buy = []
            for p in products:
                if p["_mode"] in ("out_target", "low_target", "slow"):
                    continue
                if stock_cache[p["id"]] <= max(10.0, float(p["reorder_level"]) * 1.5):
                    buy_qty = float(rng.choice([25, 35, 50]))
                    to_buy.append({
                        "product_id": p["id"],
                        "quantity": buy_qty,
                        "unit_cost": p["cost_price"],
                        "gst_rate": p["gst_rate"],
                    })
                    stock_cache[p["id"]] += buy_qty
            if to_buy:
                sid = supplier_ids[(offset // 10) % len(supplier_ids)]
                est_total = sum(x["quantity"] * x["unit_cost"] for x in to_buy)
                pr = purchases.commit_purchase(
                    items=to_buy,
                    supplier_id=sid,
                    bill_no=f"SUP-{offset:03d}",
                    paid_amount=round(est_total * 0.75, 2),
                    payment_mode=rng.choice(["cash", "upi", "bank"]),
                    confirmed=True,
                )
                pts = datetime.combine(cur_day, dtime(9, 15)).timestamp()
                with store.transaction() as conn:
                    conn.execute("UPDATE purchases SET business_date = ?, created_at = ? WHERE id = ?", (bdate, pts, pr["id"]))
                    conn.execute(
                        "UPDATE stock_movements SET created_at = ? WHERE source_ref = ? AND reason = 'purchase'",
                        (pts, f"purchase:{pr['id']}"),
                    )
                    conn.execute(
                        "UPDATE daybook_entries SET business_date = ?, created_at = ? WHERE source_type = 'purchase' AND source_ref = ?",
                        (bdate, pts, str(pr["id"])),
                    )
                    conn.execute(
                        "UPDATE supplier_ledger SET created_at = ? WHERE source_ref = ?",
                        (pts, f"purchase:{pr['id']}"),
                    )
                purchase_count += 1

        # Create bills for the day
        for b_idx in range(target_bills):
            if cur_day == today:
                hour = min(datetime.now().hour, rng.randint(8, max(8, datetime.now().hour)))
                minute = rng.randint(0, max(0, datetime.now().minute if hour == datetime.now().hour else 59))
            else:
                hour, minute = _pick_hour(rng)
            bts = datetime.combine(cur_day, dtime(hour, minute)).timestamp()

            # Pick 1..4 distinct items with available stock
            num_items = rng.choices([1, 2, 3, 4], weights=[28, 38, 22, 12], k=1)[0]
            chosen_ids = set()
            line_items = []
            for _ in range(num_items * 2):
                if len(line_items) >= num_items:
                    break
                p = rng.choices(active_pool, weights=weights, k=1)[0]
                if p["id"] in chosen_ids:
                    continue
                avail = stock_cache[p["id"]]
                if avail < 1:
                    continue
                qty = float(rng.choices([1, 2, 3], weights=[62, 28, 10], k=1)[0])
                if qty > avail:
                    qty = 1.0
                chosen_ids.add(p["id"])
                line_items.append({
                    "product_id": p["id"],
                    "product_name": p["product_name"],
                    "quantity": qty,
                    "unit_price": p["unit_price"],
                    "mrp": p["mrp"],
                    "gst_rate": p["gst_rate"],
                    "discount_pct": 0,
                })
                stock_cache[p["id"]] -= qty

            # Rare slow-item sale only in first 20 days so those items genuinely show "slow-moving"
            if offset < 18 and slow_pool and b_idx == 0 and offset % 6 == 0:
                sp = slow_pool[(offset // 6) % len(slow_pool)]
                if stock_cache[sp["id"]] >= 1:
                    line_items.append({
                        "product_id": sp["id"],
                        "product_name": sp["product_name"],
                        "quantity": 1.0,
                        "unit_price": sp["unit_price"],
                        "mrp": sp["mrp"],
                        "gst_rate": sp["gst_rate"],
                        "discount_pct": 0,
                    })
                    stock_cache[sp["id"]] -= 1.0

            if not line_items:
                continue

            mode = rng.choices(["cash", "upi", "udhaar"], weights=[50, 35, 15], k=1)[0]
            if mode == "udhaar":
                customer = rng.choice(customer_names)
                amount_paid = 0.0
            else:
                customer = rng.choice(customer_names) if rng.random() < 0.35 else "Walk-in"
                amount_paid = None

            saved = ops.commit_bill(
                customer_name=customer,
                items=line_items,
                payment_mode=mode,
                amount_paid=amount_paid,
                gst_inclusive=True,
                confirmed=True,
            )
            with store.transaction() as conn:
                _backdate_bill(conn, saved["invoice_no"], bdate, bts)
            bill_count += 1

            # Record occasional cancellation (~1.5% of non-today bills)
            if cur_day != today and rng.random() < 0.015:
                ops.cancel_bill(saved["invoice_no"], "Customer changed mind (demo)")
                for it in line_items:
                    stock_cache[it["product_id"]] += it["quantity"]
                with store.transaction() as conn:
                    _backdate_bill(conn, saved["invoice_no"], bdate, bts + 120)
                cancel_count += 1
                continue

            if cur_day != today and mode in ("cash", "upi") and len(line_items) >= 2 and rng.random() < 0.03:
                saved_invoices_for_return.append((saved["invoice_no"], bdate, bts + 600))

        # Process up to 1 return when queued
        if saved_invoices_for_return and offset % 9 == 0:
            inv, rbdate, rts = saved_invoices_for_return.pop(0)
            detail = returns.get_bill(inv)
            if not detail["is_cancelled"] and detail["lines"]:
                first_line = detail["lines"][0]
                if first_line["quantity"] >= 1:
                    ret = returns.commit(
                        invoice_no=inv,
                        items=[{"line_no": first_line["line_no"], "quantity": 1, "restock": True}],
                        refund_mode="cash",
                        reason="Damaged pack replaced (demo)",
                        confirmed=True,
                    )
                    with store.transaction() as conn:
                        conn.execute("UPDATE bill_returns SET business_date = ?, created_at = ? WHERE return_no = ?", (rbdate, rts, ret["return_no"]))
                        conn.execute("UPDATE daybook_entries SET business_date = ?, created_at = ? WHERE source_ref = ?", (rbdate, rts, ret["return_no"]))
                        conn.execute("UPDATE stock_movements SET created_at = ? WHERE source_ref = ? AND reason = 'sale_return'", (rts, ret["return_no"]))
                    return_count += 1

        # Occasional customer credit repayment so balances stay realistic
        if offset % 3 == 0 and offset > 5:
            open_dues = [b for b in ops.khata_balances() if b["balance"] >= 100]
            if open_dues:
                chosen = rng.choice(open_dues)
                pay_amt = round(min(chosen["balance"], max(50.0, chosen["balance"] * rng.uniform(0.35, 0.75))), 2)
                entry = ops.add_daybook_entry(
                    direction="in",
                    amount=pay_amt,
                    mode=rng.choice(["cash", "upi"]),
                    category="udhaar_received",
                    party_name=chosen["customer"],
                    note="Credit repayment (demo)",
                    business_date=bdate,
                    confirmed=True,
                )
                rts = datetime.combine(cur_day, dtime(17, 30)).timestamp()
                with store.transaction() as conn:
                    conn.execute("UPDATE daybook_entries SET created_at = ? WHERE id = ?", (rts, entry["id"]))
                    conn.execute("UPDATE khata_entries SET created_at = ? WHERE source_type = 'daybook' AND source_ref = ?", (rts, str(entry["id"])))
                credit_repayments += 1

        # Daily small shop expense
        if offset % 2 == 0:
            exp_note, exp_amt = rng.choice([
                ("Tea & snacks", 60.0),
                ("Delivery auto fare", 120.0),
                ("Shop cleaning supplies", 85.0),
                ("Electricity bill share", 250.0),
            ])
            exp_entry = ops.add_daybook_entry(
                direction="out",
                amount=exp_amt,
                mode="cash",
                category="expense",
                note=exp_note,
                business_date=bdate,
                confirmed=True,
            )
            ets = datetime.combine(cur_day, dtime(11 if cur_day == today else 18, 0)).timestamp()
            with store.transaction() as conn:
                conn.execute("UPDATE daybook_entries SET created_at = ? WHERE id = ?", (ets, exp_entry["id"]))

    # Ensure designated out-of-stock / low-stock demo items actually reflect those states clearly
    for p in products:
        row = ops.inventory.find_row(product_id=p["id"])
        cur_milli = int(row["stock_milli"])
        if p["_mode"] == "out_target" and cur_milli > 0:
            with store.transaction() as conn:
                ops.inventory.move_stock(p["id"], -cur_milli, "count", "demo-adjust", "Demo out-of-stock state")
        elif p["_mode"] == "low_target" and cur_milli > 3000:
            with store.transaction() as conn:
                ops.inventory.move_stock(p["id"], 2000 - cur_milli, "count", "demo-adjust", "Demo low-stock state")

    # Give today a realistic opening cash float so "Cash in drawer" is positive and accurate
    ops.set_opening(2000.0, today.isoformat())

    # Sync DuckDB analytical view so Hisaab & NL2SQL read real 90-day bills immediately
    LiveAnalytics(ingestion, store).rebuild()

    # Close DuckDB & SQLite cleanly
    open_dues = [b for b in ops.khata_balances() if b["balance"] > 0]
    stock_stat = ops.inventory.stock_status()
    summary = {
        "data_dir": str(data_root),
        "shop": "Sarthi General Store (Demo)",
        "seed": seed,
        "days": days,
        "from_date": start_day.isoformat(),
        "to_date": today.isoformat(),
        "products": len(products),
        "customers": len(customer_names),
        "suppliers": len(supplier_ids),
        "bills": bill_count,
        "returns": return_count,
        "cancellations": cancel_count,
        "purchases": purchase_count,
        "credit_repayments": credit_repayments,
        "open_credit_customers": len(open_dues),
        "total_credit_due": round(sum(b["balance"] for b in open_dues), 2),
        "stock_counts": stock_stat["counts"],
    }
    store.close()
    ingestion.close()
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed deterministic 90-day synthetic demo shop for Dukaan Sarthi.")
    parser.add_argument("--data-dir", required=True, help="Explicit isolated target directory (never your real shop folder).")
    parser.add_argument("--seed", type=int, default=42, help="Fixed RNG seed (default: 42).")
    parser.add_argument("--days", type=int, default=90, help="Number of historical days (default: 90).")
    parser.add_argument("--end-date", default="", help="Optional reference end date YYYY-MM-DD (default: today).")
    parser.add_argument("--reset-isolated-demo", action="store_true", help="Safely wipe and recreate a marked demo folder.")
    args = parser.parse_args()

    end_d = date.fromisoformat(args.end_date) if args.end_date else None
    result = generate_demo_shop(
        data_root=Path(args.data_dir).resolve(),
        seed=args.seed,
        days=args.days,
        end_date=end_d,
        reset=args.reset_isolated_demo,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
