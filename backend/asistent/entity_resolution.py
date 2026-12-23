"""
Night 5B Real Product & Customer Ambiguity Resolution (Gap A3).
Matches utterances against live authorized local inventory and customers using stable IDs.
Never picks the first fuzzy match silently; never exposes raw customer records to Gemini.
"""

from __future__ import annotations

import difflib
import re
from typing import Any, Dict, List, Optional, Tuple

from asistent.contracts import ClarificationCandidate
from bi_engine.spoken import sounds_alike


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


_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "ch", "ज": "j", "झ": "jh", "ञ": "n", "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh",
    "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n", "प": "p", "फ": "f", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l",
    "व": "v", "श": "sh", "ष": "sh", "स": "s", "ह": "h", "ं": "n", "ँ": "n",
}


def _sound(word: str) -> str:
    """The consonants of a word, so शर्मा and Sharma compare equal. Good enough to ask a question, never to decide."""
    if re.search(r"[\u0900-\u097f]", word):
        return "".join(_CONSONANTS.get(ch, "") for ch in word)
    s = word.lower().replace("w", "v").replace("ph", "f").replace("chh", "ch").replace("q", "k")
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiou]", "", s))


def _sounds_close(said: List[str], name: List[str]) -> bool:
    """फारूक, Farukh and Farooq; गुरप्रीत सिंह and Gurpreet Singh. A question costs one tap, a second khata for one person costs money."""
    a, b = "".join(_sound(t) for t in said), "".join(_sound(t) for t in name)
    return len(said) == len(name) and min(len(a), len(b)) >= 3 and a[0] == b[0] and difflib.SequenceMatcher(None, a, b).ratio() >= 0.8


def resolve_party(ops: Any, said: str) -> Tuple[Optional[str], List[Dict[str, Any]], bool]:
    """
    Whose khata is `said`? Returns (name to use, people to choose from, whether it may also be someone new).
    Khata entries belong together by name, so a wrong or half name would split one person's account in two.
    """
    key = re.sub(r"\s+", " ", str(said or "")).strip().lower()
    people = [{"id": c["id"], "name": str(c["name"]), "mobile": c.get("mobile")} for c in ops.list_customers()]
    listed = {p["name"].strip().lower() for p in people}
    people += [{"id": None, "name": str(b["customer"]), "mobile": None} for b in ops.khata_balances() if str(b["customer"]).strip().lower() not in listed]

    tokens = key.split()
    exact = [p for p in people if p["name"].strip().lower() == key]
    longer = [p for p in people if p not in exact and set(tokens) <= set(p["name"].lower().split())]
    if exact and not longer:
        return exact[0]["name"], [], False  # two customers with one name share one khata
    if exact or longer:
        found = sorted(exact + longer, key=lambda p: (p["name"].lower(), p["id"] or 0))
        return None, found[:5], len(found) == 1
    # The same name in the other script or another spelling comes alone: beside three Meenas, "Menon" is no answer to मीना.
    alike = [p for p in people if tokens and all(any(sounds_alike(t, n) for n in p["name"].lower().split()) for t in tokens)]
    if alike:
        alike.sort(key=lambda p: (not sounds_alike(tokens[0], p["name"].lower().split()[0]), p["name"].lower(), p["id"] or 0))
        return None, alike[:8], True
    sounds = [_sound(t) for t in tokens]
    near = [
        p for p in people
        if set(p["name"].lower().split()) < set(tokens)  # "Lakshmi aunty" may be Lakshmi
        or difflib.SequenceMatcher(None, key, p["name"].lower()).ratio() >= 0.8
        or _sounds_close(tokens, p["name"].lower().split())
        or (all(len(x) > 2 for x in sounds) and set(sounds) <= {_sound(t) for t in p["name"].split()}
            and bool(re.search(r"[\u0900-\u097f]", key)) != bool(re.search(r"[\u0900-\u097f]", p["name"])))
    ]
    near.sort(key=lambda p: (p["name"].lower(), p["id"] or 0))
    return (None, near[:4], True) if near else (said, [], False)


def has_khata(ops: Any, said: str) -> bool:
    """Whether `said` is, or may be, someone already on the customer list or in the khata."""
    name, _people, _new = resolve_party(ops, said)
    return name is None or name.lower() in {str(c["name"]).lower() for c in ops.list_customers()} | {str(b["customer"]).lower() for b in ops.khata_balances()}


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
        cid = int(c["id"]) if c.get("id") is not None else None  # None: a khata name without a customer record
        name = str(c.get("name") or "Customer")
        masked = _mask_phone(c.get("mobile"))
        label = f"{name} ({masked or f'#{cid}'})" if cid is not None else name
        out.append(ClarificationCandidate(
            index=idx,
            stable_id=f"cust_{cid}" if cid is not None else f"khata_{idx}",
            label=label,
            kind="customer",
            payload={
                **({"customer_id": cid} if cid is not None else {}),
                "customer_name": name,
                "aliases": [name.lower(), str(cid or ""), masked.replace("•", "") if masked else ""],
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
