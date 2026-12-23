"""Night 12: the last unseen language set, on a fifth synthetic shop, scored by the frozen `night12_eval.py`.

    python tests/night12_eval_fourth.py --json out.json

The three sets before it were opened on dd90599, b061456 and 65f6b7c. Each found faults and was then used for repairs, so they are
development data now. This one was written after the repairs in 223d0c2 and locked before it was run on anything.
Rule set beforehand: its result is the one that is reported, right or wrong. Faults it finds may be repaired, but its score is not run up.
Same author as the parser: it is unseen, not independent. It says nothing about speech or a real shop.
"""
from __future__ import annotations

import night12_eval as e12

FIXTURE = e12.HERE / "fixtures" / "assistant_fourth_night12.jsonl"
LOCK = e12.HERE / "fixtures" / "night12_language_fourth.sha256"

SHOP = [
    ("Moong Dal", "Pulses", "kg", 118, 90, 10), ("Green Peas", "Fresh", "kg", 80, 60, 8), ("Wheat Loose", "Rice & Flour", "kg", 34, 300, 30), ("Rajdhani Atta 5kg", "Rice & Flour", "bag", 230, 40, 5),
    ("Rajdhani Atta 10kg", "Rice & Flour", "bag", 440, 40, 5), ("Nirma Powder 1kg", "Household", "pkt", 70, 90, 10), ("Taaza Tea 100g", "Beverages", "pkt", 35, 90, 10), ("Horlicks 500g", "Beverages", "jar", 260, 40, 5),
    ("Glucon-D 125g", "Beverages", "pkt", 45, 60, 8), ("Coke 300ml", "Beverages", "btl", 20, 200, 20), ("Coke 1.25L", "Beverages", "btl", 65, 90, 10), ("Mother Dairy Milk 500ml", "Dairy", "pkt", 28, 200, 20),
    ("Nandini Ghee 200ml", "Oil & Ghee", "pkt", 150, 40, 5), ("Britannia Cheese 200g", "Dairy", "pkt", 140, 40, 5), ("Curd Pouch 500g", "Dairy", "pkt", 35, 60, 8), ("Santoor Soap 4-Pack", "Personal Care", "pkt", 150, 60, 8),
    ("Pears Soap 75g", "Personal Care", "pcs", 55, 60, 8), ("Dettol Liquid 250ml", "Personal Care", "btl", 99, 40, 5), ("Bingo Mad Angles 60g", "Snacks", "pkt", 20, 90, 10), ("Uncle Chipps 50g", "Snacks", "pkt", 20, 90, 10),
    ("Haldiram Sev 200g", "Snacks", "pkt", 55, 60, 8), ("Okra", "Fresh", "kg", 60, 60, 8), ("Cabbage", "Fresh", "piece", 30, 60, 8), ("Oranges", "Fresh", "kg", 90, 60, 8), ("Banana", "Fresh", "dozen", 60, 60, 8),
    ("Ship Matchbox", "Household", "pcs", 2, 400, 40), ("Candle Pack", "Household", "pkt", 40, 60, 8), ("Cycle Agarbatti", "Household", "pkt", 25, 90, 10), ("LED Bulb 9W", "Household", "pcs", 95, 60, 8),
    ("Classmate Register", "Stationery", "pcs", 80, 60, 8), ("Fevistick 8g", "Stationery", "pcs", 20, 90, 10),
]
SOLD = [("Ship Matchbox", 10), ("Coke 300ml", 6), ("Nirma Powder 1kg", 2)]
PEOPLE = ["Vikram Joshi", "Sanjay Gupta", "Sanjay Patil", "Rekha Shah"]


def install() -> None:
    before = e12.shop
    e12.shop = lambda name: (SHOP, SOLD, PEOPLE) if name == "fourth" else before(name)
    e12.FIXTURES["fourth"] = FIXTURE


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
        report = e12.run(Path(tmp), "fourth")
    Path(args.json).write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report["summary"], indent=1, ensure_ascii=False))
