"""Turn a spoken or typed order into this shop's products, or say exactly what is unclear.

Nothing here picks between two products, changes a price or guesses a brand. A line that could mean more than one
product comes back in `unclear` with its choices, and a product the shop does not have becomes a line without a price.
A quantity is used only when the words give exactly one. "2 packet" of loose sugar, or "5 nahi", is asked about.
"""

from __future__ import annotations

import difflib
import re
from functools import lru_cache
from typing import Any, Dict, FrozenSet, List, Optional, Set, Tuple

from bi_engine.hinglish_lexicon import (
    devanagari_word_replacer, join_digit_groups, normalize_devanagari_text, normalize_indian_numbers_and_units,
)
from bi_engine.spoken import SMALL, goods_phrase, is_hindi, misspelt_goods, same_goods, sounds_same, spoken_numbers

_MEASURES: Dict[str, Tuple[str, float]] = {
    **{u: ("g", 1000.0) for u in ("kg", "kgs", "kilo", "kilos", "kilogram")},
    **{u: ("g", 1.0) for u in ("g", "gm", "gms", "gram", "grams")},
    "quintal": ("g", 100000.0),
    **{u: ("ml", 1000.0) for u in ("l", "ltr", "ltrs", "liter", "litre", "liters", "litres")},
    "ml": ("ml", 1.0),
    **{u: ("pc", 12.0) for u in ("dozen", "dozens", "darjan")},
}
_PIECES = "pieces|piece|pcs|pc|nos"
_PACKS = ("packets|packet|packs|pack|pkts|pkt|pieces|piece|pcs|pc|bottles|bottle|boxes|box|bags|bag|nos|bunches|bunch|gaddi|guchha|dibbi|dibba|dibbe"
          "|pouches|pouch|bori|loaves|loaf|bars|bar")
_ONE_PIECE, _ONE_PACK, _TRAY = ("pc", 1.0), ("pack", 1.0), ("tray", 30.0)
_UNIT = "|".join(sorted(_MEASURES, key=len, reverse=True))
_SIZE_RE = re.compile(rf"(\d+(?:\.\d+)?)\s*({'|'.join(sorted(_MEASURES, key=len, reverse=True))})\b")
_NUM = r"\d+(?:\.\d+)?"
_RUPEES = r"rupaye|rupay|rupees|rupee|rupaiya|rs|inr"
# "saath" is 60 and also "with", so it is only a number before a unit.
_START_NUMBER = {**{w: str(n) for w, n in SMALL.items() if w != "saath"}, "a": "1", "an": "1"}
_COMMAND_RE = re.compile(
    r"\b(?:(?:ka|ke|ki)\s+(?=bill\b)|(?:naya|new)\s+(?=bill\b)|(?:make|create|prepare|start)\s+(?:a\s+)?(?:new\s+)?bill(?:\s+(?:for|with|of))?"
    r"|(?:in|into|to|on)\s+(?:(?:the|this|my)\s+)?(?:bill|cart)|(?:bill|cart|parchi)\s+(?:mein|me|main|par|pe)|bill"
    r"|add|put|jodo|(?:jod|daal|dal|likh|chadha|bana|rakh)\s+(?:do|dena|lo|dijiye)|(?:de\s+(?:do|dena|dijiye))|jodiye|daaliye|jod|daalo|daal|dalo|likho|likhiye|likh|chadhao|rakho|banao|banaiye|bana"
    r"|kar\s+do|karo|ke\s+liye|please|ji|also|too|bhi|aur\s+ek\s+baar|cash|upi|udhaar|mein)\b"
)
_NOISE = {"ka", "ke", "ki", "ko", "se", "the", "of", "wala", "wali", "wale", "for", "a", "an", "bhi", "hai", "more", "aur"}



