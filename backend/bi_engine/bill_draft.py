"""Turn a spoken or typed bill line into this shop's products, or say exactly what is unclear.

Nothing here picks between two products, changes a price or guesses a brand. A line that could mean more than one
product comes back in `unclear` with its choices, and a product the shop does not have becomes a line without a price.
"""

from __future__ import annotations

import difflib
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from bi_engine.hinglish_lexicon import join_digit_groups, normalize_devanagari_text, normalize_indian_numbers_and_units
from bi_engine.spoken import is_hindi, same_goods, sounds_same, spoken_numbers

_MEASURES: Dict[str, Tuple[str, float]] = {
    **{u: ("g", 1000.0) for u in ("kg", "kgs", "kilo", "kilos", "kilogram")},
    **{u: ("g", 1.0) for u in ("g", "gm", "gms", "gram", "grams")},
    "quintal": ("g", 100000.0),
    **{u: ("ml", 1000.0) for u in ("l", "ltr", "ltrs", "liter", "litre", "liters", "litres")},
    "ml": ("ml", 1.0),
    **{u: ("pc", 12.0) for u in ("dozen", "dozens", "darjan")},
}
_PACKS = "packets|packet|pack|pkt|pieces|piece|pcs|pc|bottles|bottle|boxes|box|bags|bag|nos"
_SIZE_RE = re.compile(rf"(\d+(?:\.\d+)?)\s*({'|'.join(sorted(_MEASURES, key=len, reverse=True))})\b")
_NUM = r"\d+(?:\.\d+)?"
_START_NUMBER = {"ek": "1", "do": "2", "teen": "3", "char": "4", "chaar": "4", "paanch": "5", "panch": "5", "chhe": "6",
                 "saat": "7", "aath": "8", "nau": "9", "das": "10", "one": "1", "two": "2", "three": "3", "four": "4",
                 "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10", "a": "1", "an": "1"}
_COMMAND_RE = re.compile(
    r"\b(?:(?:ka|ke|ki)\s+(?=bill\b)|(?:naya|new)\s+(?=bill\b)|(?:make|create|prepare|start)\s+(?:a\s+)?(?:new\s+)?bill(?:\s+(?:for|with|of))?"
    r"|(?:in|into|to|on)\s+(?:(?:the|this|my)\s+)?(?:bill|cart)|(?:bill|cart|parchi)\s+(?:mein|me|main|par|pe)|bill"
    r"|add|put|jodo|(?:jod|daal|dal|likh|chadha|bana|rakh)\s+(?:do|dena|lo|dijiye)|(?:de\s+(?:do|dena|dijiye))|jodiye|daaliye|jod|daalo|daal|dalo|likho|likhiye|likh|chadhao|rakho|banao|banaiye|bana"
    r"|kar\s+do|karo|ke\s+liye|please|ji|also|too|bhi|aur\s+ek\s+baar|cash|upi|udhaar|mein)\b"
)
_NOISE = {"ka", "ke", "ki", "ko", "se", "the", "of", "wala", "wali", "wale", "for", "a", "an", "bhi", "hai", "more", "aur"}


