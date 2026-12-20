"""
Business packs: what a kind of shop needs, as plain data. Shape: Pack in desktop/src/api/contract.ts.

Product details live in Product.attributes, so changing the pack never deletes anything.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from bi_engine.op_store import OperationalStore

META_KEY = "active_pack"


def _field(key: str, label: str, label_hi: str, type_: str = "text", options: Optional[List[str]] = None) -> Dict[str, Any]:
    return {"key": key, "label": label, "label_hi": label_hi, "type": type_, "options": options or []}


_BRAND = _field("brand", "Brand", "ब्रांड")

PACKS: List[Dict[str, Any]] = [
    {
        "id": "general",
        "name": "Har tarah ki dukaan",
        "name_hi": "हर तरह की दुकान",
        "units": ["pcs", "packet", "box", "dozen", "kg", "g", "litre", "ml", "meter"],
        "categories": [],
        "fields": [],
        "bill_fields": [],
    },
    {
        "id": "kirana",
        "name": "Kirana / General store",
        "name_hi": "किराना / जनरल स्टोर",
        "units": ["kg", "g", "litre", "ml", "pcs", "packet", "dozen", "box"],
        "categories": [
            "Atta, Chawal, Dal", "Tel, Ghee", "Masale", "Chini, Namak, Gud", "Doodh, Dahi", "Biscuit, Namkeen",
            "Chai, Coffee", "Cold drink", "Sabun, Shampoo", "Safai ka saamaan", "Pooja ka saamaan",
        ],
        "fields": [_field("expiry_date", "Expiry date", "एक्सपायरी की तारीख", "date")],
        "bill_fields": [],
    },
    {
        "id": "clothing",
        "name": "Kapde ki dukaan",
        "name_hi": "कपड़े की दुकान",
        "units": ["pcs", "set", "jodi", "meter"],
        "categories": ["Shirt", "T-shirt", "Pant, Jeans", "Kurta", "Saree", "Suit", "Lehenga", "Bachchon ke kapde", "Innerwear", "Garam kapde"],
        "fields": [
            _field("size", "Size", "साइज़"),
            _field("colour", "Colour", "रंग"),
            _BRAND,
            _field("fabric", "Kapda (cotton, silk...)", "कपड़ा (कॉटन, सिल्क...)"),
        ],
        "bill_fields": [],
    },
    {
        "id": "mobile",
        "name": "Mobile / Electronics",
        "name_hi": "मोबाइल / इलेक्ट्रॉनिक्स",
        "units": ["pcs", "set", "box"],
        "categories": ["Mobile", "Charger, Cable", "Earphone, Speaker", "Cover, Glass", "Battery, Power bank", "TV", "Pankha, Cooler", "Ghar ki machine", "Repair"],
        "fields": [
            _BRAND,
            _field("model", "Model", "मॉडल"),
            _field("ram_storage", "RAM / Storage", "रैम / स्टोरेज"),
            _field("warranty_months", "Warranty (mahine)", "वारंटी (महीने)", "number"),
        ],
        "bill_fields": [_field("imei", "IMEI / Serial no.", "IMEI / सीरियल नं.")],
    },
]

_IDS = {p["id"] for p in PACKS}

# Old bills keep their labels after the shop changes its pack.
BILL_FIELD_LABELS = {f["key"]: f["label"] for p in PACKS for f in p["bill_fields"]}


def pack_list(store: OperationalStore) -> Dict[str, Any]:
    with store._lock:
        row = store.conn.execute("SELECT value FROM app_meta WHERE key = ?", (META_KEY,)).fetchone()
    active = json.loads(row["value"]) if row else "general"
    return {"active": active if active in _IDS else "general", "packs": PACKS}


def set_active_pack(store: OperationalStore, pack_id: str) -> Dict[str, Any]:
    if pack_id not in _IDS:
        raise ValueError("Yeh dukaan ka type list mein nahi hai.")
    with store.transaction() as conn:
        conn.execute("INSERT OR REPLACE INTO app_meta (key, value) VALUES (?, ?)", (META_KEY, json.dumps(pack_id)))
        store.audit("PACK_CHANGE", {"pack_id": pack_id})
    return pack_list(store)