# ── Talk around an order ──────────────────────────────────────────────
_HINDI_WORDS = devanagari_word_replacer({
    "भैया": "bhaiya", "भईया": "bhaiya", "भैयाजी": "bhaiya", "भाई": "bhai", "अंकल": "uncle", "आंटी": "aunty", "सर": "sir", "महोदय": "sir", "जनाब": "janab",
    "दादा": "dada", "दीदी": "didi", "सेठ": "seth", "नमस्ते": "namaste", "नमस्कार": "namaste", "हेलो": "hello", "हैलो": "hello", "हाय": "hello",
    "धन्यवाद": "thanks", "शुक्रिया": "thanks", "प्लीज": "please", "कृपया": "please", "चाहिये": "chahiye", "चाहिएं": "chahiye", "तुरंत": "turant", "जल्दी से": "jaldi",
    "शाम": "shaam", "सुबह": "subah", "दोपहर": "dopahar", "रात": "raat", "तक": "tak", "थोड़ा": "thoda", "थोड़ी": "thoda", "थोड़े": "thoda", "घर": "ghar",
    "भेज दो": "bhej do", "भेज देना": "bhej do", "भेज दीजिए": "bhej do", "भेज दें": "bhej do", "भेजना": "bhejna", "भेजो": "bhejo", "भेज दीजिएगा": "bhej do",
    "भिजवा दो": "bhej do", "भिजवा देना": "bhej do", "भिजवा दें": "bhej do", "पहुंचा दो": "bhej do", "पहुंचा देना": "bhej do", "पहुंचा दें": "bhej do", "साथ ही": "aur", "साथ में": "aur", "दे दो": "de do", "दे देना": "de do", "दे दीजिए": "de do",
    "पीस": "piece", "टुकड़ा": "piece", "टुकड़े": "piece", "पीसी": "pc", "डिब्बी": "dibbi", "डिब्बा": "dibba", "डिब्बे": "dibbe", "बोतल": "bottle", "बोतलें": "bottle",
    "गड्डी": "gaddi", "पैकेज": "packet", "पैक": "pack", "ट्रे": "tray", "पाउच": "pouch", "मिलीलीटर": "ml", "किग्रा": "kg", "केजी": "kg",
    "पत्ती": "patti", "गेहूं": "gehu", "देसी": "desi", "पाउडर": "powder", "बर्तन": "bartan", "धोने": "dhone", "नहाने": "nahane", "वॉशिंग": "washing", "डिटर्जेंट": "detergent",
    "टूथपेस्ट": "toothpaste", "पेस्ट": "paste", "लाल": "lal", "मिर्च": "mirch", "सरसों": "sarson",
    "क्षमा करें": "sorry", "क्षमा कीजिए": "sorry", "माफ करना": "sorry", "माफ कीजिए": "sorry", "माफ करें": "sorry", "सॉरी": "sorry", "केवल": "sirf", "ही": "hi", "पिछली": "pichli", "बार": "baar", "गलती": "galti", "पिछला": "pichla",
    "ग्रा": "gram", "अन्ना": "anna", "व": "aur", "कुछ": "kuch", "डबल रोटी": "bread", "मैं": "main", "हूँ": "hoon", "हूं": "hoon", "दूंगा": "dunga", "दूंगी": "dunga", "लूंगा": "le lunga", "लूंगी": "le lunga",
})
# Never a product by themselves. A shop that sells "Uncle Chipps" or "Good Day" keeps those words: see `_quiet`.
_POLITE_WORDS = frozenset("""bhaiya bhaiyya bhaiyaa bhaiyaji bhai bhaisahab bhaiji uncle aunty auntie sir madam maam didi dada anna boss seth sethji janab brother
hello hi hey helo namaste namaskar pranam thanks thankyou dhanyawad shukriya please pls plz plss kindly chahiye chahie chaiye chahye send deliver delivery need
want jaldi urgent urgently turant quickly fatafat aaj kal today tomorrow subah shaam sham dopahar raat morning evening afternoon tonight tak thoda thodi thode
zara jara some bas ok okay haan ghar home bhejna bhejo bhejiye bhijwana bhijwao bhejwa dena dijiye dijiyega kardo dedo bhejdo i we ill ll will would like
take get give me us my to need just can you could mujhe mujhko hume hamein humko lena leni lene chahta chahti hoon hun hu it at by needs from this is and also saath come coming collect pick up main sirf only keep aside
i'll i'd i'm kuch koi sa si laiye laao lao asap par pe khate khaate paytm gpay phonepe upi scanner online payment dunga dungi denge karunga karungi khud""".split())
_POLITE_PHRASE_RE = re.compile(
    r"\b(?:(?:bhej|bhijwa|bhijva|pahucha|pahuncha|pack\s+kar(?:ke)?|send\s+kar|deliver\s+kar|rakh|nikal|bhej\s+hi)\s+(?:do|de|dena|dijiye|dijiyega|den|dein|kar\s+do)"
    r"|ghar\s+(?:pe|par|ko|tak)|(?:shaam|sham|subah|dopahar|raat)\s+(?:ko|tak)|(?:aaj|kal)\s+(?:shaam|sham|subah|dopahar|raat)(?:\s+(?:ko|tak))?"
    r"|le\s+aa(?:ta|ti|na|o)(?:\s+hoon)?|(?:baad|mahine\s+ke\s+(?:end|aakhir))\s+(?:mein\s+|me\s+)?(?:de\s+)?(?:dunga|dungi|denge)|khud\s+(?:lene\s+)?(?:aaunga|aaungi|aayenge)(?:\s+lene)?|(?:nikal|pack)\s+(?:ke|kar|karke)\s+rakh(?:na|o)?|aa\s+rah[aei]\s+(?:hu|hun|hoon)|(?:kar|de)\s+(?:do|dena|dijiye|den|dein)|thank\s+you|good\s+(?:morning|evening|afternoon)|as\s+soon\s+as\s+possible"
    r"|(?:aa(?:ke|kar)?\s+)?(?:kar\s+)?(?:le|utha)\s+(?:lunga|lungi|loonga|loongi|jaunga|jaungi|jaenge|jayenge))\b"
)
# Numbers that are not goods: phone, address, an old order, the time of day. What is taken out is reported in `skipped`.
_OTHER_NUMBERS_RE = re.compile(
    r"(?:\b(?:mera\s+|my\s+)?(?:number|nambar|mobile|phone|contact)\s*(?:no\.?|number)?\s*(?:is|hai|:)?\s*)?(?<!\d)\+?\d{10,12}(?!\d)(?:\s+(?:hai|pe|par|call))*"
    r"|\b(?:pichhl[iea]|pichl[iea]|purana)\s+hisa+b\b[^,]*|\b\d+\s+(?:rupaye\s+)?hai\s+na?\b[^,]*"
    r"|(?<![\w-])[a-z]-\s?\d{3,4}\b|\b(?:flat|gate|room|house|makan|gali|sector|wing|floor)\s*(?:no\.?|number|nambar)?\s*[-#:]?\s*(?:[a-z]\s?-?\s?)?\d+[a-z]?\b(?:\s+(?:mein|me|se|par|pe))?"
    r"|\b(?:pichhl[iea]|pichl[iea]|last)\s+(?:baar|bar|time|week|hafte|mahine|month)\b[^,]*?\b(?:liya|liye|li|diya|diye|mangaya|mangwaya|took|bought|ordered)\b(?:\s+(?:tha|thi|the))?"
    r"|\b\d+\s+(?:ka\s+note|baje|log)\b[^,]*"
)
_WRONG = r"(?:nahi+n?|nahee|nai|sorry|oops|galti(?:\s+se)?|galat|(?:written\s+)?by\s+mistake|mistake|i\s+mean|matlab|balki|actually|make\s+(?:it|that))"
_BETWEEN = r"(?:arre|arey|are|no|bhaiya|bhai|ji|se|hi|ho\s+gaya|likh\s+diya|it|that|to|is|was|bas|please|sirf|only|kar\s+do|karo)"


