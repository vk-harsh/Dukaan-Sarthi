"""Night 12: a second unseen language set, on a third synthetic shop, scored by the frozen `night12_eval.py`.

    python tests/night12_eval_second.py --json out.json

The first unseen set was opened once on commit dd90599 and then used to find faults, so it is development data now. This one
was written and locked after those repairs and before it was run on anything. Same author as the parser: it is unseen, not independent.
"""
from __future__ import annotations

import night12_eval as e12

FIXTURE = e12.HERE / "fixtures" / "assistant_second_night12.jsonl"
LOCK = e12.HERE / "fixtures" / "night12_language_second.sha256"

SHOP = [
    ("Daawat Rice 5kg", "Rice & Flour", "bag", 520, 40, 5), ("Pillsbury Atta 5kg", "Rice & Flour", "bag", 265, 60, 5), ("Loose Sugar", "Grocery", "kg", 46, 300, 20),
    ("Arhar Dal", "Pulses", "kg", 160, 90, 10), ("Chana Dal", "Pulses", "kg", 95, 90, 10), ("Gemini Oil 1L", "Oil & Ghee", "ltr", 155, 60, 6), ("Amul Ghee 500ml", "Oil & Ghee", "pkt", 340, 30, 4),
    ("Captain Cook Salt 1kg", "Grocery", "pkt", 24, 90, 10), ("Parle Rusk 200g", "Biscuits", "pkt", 35, 60, 8), ("50-50 Maska Chaska 120g", "Biscuits", "pkt", 30, 60, 8),
    ("KitKat 4-Finger", "Chocolates", "pcs", 25, 90, 10), ("Lays Magic Masala 50g", "Snacks", "pkt", 20, 90, 10), ("Society Tea 250g", "Beverages", "pkt", 140, 40, 6),
    ("Tetley Tea 250g", "Beverages", "pkt", 150, 40, 6), ("Nescafe Sunrise 50g", "Beverages", "jar", 110, 30, 5), ("Gokul Milk 500ml", "Dairy", "pkt", 28, 200, 20),
    ("Gokul Milk 1L", "Dairy", "pkt", 54, 200, 20), ("Gokul Dahi 400g", "Dairy", "cup", 40, 60, 8), ("Modern Bread", "Dairy", "pkt", 45, 60, 8), ("Eggs", "Dairy", "piece", 7, 900, 60),
    ("Lux Soap 3-Pack", "Personal Care", "pkt", 105, 60, 8), ("Lifebuoy Soap 4-Pack", "Personal Care", "pkt", 120, 60, 8), ("Pepsodent 150g", "Personal Care", "pcs", 95, 60, 8),
    ("Sensodyne 75g", "Personal Care", "pcs", 130, 30, 5), ("Wheel Powder 1kg", "Household", "pkt", 68, 60, 8), ("Ariel Powder 1kg", "Household", "pkt", 230, 40, 5),
    ("Onion", "Fresh", "kg", 36, 300, 20), ("Potato", "Fresh", "kg", 27, 300, 20), ("Tomato", "Fresh", "kg", 42, 300, 20), ("Garlic", "Fresh", "kg", 180, 30, 5), ("Green Chilli", "Fresh", "kg", 90, 30, 5),
    ("Kinley Water 1L", "Beverages", "btl", 20, 200, 20), ("Sprite 750ml", "Beverages", "btl", 40, 60, 8), ("Sprite 2L", "Beverages", "btl", 95, 60, 8), ("Linc Pen", "Stationery", "pcs", 10, 200, 20),
    ("Navneet Notebook", "Stationery", "pcs", 45, 90, 10), ("Eveready Battery AA", "Household", "pcs", 18, 90, 10),
]
SOLD = [("Eggs", 24), ("Loose Sugar", 5), ("Modern Bread", 4)]
PEOPLE = ["Deepak Nair", "Deepak Rane", "Shabana Khan", "Kavita Iyer", "Joseph Mathew"]


def install() -> None:
    before = e12.shop
    e12.shop = lambda name: (SHOP, SOLD, PEOPLE) if name == "second" else before(name)
    e12.FIXTURES["second"] = FIXTURE


if __name__ == "__main__":
    import argparse
    import json
    import logging
    import sys
    import tempfile
    from pathlib import Path

    ap = argparse.ArgumentParser()
    ap.add_argument("--json", required=True)
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    logging.disable(logging.CRITICAL)
    install()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        report = e12.run(Path(tmp), "second")
    Path(args.json).write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report["summary"], indent=1, ensure_ascii=False))
