"""
Night 5B Real Product & Customer Ambiguity Resolution (Gap A3).
Matches utterances against live authorized local inventory and customers using stable IDs.
Never picks the first fuzzy match silently; never exposes raw customer records to Gemini.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from asistent.contracts import ClarificationCandidate


def _mask_phone(mobile: Optional[str]) -> str:
    digits = re.sub(r"\D+", "", str(mobile or ""))
    if len(digits) >= 4:
        return f"••••{digits[-4:]}"
    return ""


def find_matching_products(ops: Any, query: str, limit: int = 5) -> List[Dict[str, Any]]:
    """Return authorized local products matching `query` tokens (never selects first silently)."""
    q = re.sub(r"\s+", " ", str(query or "").strip().lower())
    if not q or len(q) < 2 or ops is None:
        return []
    tokens = [t for t in re.split(r"[^a-z0-9\u0900-\u097f]+", q) if len(t) >= 2]
    if not tokens:
        return []

    rows = ops.inventory.list_products(include_cost=False) if hasattr(ops, "inventory") else []
    exact: List[Dict[str, Any]] = []
    partial: List[Dict[str, Any]] = []
    for p in rows:
        name = str(p.get("product_name") or "").strip()
        nl = name.lower()
        if nl == q:
            exact.append(p)
        elif all(t in nl for t in tokens):
            partial.append(p)
    matches = exact if len(exact) == 1 and not partial else (exact + partial)
    matches.sort(key=lambda x: (str(x.get("product_name") or "").lower(), int(x.get("id") or 0)))
    return matches[:limit]


def find_matching_customers(ops: Any, query: str, limit: int = 5) -> List[Dict[str, Any]]:
    """Return authorized local customers matching `query` (minimal distinguishing info only)."""
    q = re.sub(r"\s+", " ", str(query or "").strip().lower())
    if not q or len(q) < 2 or ops is None:
        return []
    rows = ops.list_customers() if hasattr(ops, "list_customers") else []
    exact: List[Dict[str, Any]] = []
    partial: List[Dict[str, Any]] = []
    for c in rows:
        name = str(c.get("name") or "").strip()
        nl = name.lower()
        if nl == q:
            exact.append(c)
        elif q in nl:
            partial.append(c)
    # Never silently collapse two customers sharing a prefix/name!
    matches = exact if len(exact) == 1 and not partial else (exact + partial)
    matches.sort(key=lambda x: (str(x.get("name") or "").lower(), int(x.get("id") or 0)))
    return matches[:limit]


def product_candidates(products: List[Dict[str, Any]]) -> List[ClarificationCandidate]:
    out: List[ClarificationCandidate] = []
    for idx, p in enumerate(products, start=1):
        pid = int(p["id"])
        name = str(p.get("product_name") or "Product")
        unit = str(p.get("unit") or "unit")
        price = float(p.get("unit_price") or 0.0)
        label = f"{name} ({unit}, ₹{price:g})"
        out.append(ClarificationCandidate(
            index=idx,
            stable_id=f"prod_{pid}",
            label=label,
            kind="product",
            payload={
                "product_id": pid,
                "product_name": name,
                "unit": unit,
                "unit_price": price,
                "aliases": [name.lower(), str(pid)],
            },
        ))
    return out


def customer_candidates(customers: List[Dict[str, Any]]) -> List[ClarificationCandidate]:
    out: List[ClarificationCandidate] = []
    for idx, c in enumerate(customers, start=1):
        cid = int(c["id"])
        name = str(c.get("name") or "Customer")
        masked = _mask_phone(c.get("mobile"))
        tag = f"{masked}" if masked else f"#{cid}"
        label = f"{name} ({tag})"
        out.append(ClarificationCandidate(
            index=idx,
            stable_id=f"cust_{cid}",
            label=label,
            kind="customer",
            payload={
                "customer_id": cid,
                "customer_name": name,
                "aliases": [name.lower(), str(cid), masked.replace("•", "") if masked else ""],
            },
        ))
    return out


def verify_entity_exists(ops: Any, cand_payload: Dict[str, Any]) -> Tuple[bool, str]:
    """Recheck live local existence before acting on a previously selected clarification option."""
    if ops is None:
        return False, "Store unavailable."
    if "product_id" in cand_payload:
        pid = int(cand_payload["product_id"])
        row = ops.inventory.find_row(pid)
        return (row is not None), ("ok" if row is not None else "Product no longer exists.")
    if "customer_id" in cand_payload:
        cid = int(cand_payload["customer_id"])
        custs = ops.list_customers()
        ok = any(int(c["id"]) == cid for c in custs)
        return ok, ("ok" if ok else "Customer no longer exists.")
    return True, "ok"