@lru_cache(maxsize=30000)  # every product name is read again for every line of an order
def _name_words(name: str) -> FrozenSet[str]:
    return frozenset(_tokens(name))


def _tokens(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+|[\u0900-\u097f]+", str(text).lower())


@lru_cache(maxsize=30000)
def sizes_of(text: str) -> FrozenSet[Tuple[str, float]]:
    """'500 ml', 'aadha litre' and '0.5 L' are the same size."""
    s = normalize_indian_numbers_and_units(str(text).lower().replace("half ", "aadha "))
    return frozenset((_MEASURES[u][0], float(n) * _MEASURES[u][1]) for n, u in _SIZE_RE.findall(s))


def words_of(text: str) -> List[str]:
    s = normalize_indian_numbers_and_units(str(text).lower().replace("half ", "aadha "))
    s = re.sub(rf"\b(?:{_PACKS})\b", " ", _SIZE_RE.sub(" ", s))
    return [t for t in _tokens(s) if t not in _NOISE]


def match_products(
    said: str, catalog: Dict[str, Dict[str, Any]], aliases: Dict[str, str], near: Optional[Dict[str, FrozenSet[str]]] = None, guess: bool = True,
) -> Tuple[List[str], bool]:
    """
    Names in the shop that `said` can mean, and whether that is sure enough to use without asking.
    `near` keeps the spelling comparisons between calls for one shop. Without `guess`, near misses are not looked for.
    """
    words, sizes = words_of(said), sizes_of(said)
    if not words and not sizes:
        return [], False
    plain = " ".join(_tokens(said))
    own = frozenset(plain.split())
    exact = [n for n in catalog if _name_words(n) == own and " ".join(_tokens(n)) == plain]
    if len(exact) == 1:
        return exact, True

    # Everyday words that point at the same product are the same word: soap and sabun, milk and doodh.
    same = {
        w: {k for k, v in aliases.items() if w in aliases and v == aliases[w]} | set(same_goods(w))
        for w in words if w in aliases or same_goods(w)
    }
    if len(words) == 1 and words[0] in same and not sizes:
        named = [n for n in catalog if len(_name_words(n)) <= 2 and " ".join(_tokens(n)) in same[words[0]]]
        if len(named) == 1:
            return named, True

    def has(word: str, tokens: FrozenSet[str]) -> bool:
        if word in tokens or (len(word) > 3 and word.endswith("s") and word[:-1] in tokens):
            return True
        if len(word) >= 4 and any(t.startswith(word) for t in tokens):
            return True
        # लक्स and Lux are one word in two scripts, not two similar names.
        if any(not (word.isascii() and t.isascii()) and is_hindi(word) != is_hindi(t) and sounds_same(word, t) for t in tokens):
            return True
        group = same.get(word)
        return bool(group) and (bool(group & tokens) or (word in aliases and set(_tokens(aliases[word])) <= tokens))

    found = []
    for name in catalog:
        tokens = _name_words(name)
        if all(has(w, tokens) for w in words) and sizes <= sizes_of(name):
            found.append(name)
    if found:
        return found, len(found) == 1
    # A near miss is only ever a suggestion.
    if not words or not guess:
        return [], False
    near = {} if near is None else near
    every = [w for w in words if w not in near]
    if every:
        shop_words = sorted({t for name in catalog for t in _name_words(name)})
        for w in every:
            near[w] = frozenset(difflib.get_close_matches(w, shop_words, n=len(shop_words) or 1, cutoff=0.75))
    close = [n for n in catalog if all(near[w] & _name_words(n) for w in words) and sizes <= sizes_of(n)]
    return close, False


def _split_quantity(seg: str) -> Tuple[Optional[float], Optional[Tuple[str, float]], str]:
    """Quantity, its measure if one was said, and what is left as the item name."""
    seg = re.sub(r"^(dozen|darjan|tray)\b", r"1 \1", seg)
    said = seg.split(" ")
    if len(said) > 1 and said[0] in _START_NUMBER:
        said[0] = _START_NUMBER[said[0]]
    elif len(said) > 1 and said[-1] in _START_NUMBER and said[-1] not in ("do", "a", "an"):  # "kele do" can be "give bananas"
        said[-1] = _START_NUMBER[said[-1]]
    seg = " ".join(said)
    # "1 kilo 500 gram besan" is one and a half kilos, not one kilo of something else.
    m = re.search(rf"(?<![\d.])({_NUM})\s*({_UNIT})\s+({_NUM})\s*({_UNIT})\b(?!\s*(?:wal[aie]|{_PACKS})\b)", seg)
    if m:
        (kind, big), (kind2, small) = _MEASURES[m.group(2)], _MEASURES[m.group(4)]
        if seg[:m.start()].strip() and seg[m.end():].strip():  # one amount for either name, or one for each
            return 0.0, None, f"{seg[:m.start()]} {seg[m.end():]}"
        if kind == kind2 and float(m.group(3)) * small < big:
            total = round(float(m.group(1)) + float(m.group(3)) * small / big, 4)
            seg = f"{seg[:m.start()]}{total:g} {m.group(2)}{seg[m.end():]}"
    # "Ek litre wala Amul doodh", "Amul doodh 1 litre wala": the size picks the pack; it is not how many.
    m = re.search(rf"(?:(?<![\d.])({_NUM})\s*(?:(?:{_PACKS})\s+)?)?((?<![\d.]){_NUM}\s*(?:{_UNIT}))\s+(?:wala|wali|wale)\b", seg)
    if m:
        rest = f"{seg[:m.start()]} {seg[m.end():]}".strip()
        if words_of(rest):
            count, measure, rest = (float(m.group(1)), _ONE_PACK, rest) if m.group(1) else _split_quantity(rest)
            return count, measure or _ONE_PACK, f"{rest} {m.group(2)}"
    m = re.match(rf"^((?<![\d.]){_NUM}\s*(?:{_UNIT}))\s+(\D+?)\s+({_NUM})$", seg)
    if m:  # "2 litre cold drink 3"
        return float(m.group(3)), None, f"{m.group(2)} {m.group(1)}"
    for pattern in (
        rf"\b({_NUM})\s*({_PACKS}|tray)\b",  # 2 packet doodh, aadha litre doodh 2 packet
        rf"^({_NUM})\s*(?:({_UNIT})\b)?\s*(?=\S|$)",  # 2 kilo chini, 2 dettol
        rf"\b({_NUM})()(?!\s*(?:{_UNIT})\b)(?![\d.])",  # maggi 2
        rf"\b({_NUM})\s*({_UNIT})\b",  # chini 2 kilo
    ):
        m = re.search(pattern, seg)
        if m:
            unit = m.group(2) or ""
            measure = _TRAY if unit == "tray" else _MEASURES.get(unit) or (
                _ONE_PIECE if unit in _PIECES.split("|") else _ONE_PACK if unit else None)
            return float(m.group(1)), measure, f"{seg[:m.start()]} {seg[m.end():]}".strip()
    return None, None, seg


def _measured(amount: float, measure: Optional[Tuple[str, float]], name: str, unit: str) -> Optional[float]:
    """'500 gram' of something sold by the kg is 0.5; of a 250 g packet it is 2; of a plain packet it is unknown."""
    if measure is None:
        return amount
    kind, scale = measure
    unit = unit.strip().lower()
    sold = _MEASURES.get(unit)
    if kind == "tray":  # only eggs have a usual tray
        if unit == "tray":
            return amount
        if "egg" not in {g for w in _tokens(name) for g in same_goods(w)}:
            return None
        kind = "pc"
    if kind == "pack":  # "2 packet" of loose sugar does not say how much
        return None if sold else amount
    if kind == "pc" and not sold:
        return amount * scale  # a dozen eggs is 12 pieces, a dozen Maggi is 12 packets
    if sold:
        return round(amount * scale / sold[1], 3) if sold[0] == kind else None
    pack = next((size for k, size in sizes_of(name) if k == kind), None)
    if pack:
        count = amount * scale / pack
        return float(round(count)) if abs(count - round(count)) < 1e-9 else None
    return None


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


class _Shop:
    """This shop's words: finds products for what was said, and remembers the answer while one order is read."""

    def __init__(self, catalog: Dict[str, Dict[str, Any]], aliases: Dict[str, str]) -> None:
        self.catalog, self.aliases = catalog, aliases
        self.words: Set[str] = {t for name in catalog for t in _name_words(name)}
        self._seen: Dict[str, Tuple[List[str], bool]] = {}
        self._near: Dict[str, FrozenSet[str]] = {}
        # "Head and Shoulders" is one product, not two.
        self._joined = [re.compile(rf"\b{re.escape(a)}\s*(?:and|aur|&|\+|n|plus)\s*{re.escape(b)}\b") for name in catalog
                        for a, b in re.findall(r"([a-z0-9]+)\s*(?:\band\b|\baur\b|&|\+|\bn\b|\bplus\b)\s*(?=([a-z0-9]+))", name.lower())]

    def match(self, said: str) -> Tuple[List[str], bool]:
        if said not in self._seen:
            names, sure = match_products(said, self.catalog, self.aliases, self._near)
            plain = goods_phrase(said)
            if not sure and plain != said:
                by_phrase = match_products(plain, self.catalog, self.aliases, self._near)
                names, sure = by_phrase if by_phrase[1] or not names else (names, sure)
            self._seen[said] = names, sure
        return self._seen[said]

    def keep_names(self, text: str) -> str:
        for pair in self._joined:
            text = pair.sub(lambda m: re.sub(r"\s*(?:\band\b|\baur\b|&|\+|\bn\b|\bplus\b)\s*", " ", m.group(0), count=1), text)
        return text

    def quiet(self, text: str) -> str:
        """`text` without greetings, politeness and delivery talk, unless the word is in the name of something sold here."""
        text = _POLITE_PHRASE_RE.sub(" ", text)
        return " ".join(w for w in text.split() if w.strip(".'") not in _POLITE_WORDS or w in self.words)

    def find(self, said: str, want: Dict[str, Any]) -> Tuple[List[str], bool, Dict[str, Any]]:
        """Products for one line. "2 packet 500 gram" of something sold loose by the kg is 1 kg."""
        names, sure = self.match(said)
        if not names:  # "uncle 2 good day" in a shop that also sells Uncle Chipps
            plain = " ".join(w for w in said.split() if w not in _POLITE_WORDS)
            names, sure = self.match(plain) if plain not in ("", said) else (names, sure)
        sizes = sizes_of(said)
        if names or len(sizes) != 1 or want.get("rupees"):
            return names, sure, want
        names, sure = self.match(" ".join(words_of(said)))
        if not names or any(sizes_of(n) for n in names):  # sold in other sizes than the one asked for
            return [], False, want
        if want["measure"] not in (_ONE_PACK, _ONE_PIECE):  # "2 kilo 3 kilo": two amounts, and no way to tell which
            return names, sure, _UNKNOWN
        kind, size = next(iter(sizes))
        return names, sure, {"quantity": want["quantity"] * size, "measure": (kind, 1.0)}

    def suggest(self, said: str) -> List[str]:
        """Something to ask about when nothing matches: a spelling slip, or a known product with an unknown word beside it."""
        words = words_of(goods_phrase(said))
        fixed = [w if w in self.words or same_goods(w) else misspelt_goods(w) or w for w in words]
        if fixed != words:
            names = self.match(" ".join(fixed))[0]
            if names:
                return names
        alone = {w: match_products(w, self.catalog, self.aliases, guess=False) for w in fixed}
        known = [w for w in fixed if alone[w][1] or (alone[w][0] and same_goods(w))]
        names = self.match(" ".join(known))[0] if known and len(known) < len(words) else []
        return names if len(names) <= 3 else []

    def items_in(self, seg: str) -> List[str]:
        """'2 kilo chini 1 kilo besan' as two items. Cut only where the quantities and the names strictly take turns."""
        one = rf"(?<![\w.]){_NUM}(?:\s*(?:{_UNIT}|{_PACKS}|tray)\b)?(?:\s+(?:wala|wali|wale)\b)?(?![\w.])"
        spans = [m.span() for m in re.finditer(rf"{one}(?:\s*{one})*", seg)]
        if len(spans) == 1:
            inside = [m.span() for m in re.finditer(one, seg)]
            if len(inside) == 2 and seg[:inside[0][0]].strip() and seg[inside[1][1]:].strip():  # aata 1 kilo 500 gram besan
                halves = [seg[:inside[0][1]].strip(), seg[inside[1][0]:].strip()]
                return halves if self._all_known(halves) else [seg]
            return [seg]
        if not spans or self._all_known([seg]):
            return [seg]
        first, last = not seg[:spans[0][0]].strip(), not seg[spans[-1][1]:].strip()
        if first == last:
            return [seg]
        cuts = [0, *([a for a, _ in spans[1:]] if first else [b for _, b in spans[:-1]]), len(seg)]
        pieces = [seg[a:b].strip() for a, b in zip(cuts, cuts[1:])]
        units = all(re.search(r"[a-z]", seg[a:b]) for a, b in spans)
        return pieces if self._all_known(pieces) or (units and any(self._all_known([p]) for p in pieces)) else [seg]

    def _all_known(self, pieces: List[str]) -> bool:
        found = []
        for piece in pieces:
            count, measure, said = _split_quantity(piece)
            names, sure, _want = self.find(said, {"quantity": count or 1.0, "measure": measure})
            if not sure:
                return False
            found += names
        return len(set(found)) == len(pieces)


_UNKNOWN: Dict[str, Any] = {"quantity": 0.0, "measure": None}  # asks for the quantity: nothing is sold in zeros


def _tidy(text: str) -> str:
    """One line in roman letters, numbers as digits, and "3 kilo, nahi 2 kilo" as 2 kilo."""
    q = re.sub(r"(?m)^\s*\d{1,2}[.)]\s+", "", str(text))  # a numbered list
    q = re.sub(r"[\n\r;।]+", " , ", re.sub("[‘’`]", "'", q))
    for sign, half in (("½", "0.5"), ("¼", "0.25"), ("¾", "0.75"), ("1/2", "0.5"), ("1/4", "0.25"), ("3/4", "0.75")):
        q = re.sub(rf"(?<!\d)(\d+)\s+{re.escape(sign)}(?!\d)", lambda m, h=half: f"{float(m.group(1)) + float(h):g}", q)
        q = re.sub(rf"(?<!\d){re.escape(sign)}(?!\d)", f" {half} ", q)
    q = re.sub(r"(\d)\s*(?:मिली|एमएल)(?![\u0900-\u097f])", r"\1 ml", q)
    q = join_digit_groups(normalize_devanagari_text(_HINDI_WORDS(q))).lower()
    q = re.sub(r"\b(rs|no)\.\s*", r"\1 ", re.sub(r"[()\[\]\"“”]", " ", re.sub(r"[!?]+", " , ", q)))
    q = re.sub(r"\b(aadh[aei]|adha|paav|pav|pao|half|ek|do|teen|char|paanch)\s+\1\b", r"\1", q)  # "aadha aadha litre wale": each of them
    q = re.sub(r"\b(ek|1|do|2|teen|3)\s+(?:paav|pao)\b(?:\s+kilo\b)?", lambda m: {"e": "0.25", "1": "0.25", "d": "0.5", "2": "0.5"}.get(m[1][0], "0.75") + " kilo", q)
    q = re.sub(r"(?<=\d)-(?=[a-z])", " ", q)  # 2-litre
    q = spoken_numbers(q)
    q = re.sub(rf"(?<![\d.])({_NUM})\s*[x×*]\s*({_NUM}\s*(?:{_UNIT})\b)", r"\1 packet \2", q)
    q = re.sub(rf"\s*(?:[x×*]|\btimes)\s*({_NUM})\b(?:\s*(?:{_PACKS})\b)?(?!\s*(?:{_UNIT})\b)", r" \1 packet", q)
    one = rf"(?<![\d.])({_NUM})(?:\s*({_UNIT}|{_PACKS})\b)?"
    q = re.sub(rf"{one}[\s,]+not\s+{one}", lambda m: f"{m[1]} {m[2] or m[4] or ''}", q)  # 6 packets, not 9
    gap = r"[\s,.…:–-]*"
    return re.sub(
        rf"{one}{gap}(?:{_BETWEEN}\b{gap})*\b{_WRONG}\b{gap}(?:(?:{_BETWEEN}|{_WRONG})\b{gap})*{one}(?!\s+{_WRONG})",
        lambda m: f"{m[3]} {m[4] or m[2] or ''}", q)


def parse_bill_text(text: str, catalog: Dict[str, Dict[str, Any]], aliases: Dict[str, str]) -> Dict[str, Any]:
    """
    `items` are ready for the form, `unclear` need a choice or a quantity, `skipped` is what was heard and left out.
    `at` in `unclear` is where that line belongs among `items`.
    """
    shop = _Shop(catalog, aliases)
    q = _tidy(text)
    customer = "Walk-in Customer"
    who = re.search(r"\bbill\s+for\s+([a-z][a-z\s]*?)(?=\s+\d|\s*$)", q) or re.match(r"^\s*([^\d,]+?)\s+(?:ji\s+)?(?:ke\s+liye|ko)\b", q)
    name = shop.quiet(re.sub(r"\bji\b", " ", who.group(1))) if who else ""
    if who and name and not re.search(r"\b(?:bill|add|make|create|jodo|daalo)\b", who.group(1)) and not any(
        w in aliases or shop.match(w)[1] for w in words_of(name)
    ):
        customer = name.title()
        q = f"{q[:who.start(1)]} {q[who.end(1):]}"

    skipped: List[str] = []

    def leave_out(m: "re.Match[str]") -> str:
        skipped.append(m.group(0).strip(" ,"))
        return " , "

    q = _OTHER_NUMBERS_RE.sub(leave_out, q)
    wrong = re.compile(rf"\b{_WRONG}\b")
    lines: List[Dict[str, Any]] = []
    waiting: Optional[Dict[str, Any]] = None  # "2 kilo, chini"
    for heard in re.split(r",|&|\+|\band\b|\baur\b|\bn\b|\ba+ni\b|\baar\b|\bplus\b|\.(?=\s|$)", shop.keep_names(q)):
        # Drop the command first: in "do milk ke packet jod do" only the first "do" is a number.
        seg = shop.quiet(re.sub(r"\s+", " ", _COMMAND_RE.sub(" ", heard)))
        seg = re.sub(r"\s[-–:]\s*do$", " 2", seg)
        seg = re.sub(r"\s+", " ", re.sub(r"(?:^|\s)[-–:/]+(?=\s|\d|$)", " ", seg)).strip(" .:;-–/'")
        seg = normalize_indian_numbers_and_units(seg.replace("half ", "aadha ")).lower()
        if not seg:
            continue
        doubt = bool(wrong.search(seg)) and not set(wrong.search(seg).group(0).split()) <= shop.words
        turned_down = bool(re.search(rf"\d\s*(?:(?:{_UNIT}|{_PACKS})\s*)?{_WRONG}\s*$", seg))  # "3 kilo, 5 nahi"
        if doubt:
            seg = re.sub(r"\s+", " ", wrong.sub(" ", seg)).strip()
        if re.fullmatch(rf"not\s+{_NUM}(?:\s*(?:{_UNIT}|{_PACKS}))?", seg):  # "3 packet maggi, not 5"
            continue
        if all(w.isdigit() for w in words_of(seg)):  # a quantity and no name
            count, measure, rest = _split_quantity(seg)
            want = {"quantity": count, "measure": measure}
            last = lines[-1] if lines else None
            if re.search(r"\bwal[aie]\b", seg) and sizes_of(seg) and last:  # "2 packet doodh, aadha litre wale"
                last["said"] += " " + re.sub(r"\bwal[aie]\b", "", seg)
                last["want"].setdefault("measure", None)
                last["want"]["measure"] = last["want"]["measure"] or _ONE_PACK
            elif count is None or turned_down:
                if doubt and last:
                    last["doubt"] = True
            elif last is None:
                waiting = want
            elif (doubt or not last["stated"]) and not re.search(r"\d", _SIZE_RE.sub("", rest)):  # "chini, 2 kilo", or "… sorry, 3 packet"
                last.update(want=want, stated=True, doubt=False)
            else:
                last["doubt"] = True
            continue
        if doubt and lines and not re.search(r"\d", seg) and not shop.match(seg)[0]:
            lines[-1]["doubt"] = True  # "8 ande, nahi …": something about the line before was wrong
        for part in shop.items_in(seg):
            heard_as, tag, unsure = part, None, doubt
            money = re.search(rf"(?:(?:rs\.?|₹|inr)\s*({_NUM})|({_NUM})\s*(?:{_RUPEES}))\s+(?:ka|ke|ki|of|worth\s+of)\s+(.+)$", part)
            after = re.match(rf"^(.+?)\s+(?:worth\s+)?(?:(?:rs|₹|inr)\s*({_NUM})|({_NUM})\s*(?:{_RUPEES})(?:\s+(?:ka|ke|ki))?)$", part)
            price_first = re.match(rf"^({_NUM})\s+(?:ka|ke|ki)\s+(.+)$", part)  # "200 ka chawal" is a price
            stated = True
            if money:
                want, said = {"rupees": float(money.group(1) or money.group(2))}, money.group(3).strip()
            elif after:
                want, said = {"rupees": float(after.group(2) or after.group(3))}, after.group(1).strip()
            elif price_first:
                want, said = {"rupees": float(price_first.group(1))}, price_first.group(2).strip()
            elif shop.match(part)[1] and not sizes_of(part):  # "Seven Up": the number is in the name
                want, said, stated = {"quantity": 1.0, "measure": None}, part, False
            else:
                priced = re.search(rf"(?:(?<![\d.])({_NUM})\s*(?:{_RUPEES})\b|(?:\brs|₹|\binr)\s*({_NUM}))(?:\s+wal[aie]\b)?", part)
                if priced:  # "10 rupaye wala Parle-G": which one, not how many
                    tag = float(priced.group(1) or priced.group(2))
                    part = f"{part[:priced.start()]} {part[priced.end():]}".strip()
                count, measure, said = _split_quantity(part)
                want, stated = {"quantity": 1.0 if count is None else count, "measure": measure}, count is not None
            if not stated and waiting:
                want, stated = waiting, True
            waiting = None
            if not stated and said.endswith(" do") and shop.match(said[:-3])[0]:
                said, unsure = said[:-3], True  # "maggi do": two, or "give Maggi"
            elif not stated and not shop.match(said)[0] and re.search(rf"\b(?:{_UNIT}|{_PACKS})\b", said):
                unsure = True  # "naalu packet biscuit": an item, with a number that is not known here
            elif not stated and not shop.match(said)[0]:
                skipped.append(said)  # just talk, not an item
                continue
            if words_of(said):
                lines.append({"said": said, "want": want, "stated": stated, "doubt": unsure, "tag": tag, "heard": heard_as})

    items: List[Dict[str, Any]] = []
    unclear: List[Dict[str, Any]] = []
    for entry in lines:
        said = entry["said"]
        names, sure, want = shop.find(said, entry["want"])
        label = " ".join(words_of(said)).title()
        if not names:
            names = shop.suggest(said)
            if names:
                label = entry["heard"]
                loose = str(catalog[names[0]].get("unit") or "").strip().lower() in _MEASURES
                if not want.get("rupees") and (not entry["stated"] or loose and not want["measure"] or (
                    want["measure"] not in (None, _ONE_PACK, _ONE_PIECE) and sizes_of(said)) or re.search(rf"\d|\b(?:{_PACKS})\b", _SIZE_RE.sub("", said))):
                    want = _UNKNOWN  # the word that is not known may be the number or its unit
        if entry["doubt"] or entry["tag"] is not None and not (sure and entry["tag"] == float(catalog[names[0]].get("price") or 0)):
            want = _UNKNOWN
        if not names:
            rupees = want.get("rupees")
            items.append(make_line(label, {"price": rupees or 0.0}, 1.0 if rupees else want["quantity"]))
            continue
        by_dozen = _MEASURES.get(str(catalog[names[0]].get("unit") or "").strip().lower()) == _MEASURES["dozen"]
        if by_dozen and entry["stated"] and "measure" in want and want["measure"] is None:
            want = _UNKNOWN  # "6 kele" where bananas are sold by the dozen: six, or six dozen
        line = fill_line(names[0], catalog[names[0]], want) if sure else None
        if line:
            items.append(line)
        else:
            unclear.append({"said": label, "want": dict(want), "at": len(items), "names": names[:5], "why": "quantity" if sure else "product"})
    credit = re.search(r"\b(?:udhaar|kha+te\s+(?:mein|me)|hisaab\s+(?:mein|me))\b", q)
    mode = "udhaar" if credit else "upi" if re.search(r"\b(?:upi|g\s?pay|google\s?pay|phone\s?pe|paytm)\b", q) else "cash" if re.search(r"\bcash\b", q) else None
    return {"customer_name": customer, "payment_mode": mode, "items": items, "unclear": unclear, "skipped": [s for s in skipped if words_of(s)]}
