"""What a sentence asks for, beyond single keywords: how-to questions, "don't" clauses, sales periods and corrections.

Every function here takes text already turned into roman letters (`normalize_devanagari_text`), so Hindi, Hinglish and
English share one set of rules. Nothing here acts; it only reads.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

_NUMBER_WORDS = {
    "ek": 1, "one": 1, "do": 2, "two": 2, "teen": 3, "three": 3, "char": 4, "chaar": 4, "four": 4, "paanch": 5, "panch": 5,
    "five": 5, "chhe": 6, "six": 6, "saat": 7, "seven": 7, "aath": 8, "eight": 8, "nau": 9, "nine": 9, "das": 10, "ten": 10,
}
_NUM = r"(\d+(?:\.\d+)?|" + "|".join(sorted(_NUMBER_WORDS, key=len, reverse=True)) + r")"


def number(word: str) -> float:
    return float(_NUMBER_WORDS.get(word, 0) or word)


def words(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+|[\u0900-\u097f]+", text.lower().replace("'", ""))


# ── Quoted speech and how-to questions ────────────────────────────────
_ACTION_WORD = (
    r"\b(?:cancel|delete|save|add|open|remove|undo|confirm|write|clear|bill|radd|hata\w*|likh\w*|jod\w*|daal\w*|dal\w*|khol\w*|kar\s+do|udhaar|jama)\b"
)
_QUOTED_RE = re.compile(r'["“”„«»]([^"“”„«»]+)["“”„«»]')
_HOW_TO_RE = re.compile(
    r"\bhow\s+(?:do|can|should|would|does|to)\b(?!\s+(?:sales|business|the\s+shop)\b)|\bwhat\s+happens\s+(?:if|when)\b|\bkya\s+hoga\s+agar\b|\bagar\b.*\bto\s+kya\s+hoga\b"
    r"|\b(?:kaise|kese|kis\s+tarah)\s+(?:se\s+)?\w*\s*(?:kar\w*|hot[aie]|hoga|likh\w*|ban\w*|daal\w*|jod\w*|hata\w*|khol\w*|bhar\w*|de\w*|le\w*|nikaal\w*|nikal\w*|dekh\w*|cancel|wapas)\b",
    flags=re.IGNORECASE,
)


def quotes_a_command(raw: str) -> bool:
    return any(re.search(_ACTION_WORD, m, flags=re.I) for m in _QUOTED_RE.findall(raw))


def is_how_to(text: str) -> bool:
    return bool(_HOW_TO_RE.search(text))


# (words that name the subject, English, Hindi, Hinglish)
_HELP: Tuple[Tuple[str, str, str, str], ...] = (
    (r"\b(?:cancel|radd)\b",
     "Open Billing, find the bill under recent bills and choose cancel. The owner has to give a reason. I have not cancelled anything.",
     "बिलिंग खोलें, पिछले बिलों में बिल ढूँढकर कैंसल चुनें। मालिक को कारण लिखना होता है। मैंने कुछ कैंसल नहीं किया।",
     "Billing kholein, pichhle bill mein bill dhoondhkar cancel chunein. Maalik ko kaaran likhna hota hai. Maine kuch cancel nahi kiya."),
    (r"\b(?:return|wapas|refund)\b",
     "Open Billing, find the bill under recent bills and choose return. I have not changed anything.",
     "बिलिंग खोलें, पिछले बिलों में बिल ढूँढकर वापसी चुनें। मैंने कुछ नहीं बदला।",
     "Billing kholein, pichhle bill mein bill dhoondhkar wapsi chunein. Maine kuch nahi badla."),
    (r"\b(?:udhaar|udhar|credit|khata|khate|jama|baki)\b",
     "Open Khata, enter the customer's name and amount, then save. Or say \"Verma ke 500 udhaar likho\" and check it before saving. I have not written anything.",
     "खाता खोलें, ग्राहक का नाम और रकम लिखें, फिर सेव करें। या बोलें \"Verma ke 500 udhaar likho\" और जाँचकर सेव करें। मैंने कुछ नहीं लिखा।",
     "Khata kholein, grahak ka naam aur rakam likhein, phir save karein. Ya bolein \"Verma ke 500 udhaar likho\" aur dekhkar save karein. Maine kuch nahi likha."),
    (r"\b(?:bill|billing|invoice)\b",
     "Open Billing, add the items, choose the payment and save. Or say \"2 Maggi bill mein daalo\". I have not made a bill.",
     "बिलिंग खोलें, माल जोड़ें, भुगतान चुनें और सेव करें। या बोलें \"2 Maggi bill mein daalo\"। मैंने कोई बिल नहीं बनाया।",
     "Billing kholein, maal jodein, payment chunein aur save karein. Ya bolein \"2 Maggi bill mein daalo\". Maine koi bill nahi banaya."),
    (r"\b(?:stock|maal|product|item|inventory|purchase|khareed)\b",
     "Open Maal to add products, count stock or enter a purchase. I have not changed any stock.",
     "माल खोलें। वहाँ नया माल, गिनती और खरीद लिख सकते हैं। मैंने स्टॉक नहीं बदला।",
     "Maal kholein. Wahan naya maal, ginti aur khareed likh sakte hain. Maine stock nahi badla."),
)
_HELP_DEFAULT = (
    "To do that safely, open the matching screen and use its button directly. I have not changed any data.",
    "इसे सुरक्षित रूप से करने के लिए संबंधित स्क्रीन खोलकर बटन का उपयोग करें। मैंने कोई डेटा नहीं बदला है।",
    "Ise safely karne ke liye sahi screen kholkar button dabaiye. Maine koi data nahi badla hai.",
)


def help_text(text: str) -> Tuple[str, str, str]:
    return next(((en, hi, hl) for pat, en, hi, hl in _HELP if re.search(pat, text)), _HELP_DEFAULT)


# ── "Don't" clauses ───────────────────────────────────────────────────
_DO = r"kar\w*|khol\w*|ban\w*|save|likh\w*|daal\w*|dal\w*|jod\w*|cancel|delete|radd|hata\w*|bhej\w*|chadha\w*|rakh\w*|add|do|dena|lena"
_NEGATION_RE = re.compile(
    rf"\b(?:do\s+not|don'?t|never|stop\s+before|not\s+now|no\s+need\s+to|without\s+saving)\b"
    rf"|(?<!\d\s)(?<!door\s)(?<!yoga\s)\bmat\s+(?:{_DO}|\w+(?:na|iye|iyega))\b|\b(?:\w+na|save|add|cancel|delete)\s+mat\b"
    rf"|\b(?:nahi|nahin)\s+(?:karna|karo|chahiye|kholna|banana|likhna|daalna|jodna)\b|\babhi\s+(?:nahi|nahin)\s*$",
    flags=re.IGNORECASE,
)
_NEVER_BY_CLAUSE = re.compile(r"\b(?:cancel|delete|undo|radd|hata\w*|remove|clear|restore|reset|confirm)\b", flags=re.I)


def is_negated(text: str) -> bool:
    return bool(_NEGATION_RE.search(text.replace("’", "'")))


def allowed_clause(text: str) -> Optional[Tuple[str, bool]]:
    """
    The part of a sentence that was not forbidden, and whether only opening a screen is safe for it.
    "Don't save and print" forbids both, so after a negated clause "and" can only open a screen.
    """
    parts = re.split(r"\s*(,|;|\.\s|\b(?:but|lekin|magar|however|and|aur|just|bas|par(?!\s+(?:jao|chalo|likh\w*)))\b)\s*", text, flags=re.I)
    groups: List[List[str]] = []  # [text, how it was joined to the negated clause before it]
    joiner, open_group, after_negation = "", False, False
    for i, part in enumerate(parts):
        if i % 2:
            joiner = part.strip().lower()
        elif is_negated(part):
            open_group, after_negation = False, True
        elif part.strip():
            if open_group:
                groups[-1][0] += f" {joiner} {part.strip()}"
            else:
                groups.append([part.strip(), joiner if after_negation else ""])
            open_group = True
    for clause, joined in groups:
        if not _NEVER_BY_CLAUSE.search(clause) and len(words(clause)) > 1:
            return clause, joined in ("and", "aur")
    return None


# ── Sales periods ─────────────────────────────────────────────────────
_PAST = r"\b(?:yesterday|beete|hui|hua|hue|tha|thi|raha|rahi|bika|bike|becha|kiya|sold|did|actual)\b"
_FUTURE = r"\b(?:tomorrow|hogi|hoga|honge|aane|expected|forecast|predict\w*|umeed|andaza|sakti|sakta|bikega|bikegi|will)\b"
_SALES_WORDS = frozenset("bikri sale sales sell sold selling business dhandha dhanda bika bike becha galla revenue turnover".split())
_SALES_TALK = _SALES_WORDS | frozenset(
    "what whats did do does done we i our my us you the a is was were are has have be been will would how much many net total overall "
    "make made so far till until now in of for on at from about and tell show me give please shop store dukaan today todays yesterday "
    "yesterdays tomorrow tomorrows aaj kal ab tak abhi ki ka ke ko mein se kitni kitna kitne kya kaisa kaisi kaise hui hua hue tha thi the "
    "hai hain hoga hogi honge raha rahi rahe batao bataiye bata do dikhao dikhaiye ji humne maine hamari hamara meri mera beete aane wale "
    "wala wali expected forecast predict prediction andaza umeed ho sakti sakta sakte kiya kul maal go going".split()
)


def day_of(text: str) -> Optional[str]:
    """today / yesterday / tomorrow, or 'kal' when the sentence does not say which one."""
    if re.search(r"\b(?:today|todays|aaj)\b", text.replace("'", "")):
        return "today"
    if re.search(r"\byesterday", text):
        return "yesterday"
    if re.search(r"\btomorrow", text):
        return "tomorrow"
    if re.search(r"\bkal\b", text):
        return "tomorrow" if re.search(_FUTURE, text) else "yesterday" if re.search(_PAST, text) else "kal"
    return None


def sales_day(text: str) -> Optional[str]:
    """The day whose total sales are asked for. Any word beyond that (a product, a customer) means it is another question."""
    said = words(text)
    if not said or not _SALES_WORDS & set(said) or not set(said) <= _SALES_TALK:
        return None
    return day_of(text)


def bare_day(text: str) -> Optional[str]:
    """'And yesterday?', 'aur kal?': a day and nothing else."""
    said = words(text)
    filler = {"and", "aur", "what", "about", "how", "kal", "ka", "ki", "ke", "aaj", "yesterday", "today", "tomorrow", "the", "for", "was", "hui", "thi", "tha",
              "beete", "aane", "wale", "hogi", "kya", "bhi", "batao", "ji", "whats", "phir", "then"}
    return day_of(text) if said and len(said) <= 5 and set(said) <= filler else None


_CHANGE_RE = re.compile(r"\b(?:change|changed|difference|compare|compared|comparison|farak|fark|antar|badla|badli|badha|badhi|ghata|ghati|tulna)\b")
_CHANGE_TALK = _SALES_TALK | frozenset(
    "that it this they these those both two between than vs versus zyada kam aur isme inmein dono mukable compared to with kitni up down more less by se "
    "week last pichhle pichle hafte haft change changed difference compare comparison farak fark antar badla badli badha badhi ghata ghati tulna".split()
)


def asks_change(text: str) -> bool:
    return bool(_CHANGE_RE.search(text)) and set(words(text)) <= _CHANGE_TALK


def named_periods(text: str) -> List[str]:
    found = (("last_7_days", r"\bweek\b|\bhaft[ae]\b"), ("yesterday", r"\byesterday|\bkal\b"), ("today", r"\btoday|\baaj\b"))
    return [name for name, pat in found if re.search(pat, text)]


# ── Stock running out, cash in the drawer ─────────────────────────────
_RUN_OUT = r"\b(?:khatam|khatm|finish\w*|run\w*\s+(?:out|low)|low\s+(?:in|on)\s+stock|kam\s+(?:hai|ho|pad|bacha))\b"
_RUN_OUT_TALK = frozenset(
    "what whats which kaunsa kaunse kaun kya sa si se items item things thing products product goods stock maal samaan saaman cheez cheezein "
    "khatam khatm finish finishing finished run running out low about to are is be will soon going on in ho hone raha rahe rahi wala wale wali "
    "hai hain gaya gaye jaldi jayega jayenge kam pad bacha show tell me batao dikhao the my our dukaan mein ka ki ke sab abhi aaj now right".split()
)
_DRAWER_TALK = frozenset(
    "how much what whats is should be there in the my our cash money amount total drawer till galla galle gale mein kitna kitni kitne paisa paise "
    "rupaye rupees nakad hai hain hona hoga chahiye right now today aaj abhi ka ke ki batao dikhao show tell me expected".split()
)


def asks_running_out(text: str) -> bool:
    return bool(re.search(_RUN_OUT, text)) and set(words(text)) <= _RUN_OUT_TALK


def asks_cash_in_drawer(text: str) -> bool:
    return bool({"drawer", "till", "galla", "galle"} & set(words(text))) and set(words(text)) <= _DRAWER_TALK


# ── Lists made from the last answer ───────────────────────────────────
def top_n(text: str, default: int) -> int:
    m = re.search(rf"\b(?:top|first|pehle|pahle|pehla)\s+{_NUM}\b", text) or re.search(
        rf"\b{_NUM}\s+(?:ki|ka|items?|products?|cheez\w*|maal)\b", text)
    return max(1, min(10, int(number(m.group(1))))) if m else default


def wants_list_of_previous(text: str) -> bool:
    return bool(
        re.search(r"\blist\b", text)
        and re.search(r"\b(?:make|prepare|create|bana\w*|taiyaar|do)\b", text)
        and re.search(r"\b(?:first|top|pehle|pahle|pehla|those|these|them|in|inki|unki|inka|unka|inmein|unmein|ye|yeh|is|sab)\b", text)
        and not re.search(r"\b(?:customer|grahak|bill|udhaar|khata|price|rate)\b", text)
    )


# ── Corrections to the open draft ─────────────────────────────────────
_NO = r"(?:nahi|nahin|na|no|nope|arre|are|oops|sorry|galat|wrong)"
_MONEY = r"(?:rs\.?|₹|rupaye|rupay|rupees|inr)"
_TAIL = r"(?:\s+(?:likho|likh\s+do|karo|kar\s+do|hai|hain|tha|the|hoga|chahiye|please|ji))*"


def correction(text: str) -> Optional[Dict[str, float]]:
    """'Nahi, 350' -> {'to': 350}; 'do ki jagah teen' and '2 nahi 3' -> {'from': 2, 'to': 3}."""
    s = re.sub(r"[,.!?।]+(?=\s|$)", " ", text.lower())
    s = re.sub(r"\s+", " ", s).strip()
    m = re.fullmatch(rf"(?:{_NO}\s+)?{_NUM}\s+(?:ki\s+jagah|ke\s+badle|nahi|nahin|not)\s+(?:{_MONEY}\s*)?{_NUM}(?:\s*{_MONEY})?{_TAIL}", s)
    if m:
        return {"from": number(m.group(1)), "to": number(m.group(2))}
    m = re.fullmatch(rf"(?:{_NUM})\s+instead\s+of\s+(?:{_NUM})", s)
    if m:
        return {"from": number(m.group(2)), "to": number(m.group(1))}
    m = re.fullmatch(rf"{_NO}(?:\s+{_NO})*\s+(?:make\s+it\s+)?(?:{_MONEY}\s*)?{_NUM}(?:\s*{_MONEY})?{_TAIL}", s)
    return {"to": number(m.group(1))} if m else None