def _tokens(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+|[\u0900-\u097f]+", str(text).lower())


def sizes_of(text: str) -> Set[Tuple[str, float]]:
    """'500 ml', 'aadha litre' and '0.5 L' are the same size."""
    s = normalize_indian_numbers_and_units(str(text).lower().replace("half ", "aadha "))
    return {(_MEASURES[u][0], float(n) * _MEASURES[u][1]) for n, u in _SIZE_RE.findall(s)}


def words_of(text: str) -> List[str]:
    s = normalize_indian_numbers_and_units(str(text).lower().replace("half ", "aadha "))
    s = re.sub(rf"\b(?:{_PACKS})\b", " ", _SIZE_RE.sub(" ", s))
    return [t for t in _tokens(s) if t not in _NOISE]


def match_products(said: str, catalog: Dict[str, Dict[str, Any]], aliases: Dict[str, str]) -> Tuple[List[str], bool]:
    """Names in the shop that `said` can mean, and whether that is sure enough to use without asking."""
    words, sizes = words_of(said), sizes_of(said)
    if not words and not sizes:
        return [], False
    plain = " ".join(_tokens(said))
    exact = [n for n in catalog if " ".join(_tokens(n)) == plain]
    if len(exact) == 1:
        return exact, True

    # Everyday words that point at the same product are the same word: soap and sabun, milk and doodh.
    same = {
        w: {k for k, v in aliases.items() if w in aliases and v == aliases[w]} | set(same_goods(w))
        for w in words if w in aliases or same_goods(w)
    }
    if len(words) == 1 and words[0] in same and not sizes:
        named = [n for n in catalog if " ".join(_tokens(n)) in same[words[0]]]
        if len(named) == 1:
            return named, True

    def has(word: str, tokens: Set[str]) -> bool:
        if word in tokens or (len(word) > 3 and word.endswith("s") and word[:-1] in tokens):
            return True
        if len(word) >= 4 and any(t.startswith(word) for t in tokens):
            return True
        # लक्स and Lux are one word in two scripts, not two similar names.
        if any(is_hindi(word) != is_hindi(t) and sounds_same(word, t) for t in tokens):
            return True
        group = same.get(word)
        return bool(group) and (bool(group & tokens) or (word in aliases and set(_tokens(aliases[word])) <= tokens))

    found = []
    for name in catalog:
        tokens = set(_tokens(name))
        if all(has(w, tokens) for w in words) and sizes <= sizes_of(name):
            found.append(name)
    if found:
        return found, len(found) == 1
    # A near miss is only ever a suggestion.
    close = [
        n for n in catalog
        if words and all(difflib.get_close_matches(w, _tokens(n), n=1, cutoff=0.75) for w in words) and sizes <= sizes_of(n)
    ]
    return close, False


def _split_quantity(seg: str) -> Tuple[Optional[float], Optional[Tuple[str, float]], str]:
    """Quantity, its measure if one was said, and what is left as the item name."""
    seg = re.sub(r"^(dozen|darjan)\b", r"1 \1", seg)
    first = seg.split(" ", 1)
    if len(first) == 2 and first[0] in _START_NUMBER:
        seg = f"{_START_NUMBER[first[0]]} {first[1]}"
    unit = "|".join(sorted(_MEASURES, key=len, reverse=True))
    # "Ek litre wala Amul doodh", "Amul doodh 1 litre wala": the size picks the pack; it is not how many.
    m = re.match(rf"^(?:({_NUM})(?![\d.])\s*(?:(?:{_PACKS})\s+)?)?((?<![\d.]){_NUM}\s*(?:{unit}))\s+(?:wala|wali|wale)\b\s*(.*)$", seg)
    if m and m.group(3):
        count, _measure, rest = _split_quantity(m.group(3)) if not m.group(1) else (None, None, m.group(3))
        return float(m.group(1) or count or 1), None, f"{rest} {m.group(2)}"
    m = re.match(rf"^(.+?)\s+((?<![\d.]){_NUM}\s*(?:{unit}))\s+(?:wala|wali|wale)$", seg)
    if m:
        count, _measure, rest = _split_quantity(m.group(1))
        return (count or 1.0), None, f"{rest} {m.group(2)}"
    for pattern in (
        rf"\b({_NUM})\s*(?:{_PACKS})\b()",  # 2 packet doodh, aadha litre doodh 2 packet
        rf"^({_NUM})\s*(?:(?:{_PACKS})\b|({unit})\b)?\s*(?=\S|$)",  # 2 kilo chini, 2 dettol
        rf"\b({_NUM})()(?!\s*(?:{unit})\b)(?![\d.])",  # maggi 2
        rf"\b({_NUM})\s*({unit})\b",  # chini 2 kilo
    ):
        m = re.search(pattern, seg)
        if m:
            rest = f"{seg[:m.start()]} {seg[m.end():]}".strip()
            return float(m.group(1)), _MEASURES.get(m.group(2) or ""), rest
    return None, None, seg


def _measured(amount: float, measure: Optional[Tuple[str, float]], name: str, unit: str) -> Optional[float]:
    """'500 gram' of something sold by the kg is 0.5; of a 250 g packet it is 2; of a plain packet it is unknown."""
    if measure is None:
        return amount
    kind, scale = measure
    if kind == "pc" and unit.strip().lower() not in _MEASURES:
        return amount * scale  # a dozen eggs is 12 pieces, a dozen Maggi is 12 packets
    sold = _MEASURES.get(unit.strip().lower())
    if sold:
        return round(amount * scale / sold[1], 3) if sold[0] == kind else None
    pack = next((size for k, size in sizes_of(name) if k == kind), None)
    if pack:
        count = amount * scale / pack
        return float(round(count)) if abs(count - round(count)) < 1e-9 else None
    return amount if scale >= 1000 else None


def make_line(name: str, meta: Dict[str, Any], quantity: float) -> Dict[str, Any]:
    return {
        "product_id": meta.get("id"), "product_name": name, "quantity": quantity, "unit_price": meta.get("price", 0.0),
        "mrp": meta.get("mrp"), "gst_rate": meta.get("gst", 0.0), "discount_pct": 0.0, "available_stock": meta.get("stock"),
    }


def fill_line(name: str, meta: Dict[str, Any], want: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The bill line for one known product, or None when the spoken quantity does not fit how it is sold."""
    unit, price = str(meta.get("unit") or ""), float(meta.get("price") or 0)
    if want.get("rupees"):
        if price <= 0:
            return None
        count = want["rupees"] / price
        if unit.strip().lower() in _MEASURES:
            return make_line(name, meta, round(count, 3))
        return make_line(name, meta, float(round(count))) if abs(count - round(count)) < 1e-9 else None
    quantity = _measured(want["quantity"], want.get("measure"), name, unit)
    return make_line(name, meta, quantity) if quantity and quantity > 0 else None


def parse_bill_text(text: str, catalog: Dict[str, Dict[str, Any]], aliases: Dict[str, str]) -> Dict[str, Any]:
    q = join_digit_groups(normalize_devanagari_text(text)).lower()
    q = spoken_numbers(re.sub(r"[!?।]+", " ", q))
    customer = "Walk-in Customer"
    who = re.search(r"\bbill\s+for\s+([a-z][a-z\s]*?)(?=\s+\d|\s*$)", q) or re.match(r"^\s*([^\d,]+?)\s+(?:ji\s+)?(?:ke\s+liye|ko)\b", q)
    if who and not re.search(r"\b(?:bill|add|make|create|jodo|daalo)\b", who.group(1)) and not any(
        w in aliases or match_products(w, catalog, aliases)[1] for w in words_of(who.group(1))
    ):
        customer = re.sub(r"\bji\b", "", who.group(1)).strip().title() or customer
        q = f"{q[:who.start(1)]} {q[who.end(1):]}"

    items: List[Dict[str, Any]] = []
    unclear: List[Dict[str, Any]] = []
    for seg in re.split(r",|&|\+|\band\b|\baur\b", q):
        # Drop the command first: in "do milk ke packet jod do" only the first "do" is a number.
        seg = re.sub(r"\s+", " ", _COMMAND_RE.sub(" ", seg)).strip(" .")
        seg = normalize_indian_numbers_and_units(seg.replace("half ", "aadha ")).lower()
        if not seg:
            continue
        want: Dict[str, Any]
        money = re.search(rf"(?:(?:rs\.?|₹|inr)\s*({_NUM})|({_NUM})\s*(?:rupaye|rupay|rupees|rs|inr))\s+(?:ka|ke|ki|of|worth\s+of)\s+(.+)$", seg)
        price_first = None if money else re.match(rf"^({_NUM})\s+(?:ka|ke|ki)\s+(.+)$", seg)  # "200 ka chawal" is a price
        money = money or price_first
        if price_first:
            want, said = {"rupees": float(price_first.group(1))}, price_first.group(2).strip()
        elif money:
            want, said = {"rupees": float(money.group(1) or money.group(2))}, money.group(3).strip()
        else:
            quantity, measure, said = _split_quantity(seg)
            want = {"quantity": quantity if quantity is not None else 1.0, "measure": measure}
            if quantity is None and not match_products(said, catalog, aliases)[0]:
                continue  # just talk, not an item
        if not words_of(said):
            continue
        names, sure = match_products(said, catalog, aliases)
        label = " ".join(words_of(said)).title()
        if not names:
            loose = {"quantity": 1.0, "price": want["rupees"]} if money else {"quantity": want["quantity"], "price": 0.0}
            items.append(make_line(label, {"price": loose["price"]}, loose["quantity"]))
            continue
        line = fill_line(names[0], catalog[names[0]], want) if sure else None
        if line:
            items.append(line)
        else:
            unclear.append({"said": label, "want": want, "at": len(items), "names": names[:5], "why": "quantity" if sure else "product"})
    mode = next((m for m in ("udhaar", "upi", "cash") if re.search(rf"\b{m}\b", q)), None)
    return {"customer_name": customer, "payment_mode": mode, "items": items, "unclear": unclear}
