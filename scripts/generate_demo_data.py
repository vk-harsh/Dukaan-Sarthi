"""
Phase 18 J1: Deterministic Seeded Kirana Demo-Data Generator (seed=42).
Produces an offline synthetic CSV cleanly marked as Demo Data for reproducible runs.
"""

import argparse
import csv
import hashlib
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PRODUCTS = [
    ("Aashirvaad Atta 5kg", "Staples", 235.0, 265.0, 195.0, 5),
    ("Tata Salt 1kg", "Staples", 28.0, 30.0, 21.0, 0),
    ("Amul Ghee 500ml", "Dairy", 310.0, 340.0, 270.0, 12),
    ("Fortune Mustard Oil 1L", "Oils", 155.0, 175.0, 130.0, 5),
    ("Maggi Noodles 70g", "Instant", 14.0, 15.0, 11.0, 18),
    ("Madhur Sugar 1kg", "Staples", 48.0, 54.0, 41.0, 5),
    ("Tata Tea Gold 250g", "Beverages", 165.0, 180.0, 138.0, 5),
    ("Dettol Soap Pack of 4", "Personal Care", 148.0, 160.0, 115.0, 18),
]
CUSTOMERS = ["Sharma Ji", "Verma Stores", "Patel Mart", "Gupta Traders", "Anita Verma", "Walk-in Customer"]


def generate_demo_csv(out_path: Path, seed: int = 42, rows: int = 365) -> str:
    rng = random.Random(seed)
    start_dt = date(2025, 1, 1)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "date", "invoice_no", "customer_name", "product_name", "category",
            "payment_mode", "payment_status", "due_days", "due_amount",
            "quantity", "unit_price", "mrp", "cost_price", "total_amount",
            "gst_rate", "gst_amount", "margin_pct", "stock", "is_demo_data",
        ])
        for i in range(rows):
            d = start_dt + timedelta(days=i % 730)
            p_name, cat, price, mrp, cost, gst_rate = PRODUCTS[rng.randrange(len(PRODUCTS))]
            qty = rng.randint(1, 6)
            tot = round(price * qty, 2)
            gst = round(tot * gst_rate / 100.0, 2)
            margin = round((price - cost) / price * 100.0, 1)
            overdue = rng.random() < 0.15
            pmode = "Udhaar" if overdue else rng.choice(["Cash", "UPI", "Card"])
            pstat = "Overdue" if overdue else "Paid"
            ddays = rng.randint(5, 45) if overdue else 0
            damt = tot if overdue else 0.0
            stock = rng.choice([0, 2, 5, 14, 30, 55])
            w.writerow([
                d.isoformat(), f"DEMO-{1000 + i}", CUSTOMERS[rng.randrange(len(CUSTOMERS))],
                p_name, cat, pmode, pstat, ddays, damt, qty, price, mrp, cost,
                tot, gst_rate, gst, margin, stock, "DEMO_SYNTHETIC",
            ])
    return hashlib.sha256(out_path.read_bytes()).hexdigest()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--rows", type=int, default=365)
    ap.add_argument("--out", default=str(ROOT / "backend" / "sample_data" / "seeded_demo_sales.csv"))
    args = ap.parse_args()
    digest = generate_demo_csv(Path(args.out), seed=args.seed, rows=args.rows)
    print(f"Generated {args.rows} seeded rows -> {args.out} (sha256={digest[:16]}...)")
