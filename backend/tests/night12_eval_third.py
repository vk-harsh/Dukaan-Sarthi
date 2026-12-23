"""Night 12: a third unseen language set, on a fourth synthetic shop, scored by the frozen `night12_eval.py`.

    python tests/night12_eval_third.py --json out.json

The first set was opened on commit dd90599 and the second on b061456. Each found unsafe readings and was then used for repairs, so
both are development data now. This one was written and locked after those repairs and before it was run on anything. Same author as the parser: it is unseen, not independent.
"""
from __future__ import annotations

import night12_eval as e12

FIXTURE = e12.HERE / "fixtures" / "assistant_third_night12.jsonl"
LOCK = e12.HERE / "fixtures" / "night12_language_third.sha256"

SHOP = [
    ("Kohinoor Rice 1kg", "Rice & Flour", "pkt", 130, 60, 6), ("Fortune Besan 500g", "Rice & Flour", "pkt", 62, 60, 6), ("Jaggery", "Grocery", "kg", 70, 90, 10), ("Masoor Dal", "Pulses", "kg", 105, 90, 10),
    ("Rajma", "Pulses", "kg", 150, 60, 8), ("Saffola Oil 1L", "Oil & Ghee", "ltr", 175, 60, 6), ("Engine Mustard Oil 1L", "Oil & Ghee", "ltr", 165, 60, 6), ("Dalda 1kg", "Oil & Ghee", "pkt", 140, 40, 5),
    ("Parle-G 80g", "Biscuits", "pkt", 10, 300, 30), ("Good Day Butter 75g", "Biscuits", "pkt", 20, 90, 10), ("Good Day Cashew 75g", "Biscuits", "pkt", 20, 90, 10), ("Hide & Seek 100g", "Biscuits", "pkt", 30, 90, 10),
    ("Yippee 6-Pack", "Noodles", "pkt", 80, 60, 8), ("Maggi 12-Pack", "Noodles", "pkt", 165, 60, 8), ("Maaza 600ml", "Beverages", "btl", 40, 3, 20), ("Fanta 750ml", "Beverages", "btl", 40, 60, 8),
    ("Fanta 2L", "Beverages", "btl", 95, 60, 8), ("Amul Gold Milk 500ml", "Dairy", "pkt", 34, 200, 20), ("Amul Gold Milk 1L", "Dairy", "pkt", 66, 200, 20), ("Amul Masti Dahi 200g", "Dairy", "cup", 20, 60, 8),
    ("Amul Paneer 200g", "Dairy", "pkt", 90, 40, 5), ("Amul Butter 500g", "Dairy", "pkt", 285, 40, 5), ("Margo Soap 75g", "Personal Care", "pcs", 35, 90, 10), ("Dove Soap 100g", "Personal Care", "pcs", 60, 90, 10),
    ("Sunsilk Shampoo 180ml", "Personal Care", "btl", 150, 40, 5), ("Tide Powder 500g", "Household", "pkt", 65, 90, 10), ("Harpic 1L", "Household", "btl", 205, 40, 5), ("Odonil 50g", "Household", "pcs", 55, 2, 12),
    ("Carrot", "Fresh", "kg", 45, 200, 20), ("Cauliflower", "Fresh", "piece", 35, 90, 10), ("Cucumber", "Fresh", "kg", 30, 200, 20), ("Apples", "Fresh", "kg", 160, 90, 10),
    ("Natraj Pencil", "Stationery", "pcs", 5, 300, 30), ("Camlin Eraser", "Stationery", "pcs", 5, 300, 30), ("Cello Tape 1 inch", "Stationery", "pcs", 25, 2, 8),
]
SOLD = [("Maaza 600ml", 9), ("Odonil 50g", 5), ("Cello Tape 1 inch", 1), ("Parle-G 80g", 12)]
PEOPLE = ["Rohan Pillai", "Asha Kulkarni", "Asha Bhatt", "Yusuf Ansari", "Geeta Sahu"]


def install() -> None:
    before = e12.shop
    e12.shop = lambda name: (SHOP, SOLD, PEOPLE) if name == "third" else before(name)
    e12.FIXTURES["third"] = FIXTURE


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
        report = e12.run(Path(tmp), "third")
    Path(args.json).write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report["summary"], indent=1, ensure_ascii=False))
