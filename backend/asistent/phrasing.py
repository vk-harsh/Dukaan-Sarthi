"""What a sentence asks for, beyond single keywords: how-to questions, "don't" clauses, sales periods and corrections.

Every function here takes text already turned into roman letters (`normalize_devanagari_text`), so Hindi, Hinglish and
English share one set of rules. Nothing here acts; it only reads.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from bi_engine.bill_draft import without_other_numbers

_NUMBER_WORDS = {
    "ek": 1, "one": 1, "do": 2, "two": 2, "teen": 3, "three": 3, "char": 4, "chaar": 4, "four": 4, "paanch": 5, "panch": 5,
    "five": 5, "chhe": 6, "six": 6, "saat": 7, "seven": 7, "aath": 8, "eight": 8, "nau": 9, "nine": 9, "das": 10, "ten": 10,
}
_NUM = r"(\d+(?:\.\d+)?|" + "|".join(sorted(_NUMBER_WORDS, key=len, reverse=True)) + r")"


_PAID_BY = r"cash|nakad|upi|gpay|google\s+pay|phonepe|paytm|bank(?:\s+transfer)?|neft|cheque|check"


def hindi_receipt(text: str) -> Optional[Dict[str, Any]]:
    """A completed payment, with an explicit amount. No bare transfer or future promise."""
    m = re.fullmatch(
        r"(?:aaj\s+)?(?P<name>[\u0900-\u0963a-z]+(?:\s+[\u0900-\u0963a-z]+){0,2}?)"
        r"(?:\s+(?:भाई|ji|bhai))?(?:\s+aaj)?(?:\s+ne)?(?:\s+(?:upi|cash|bank|gpay|paytm)\s+se)?"
        r"\s+₹?\s*(?P<amount>\d{1,9}(?:\.\d{1,2})?)(?:\s+(?:rupaye|rs|rupees))?\s+"
        r"(?:(?:देकर|दे|dekar|de)\s+(?:गई|गया|गए|गयी|गये|gaya|gayi|gaye|gai)|भेजे|भेज\s+diye)[।.]?", text.strip())
    if not m or float(m["amount"]) <= 0:
        return None
    if any(t in m["name"].split() for t in ("kal", "maine", "humne", "मैंने", "हमने", "ko", "se", "ne", "supplier")):
        return None
    return dict(customer_hint=m["name"], amount_hint=float(m["amount"]), entry_type_hint="credit")


# Without the dot under letters, which people and keyboards write or leave out. "Phone pe" alone is "on the phone".
_WAYS = (
    ("cash", r"\b(?:cash|nakad|naqad)\b|नकद|कैश"),
    ("upi", r"\b(?:upi|gpay|google\s*pay|phonepe|phone\s+pe(?=\s+se\b)|paytm)\b|यूपीआई|फोनपे|फोन\s+पे(?=\s+से)|पेटीएम|गूगल\s*पे|जीपे"),
    ("bank", r"\b(?:bank|neft|cheque)\b|बैंक|चेक"),
)


def _undotted(text: str) -> str:
    return unicodedata.normalize("NFD", text).replace("\u093c", "").lower()


def paid_by(text: str) -> Optional[str]:
    """How a payment was made, when exactly one way is named. In "cash nahi, UPI" that is UPI."""
    turned_down = r"(?!\s*(?:se|mein|से|में)?\s*,?\s*(?:nahi|nahin|nhi|नही))"
    ways = {way for way, pattern in _WAYS if re.search(rf"(?<!\bnot )(?:{pattern}){turned_down}", _undotted(text))}
    return ways.pop() if len(ways) == 1 else None


_MODE_REPLY = frozenset(
    "nahi nahin nhi no not arre are haan ji it was by in from se mein me paid diye diya di mila mile aaya aaye kiya kiye tha the thi hai hain "
    "payment sirf नही नहीं अरे हाँ हां जी से में दिए दिया दिये मिला मिले आया आए आये किया किए किये था थे थी है हैं पेमेंट सिर्फ".split()
)


def mode_reply(text: str) -> Optional[str]:
    """'UPI se diye', 'cash nahi, UPI': an answer that only says how the money came."""
    way, rest = paid_by(text), _undotted(text)
    for _way, pattern in _WAYS:
        rest = re.sub(pattern, " ", rest)
    return way if way and all(_undotted(w) in _MODE_REPLY for w in re.sub(r"[,.!।]", " ", rest).split()) else None


_NO_WORD = r"(?:nahi|nahin|nhi|नहीं|नही)"
_NAME = r"((?:[^\W\d_]|[\u0900-\u0963])+(?:\s(?:[^\W\d_]|[\u0900-\u0963])+){0,2}?)"


def not_that_person(text: str) -> Optional[Tuple[str, str]]:
    """'Rekha nahi, Lakshmi' -> ('rekha', 'lakshmi'); 'नहीं, लक्ष्मी को' -> ('', 'लक्ष्मी'). Whether they are people is for the caller."""
    s = re.sub(r"\s+", " ", re.sub(r"[,.!?।]+", " ", text.lower())).strip()
    s = re.sub(rf"^(?:(?:arre|are|अरे)\s+)+", "", s)
    end = r"(?:\s(?:ji|जी))?(?:\s(?:ko|ka|ke|ki|ne|को|का|के|की|ने))?(?:\s(?:likho|likhna|लिखो|लिखना))?"
    m = re.fullmatch(rf"(?:{_NO_WORD}\s)*{_NAME}\s{_NO_WORD}\s{_NAME}{end}", s)
    if m:
        return m.group(1), m.group(2)
    m = re.fullmatch(rf"(?:(?:{_NO_WORD}|no|not)\s)+{_NAME}{end}", s)
    return ("", m.group(1)) if m else None


def english_ledger_entry(text: str, loose: bool = False) -> Optional[Dict[str, Any]]:
    """Narrow explicit instructions only. Keep digits and punctuation intact.
    `loose`: any amount at all, to tell "Put minus 200 on X's credit account" from a question. Never used to fill a form."""
    money = r"(?:₹|rs\.?|inr)?\s*(\d{1,3}(?:,\d{2})*,\d{3}|\d+)(\.\d{1,2})?(?:\s+rupees?)?"
    if loose:
        money = r"(.+?)()"
    name = r"(?P<name>[a-z]+(?:[ -][a-z]+){0,3})"
    patterns = (
        ("credit", rf"(?:record|log|add) (?:a )?payment of {money} from {name}"),
        ("credit", rf"(?:got|received|collected|took) {money} from {name}"),
        ("debit", rf"(?:put|add) {money} (?:on|to) {name}['’]s credit account"),
        ("debit", rf"(?:give|gave) {name} {money} (?:on|as|in) credit"),
    )
    said = re.sub(rf"\s+(?:in|by|via|on|through)\s+(?:{_PAID_BY})\.?$", "", " ".join(text.split()), flags=re.I)
    for direction, pattern in patterns:
        match = re.fullmatch(pattern + r"\.?", said, re.I)
        if match:
            customer = match.group("name")
            whole, fraction = (g for i, g in enumerate(match.groups(), 1) if i != match.re.groupindex["name"])
            if loose:
                return dict(customer_hint=customer, amount_hint=None, entry_type_hint=direction)
            amount = float(whole.replace(",", "") + (fraction or ""))
            if 0 < amount <= 10_000_000:
                return dict(customer_hint=customer, amount_hint=amount, entry_type_hint=direction)
    return None


def amount_problem(text: str) -> Optional[str]:
    """Why the amount in a money sentence cannot be used as said: 'zero', 'negative' or 'precision'. None if it can."""
    s = " ".join(str(text or "").lower().split())
    if re.search(r"\b(?:minus|negative)\b|माइनस|ऋण|(?<![\w\d])-\s*\d", s):
        return "negative"
    if re.search(r"\d\.\d{3,}", s):
        return "precision"
    if re.search(r"(?<![\d.,])0+(?:\.0+)?(?![\d.,])|\b(?:zero|shunya|sifar)\b|शून्य|सिफ़र|सिफर", s):
        return "zero"
    return None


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
    r"|\b(?:kaise|kese|kis\s+tarah)\s+(?:se\s+)?\w*\s*(?:kar\w*|hot[aie]|hoga|likh\w*|ban\w*|daal\w*|jod\w*|hata\w*|khol\w*|bhar\w*|de\w*|le\w*|nikaal\w*|nikal\w*|dekh\w*|cancel|wapas)\b"
    r"|\bwhere\s+(?:do|can|should|would)\s+(?:i|we|you)\b|\bwhere\s+is\s+the\s+[\w\s]*\b(?:button|option|page|screen|form)\b"
    r"|\b(?:kahan|kidhar|kis\s+jagah)\s+(?:se\s+|par\s+)?(?:hai|hota|hoti|hote|hoga|milega|milegi|likh\w*|kar\w*|daal\w*|dekh\w*|jod\w*|ban\w*)\b",
    flags=re.IGNORECASE,
)


def quotes_a_command(raw: str) -> bool:
    return any(re.search(_ACTION_WORD, m, flags=re.I) for m in _QUOTED_RE.findall(raw))


def is_how_to(text: str) -> bool:
    return bool(_HOW_TO_RE.search(text))


# (words that name the subject, English, Hindi, Hinglish)
_HELP: Tuple[Tuple[str, str, str, str], ...] = (
    # A line on the bill. "Delete a product" is about the stock list and gets its own answer below.
    (r"(?=.*\b(?:remove|delete|hata\w*|nikaal\w*|nikal\w*)\b)(?=.*\b(?:item|line|cheez|saman|samaan)\b|.*\b(?:bill|cart|parchi)\b.*\b(?:maal|product)\b|.*\b(?:maal|product)\b.*\b(?:bill|cart|parchi)\b)",
     "On the bill, press the bin button next to the item. Or say \"Maggi hata do\" and check the bill. I have not removed anything.",
     "बिल में उस माल के आगे वाला कूड़ेदान बटन दबाएँ। या बोलें \"Maggi hata do\" और बिल जाँच लें। मैंने कुछ नहीं हटाया।",
     "Bill mein us maal ke aage wala dustbin button dabayein. Ya bolein \"Maggi hata do\" aur bill check karein. Maine kuch nahi hataya."),
    (r"\b(?:cancel|radd)\b",
     "Open Billing, find the bill under recent bills and choose cancel. The owner has to give a reason. I have not cancelled anything.",
     "बिलिंग खोलें, पिछले बिलों में बिल ढूँढकर कैंसल चुनें। मालिक को कारण लिखना होता है। मैंने कुछ कैंसल नहीं किया।",
     "Billing kholein, pichhle bill mein bill dhoondhkar cancel chunein. Maalik ko kaaran likhna hota hai. Maine kuch cancel nahi kiya."),
    (r"\b(?:return|wapas|refund)\b",
     "Open Billing, find the bill under recent bills and choose return. I have not changed anything.",
     "बिलिंग खोलें, पिछले बिलों में बिल ढूँढकर वापसी चुनें। मैंने कुछ नहीं बदला।",
     "Billing kholein, pichhle bill mein bill dhoondhkar wapsi chunein. Maine kuch nahi badla."),
    (r"\b(?:udhaar|udhar|credit|khata|khate|jama|baki|money|payment|paise|paisa)\b",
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
    rf"|\b(?:nahi|nahin)\s+(?:karna|karo|chahiye|kholna|banana|likhna|daalna|jodna)\b|\babhi\s+(?:nahi|nahin)\s*$"
    # Something that did not happen is not an entry either: "Ramesh ne 500 nahi diye", "Farooq has not paid".
    r"|^(?!.*\b(?:kisne|kis|kaun\w*|kiske|kitn\w*|kya|who|which|what|how)\b).*\b(?:(?:nahi|nahin)\s+(?:aay[aei]|diy[ae]|mil[aei]|liy[ae]|kiy[ae]|chukay[ae]|lautay[ae]|likh[ae])"
    r"|(?:did|has|have|was|were)\s*(?:not|n'?t)\s+(?:pay|paid|give|gave|given|take|taken|took|return\w*|buy|bought|borrow\w*|receive\w*))\b",
    flags=re.IGNORECASE,
)
_ACTION_STEM = re.compile(r"\b(likh|daal|dal|jod|chadh|bana|bhej|save|add|write|record|put)\w*")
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
    withdrawn = set()  # "500 udhaar likho, nahi, mat likho": the same action said and then forbidden is not asked for
    for i, part in enumerate(parts):
        if i % 2:
            joiner = part.strip().lower()
        elif is_negated(part):
            withdrawn |= set(_ACTION_STEM.findall(part.lower()))
            open_group, after_negation = False, True
        elif part.strip():
            if open_group:
                groups[-1][0] += f" {joiner} {part.strip()}"
            else:
                groups.append([part.strip(), joiner if after_negation else ""])
            open_group = True
    for clause, joined in groups:
        if withdrawn & set(_ACTION_STEM.findall(clause.lower())):
            continue
        if not _NEVER_BY_CLAUSE.search(clause) and len(words(clause)) > 1:
            return clause, joined in ("and", "aur")
    return None


# ── Stopping ──────────────────────────────────────────────────────────
_KAR = r"kar(?:\s+(?:do|dena|dijiye|de|den|dein|lo))?|karo|kariye|karna(?:\s+hai)?|kijiye|kardo"
_STOP_PART = (
    rf"(?:cancel|abort)(?:\s+(?:{_KAR}))?|ruk(?:o|iye|\s+ja(?:o|iye)?)|stop(?:\s+(?:{_KAR}))?|halt|(?:rehne|rahne)\s+(?:do|dijiye|de)|(?:jaane|jane)\s+(?:do|dijiye|de)"
    rf"|chh?od(?:o|iye|\s+(?:do|dijiye|de))|band\s+(?:{_KAR})|never\s*mind|forget|leave|drop|scrap|discard"
    r"|(?:do\s+not|don'?t)\s+(?:want|need)|(?:nahi+n?|mat)\s+chahiye|no\s+need|zaroorat\s+nahi+n?"
)
_STOP_AROUND = (r"bhaiya|bhai|yaar|please|ji|arre|arey|are|ok|okay|acc?h+a|no|nahi+n?|ab|abhi|na|haan|chalo|to|toh|it|this|that|these|them|the|ye|yeh|wo|woh|isko|usko|ise|use|is|us|in"
                r"|order|sab|sabhi|all|everything|kuch|bhi|now|just|sorry|and|aur|i|we|my|mujhe|humko|hume|any\s*more|ko|kaam|hai|then|of|about|instead|thanks|thank\s+you")
_STOP_ALL = re.compile(rf"(?:\b(?:{_STOP_PART}|{_STOP_AROUND})\b|[\s,.!?।-]+)+")
_STOP_ONE = re.compile(rf"\b(?:{_STOP_PART})\b")
_KEEP = re.compile(rf"\b(?:do\s+not|don'?t|never)\s+(?:cancel|stop|drop|discard|forget|leave)\b|\b(?:cancel|band|stop)\s+(?:mat|nahi+n?)\s+kar\w*|\b(?:mat|nahi+n?)\s+(?:cancel|band)\s+kar\w*|\bcancel\s+(?:mat|nahi+n?)\b")


def says_stop(text: str, asking: bool = False) -> bool:
    """
    Nothing but "leave it": "rehne do, cancel karo", "chhodo yaar, nahi chahiye". `asking`: a question is open, so "cancel the
    bill" is about what is being asked. Without one it can mean a bill that is already saved, which has its own review.
    """
    s = text.lower().replace("’", "'").replace("भैया", "bhaiya").replace("भईया", "bhaiya").replace("यार", "yaar").strip()
    if asking:
        s = re.sub(r"\b(?:bill|entry|list|sawaal|question)\b", " ", s)
    return bool(_STOP_ONE.search(s) and _STOP_ALL.fullmatch(s) and not _KEEP.search(s))


def says_keep(text: str) -> bool:
    """ "Cancel mat karo", "don't cancel it": whatever is open stays open."""
    return bool(_KEEP.search(text.lower().replace("’", "'")))


# ── Moving money ──────────────────────────────────────────────────────
_MONEY_WORD = r"(?:rs\.?|₹|rupaye|rupay|rupees?|inr|paisa|paise|money|amount|payment|cash|/-)"
_BY = r"(?:upi|gpay|google\s+pay|phonepe|paytm|bhim|neft|imps|rtgs|net\s*banking|bank(?:\s+transfer)?|card|qr)"
_SEND = r"(?:transfer|send|remit|pay|(?:bhar|chuka|bharwa)\s+(?:do|dena|dijiye|de)|bhariye|chukao|bhej(?:o|na|iye|\s+(?:do|dena|dijiye|de))?|(?:transfer|pay|payment|upi|gpay|g\s*pay|google\s+pay|phone\s?pe|paytm|neft|imps|rtgs)\s+(?:kar\w*))"
_NOT_SENDING = re.compile(
    r"\b(?:sent|transferred|paid|bhej[ae]|bhejiy\w*|diy[ae]|kiy[ae]|kar\s+di|gay[aei]|mil[aei]|received|got|aay[aei]|likh\w*|record|write|entry|note|likho|how|kitn\w*|kya|kaun\w*|kis\w*|what|which|who|when|did"
    r"|show|dikha\w*|total|totals|report|list|history|reminder|receipt|link|message|sms|whatsapp|request|forecast|sales|bikri|udhaar|jama|khat[ae]|mode|later|baad|dunga|dungi|denge|karunga|karungi)\b")


def names_money(text: str) -> bool:
    """Whether the sentence says that its number is money, or is about spending."""
    return bool(re.search(rf"\b{_MONEY_WORD}(?!\w)|₹|\b(?:kharch\w*|expenses?|bijli|rent|salary|bhada|kiraya)\b", text))


def paid_a_supplier(text: str) -> bool:
    """ "Supplier ko 5000 diye", "record 5000 paid to my supplier": money already given, to be written down."""
    return bool(
        re.search(r"\bsuppliers?\b", text) and re.search(r"\d", text)
        and re.search(r"\b(?:paid|gave|given|sent|transferred|diy[ae]|de\s+diy[ae]|chuka\w*|bhej\s+diy[ae]|bhej[ae]|kiy[ae]|record)\b", text)
        and not re.search(r"\b(?:kitn\w*|kya|kab|kaun\w*|how|what|when|who|which|show|dikha\w*|total|report|nahi+n?|not|goods|maal|packets?|kilo|kg)\b", text))


def asks_to_send_money(text: str) -> bool:
    """ "Transfer 5000 to my supplier by UPI". Not a payment that already happened, not a question, not goods to be sent."""
    s = re.sub(r"(?<=\d),(?=\d{2,3})", "", text.lower())
    # A flat or phone number says where, not how much.
    placed = without_other_numbers(s)
    s = placed if re.search(r"\d", placed) else s
    s = re.sub(r"\b(?:number|nambar|mobile|phone|contact|whatsapp)\s*(?:no\.?|number)?\s*(?:is|hai|:|par|pe|on)?\s*\+?\d{10,12}\b", " ", s)
    if re.search(r"\d", re.sub(r"(?<!\d)\+?\d{10,12}(?!\d)", " ", s)):
        s = re.sub(r"(?<!\d)\+?\d{10,12}(?!\d)", " ", s)
    if not re.search(rf"\b{_SEND}\b", s) or _NOT_SENDING.search(s):
        return False
    goods = (rf"\d\s*(?:kilo|kgs?|kilos|g|gm|gms|gram|grams|l|ltr|litres?|liters?|ml|dozen|darjan|packets?|packs?|pkts?|pcs?|pieces?|bottles?|box(?:es)?|bags?)\b"
             rf"|\d\s*(?:{_MONEY_WORD}\s*)?(?:ka|ke|ki|of|worth|wal[aei])\s+(?!(?:upi\s+|bank\s+)?(?:payment|transfer)\b)")
    if re.search(goods, s) or re.search(r"\bbill\s+(?:banao|bana)\b", s):
        return False  # "50 rupaye ka dahi bhej do": money for goods that are to be sent
    if not re.search(r"\d", s):
        return bool(re.search(rf"\b{_MONEY_WORD}(?!\w)|₹", s) or (re.search(rf"\b{_BY}\b", s) and re.search(r"\b(?:transfer|pay|remit)\b", s)))
    after = rf"(?=\s*(?:$|[.!?,।]|{_MONEY_WORD}|{_BY}|{_SEND}|(?:to|ko|by|via|from|through|online|se|now|please|abhi|ka|hazaar|lakh|sau)\b))"
    amount = re.search(rf"(?:₹|\brs\.?)\s*\d+(?:\.\d+)?|(?<![\w.-])(\d+(?:\.\d+)?)(?![\w.]){after}", s)
    if not amount:
        return False
    return bool(re.search(rf"\b{_MONEY_WORD}(?!\w)|₹|\b{_BY}\b|\b(?:transfer|pay|remit)\b", s) or float(amount.group(1) or 0) >= 100)


# ── Sales periods ─────────────────────────────────────────────────────
_PAST = r"\b(?:yesterday|beete|hui|hua|hue|tha|thi|raha|rahi|bika|bike|becha|kiya|sold|did|actual)\b"
_FUTURE = r"\b(?:tomorrow|hogi|hoga|honge|aane|expected|forecast|predict\w*|umeed|andaza|sakti|sakta|bikega|bikegi|will)\b"
_SALES_WORDS = frozenset("kamai bikri sale sales sell sold selling business dhandha dhanda bika bike becha galla revenue turnover".split())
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


_WEEKDAYS = {
    name: day for day, names in enumerate((
        "monday somvar somwar", "tuesday mangalvar mangalwar mangal", "wednesday budhvar budhwar budh", "thursday guruvar guruwar brihaspativar",
        "friday shukravar shukrawar jumma", "saturday shanivar shaniwar", "sunday ravivar raviwar itvar itwar")) for name in names.split()
}
_MONTHS = {name: n for n, names in enumerate((
    "january jan", "february feb", "march", "april apr", "may", "june", "july", "august aug", "september sept sep", "october oct", "november nov", "december dec"), 1)
    for name in names.split()}
_DATE_TALK = _SALES_TALK | frozenset(_WEEKDAYS) | frozenset(_MONTHS) | frozenset(
    "parson day before last pichhle pichle this month mahine is ko din tareekh date st nd rd th".split())


def past_sales_date(text: str, today: date) -> Optional[Tuple[Optional[date], bool]]:
    """
    One earlier day whose sales are asked for: (that day, True). (None, True) when a day is named but not which one.
    None when the sentence is about something else.
    """
    s = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th)\b", r"\1", text)
    said = words(s)
    if not _SALES_WORDS & set(said) or not all(w in _DATE_TALK or w.isdigit() for w in said):
        return None
    if re.search(r"\bday before yesterday\b", s):
        return today - timedelta(days=2), True
    if "parson" in said:  # two days ago or two days ahead, like kal
        return (None if re.search(_FUTURE, s) or not re.search(_PAST, s) else today - timedelta(days=2)), True
    weekday = next((_WEEKDAYS[w] for w in said if w in _WEEKDAYS), None)
    if weekday is not None:
        return (None if re.search(_FUTURE, s) else today - timedelta(days=(today.weekday() - weekday - 1) % 7 + 1)), True
    numbers = [int(w) for w in said if w.isdigit()]
    month = next((_MONTHS[w] for w in said if w in _MONTHS), None)
    this_month = bool(re.search(r"\bthis month\b|\bis mahine\b|\btareekh\b", s))
    if len(numbers) != 1 or not (month or this_month):
        return None
    try:
        day = date(today.year, month or today.month, numbers[0])
        if month and day > today:
            day = day.replace(year=today.year - 1)
    except ValueError:
        return None, True
    return (day if day <= today else None), True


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
    "kaunsi khatam khatm mangwana mangwani mangwane mangwaye mangwaya mangana padega padegi reorder order should i we need of these jaldi cheezon hoga hogi honge kis finish finishing finished run running out low about to are is be will soon going on in ho hone raha rahe rahi wala wale wali "
    "hai hain gaya gaye jaldi jayega jayenge kam pad bacha show tell me batao dikhao the my our dukaan mein ka ki ke sab abhi aaj now right".split()
)
_DRAWER_TALK = frozenset(
    "how much what whats is should be there in the my our cash money amount total drawer till galla galle gale mein kitna kitni kitne paisa paise "
    "rupaye rupees nakad hai hain hona hoga chahiye right now today aaj abhi ka ke ki batao dikhao show tell me expected".split()
)


def asks_running_out(text: str) -> bool:
    return bool(re.search(_RUN_OUT, text)) and set(words(text)) <= _RUN_OUT_TALK


def asks_what_to_order(text: str) -> bool:
    return bool(re.search(r"\bmang[wv]?a\w*\b", text)) and set(words(text)) <= _RUN_OUT_TALK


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


def previous_subset(text: str) -> Optional[int]:
    """'Only the top two of those', 'inmein se upar ke do': how many to keep of the products just shown."""
    said = words(text)
    allowed = set("only just sirf bas keep show the top first of those them these from please in un inmein unmein inme unme inka inki unka unki se upar ke ka ki wale wala "
                  "pehle pehla shuru dikhao batao rakho ones items products cheez cheezein maal ji and aur".split())
    # "Top 5 products batao" names its own list. With goods named, only a word that points back means the list just shown.
    points_back = set("only just sirf bas of those them these from in un inmein unmein inme unme inka inki unka unki".split())
    if {"items", "products", "cheez", "cheezein", "maal"} & set(said) and not points_back & set(said):
        return None
    counts = [w for w in said if w not in allowed]
    if len(counts) != 1 or not re.fullmatch(_NUM, counts[0]) or not {"top", "first", "upar", "pehle", "pehla", "shuru"} & set(said):
        return None
    return max(1, int(number(counts[0])))


# ── Corrections to the open draft ─────────────────────────────────────
_NO = r"(?:nahi|nahin|na|no|nope|arre|are|oops|sorry|galat|wrong|(?:i\s+)?mean[t]?|matlab|balki)"
_MONEY = r"(?:rs\.?|₹|rupaye|rupay|rupees|inr)"
_OK = r"(?:theek\s+hai|thik\s+hai|ok|okay|haan|han|accha|acha|chalo)"
_TAIL = r"(?:\s+(?:likho|likh\s+do|karo|kar\s+do|hai|hain|tha|the|hoga|chahiye|please|ji))*"


def correction(text: str) -> Optional[Dict[str, float]]:
    """'Nahi, 350' -> {'to': 350}; 'do ki jagah teen' and '2 nahi 3' -> {'from': 2, 'to': 3}."""
    s = re.sub(r"(?<=\d),(?=\d\d\d?(?!\d))", "", text.lower())  # 5,000 and 1,25,000
    s = re.sub(r"[,.!?।]+(?=\s|$)", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    m = re.fullmatch(rf"(?:{_OK}\s+)?{_NUM}\s+(?:{_MONEY}\s+)?(?:kar\s+do|kardo|karo|kar\s+dijiye|kar\s+dena|kar\s+lo)", s)
    if m:  # "theek hai, 1250 kar do": a new value for the open entry
        return {"to": number(m.group(1))}
    m = re.fullmatch(rf"(?:{_NO}\s+)?{_NUM}\s+(?:ki\s+jagah|ke\s+badle|nahi|nahin|not)\s+(?:{_MONEY}\s*)?{_NUM}(?:\s*{_MONEY})?{_TAIL}", s)
    if m:
        return {"from": number(m.group(1)), "to": number(m.group(2))}
    m = re.fullmatch(rf"(?:{_NUM})\s+instead\s+of\s+(?:{_NUM})", s)
    if m:
        return {"from": number(m.group(2)), "to": number(m.group(1))}
    m = re.fullmatch(rf"{_NO}(?:\s+{_NO})*\s+(?:make\s+it\s+|it\s+was\s+|it\s+is\s+|it'?s\s+|should\s+be\s+)?(?:{_MONEY}\s*)?{_NUM}(?:\s*{_MONEY})?{_TAIL}", s)
    return {"to": number(m.group(1))} if m else None


_ORDINALS = {"first": 1, "pehla": 1, "pehle": 1, "pehli": 1, "second": 2, "doosra": 2, "dusra": 2, "doosre": 2, "third": 3, "teesra": 3, "fourth": 4, "chautha": 4,
             "last": -1, "aakhri": -1, "akhri": -1}
_ORD = "(" + "|".join(_ORDINALS) + ")"
_THING = r"(?:\s+(?:one|item|line|wala|wale|wali|maal|cheez|ko|ka|ki|ke))*"
_UNIT = r"(?:\s*(?:kilo|kg|kilos|gram|litres?|ltr|packets?|pack|pcs|pieces?|dozen|darjan))?"
_SET = r"(?:make|change|set|update)\s+(?:the\s+)?"
_DO_IT = r"(?:\s+(?:kar\s+do|karo|kariye|kar\s+lo|bana\s+do|banao|rakho|rakh\s+do|please|ji))"
_IT = {"it", "that", "this", "usko", "isko", "use", "ise", "woh", "yeh", "iska", "uska"}
_AMOUNT_WORDS = {"amount", "rakam", "paise", "udhaar"}


def line_change(text: str) -> Optional[Dict[str, Any]]:
    """
    A change to one named line: {'line': 2, 'quantity': 6}, {'item': 'onion', 'quantity': 3}, or either with 'remove'.
    Neither 'line' nor 'item' means the line spoken about last. `text` has its numbers written as digits.
    """
    s = re.sub(r"\s+", " ", re.sub(r"[,.!?।]+(?=\s|$)", " ", text.lower())).strip()
    s = re.sub(rf"^(?:{_NO}\s+)+", "", s)
    m = re.fullmatch(rf"{_SET}{_ORD}{_THING}\s+(?:to\s+)?{_NUM}{_UNIT}", s) or re.fullmatch(rf"(?:the\s+)?{_ORD}{_THING}\s+{_NUM}{_UNIT}{_DO_IT}", s)
    if m:
        return {"line": _ORDINALS[m.group(1)], "quantity": number(m.group(2))}
    m = (re.fullmatch(rf"(?:remove|delete|drop|take\s+off)\s+(?:the\s+)?{_ORD}{_THING}", s)
         or re.fullmatch(rf"(?:take\s+)?(?:the\s+)?{_ORD}{_THING}\s+(?:off|out|hatao|hata\s+do|nikaalo|nikaal\s+do|nikalo|nikal\s+do)", s))
    if m:
        return {"line": _ORDINALS[m.group(1)], "remove": True}
    name = r"([a-z\u0900-\u097f][a-z0-9\u0900-\u097f\s-]{1,28}?)"
    m = re.fullmatch(rf"{_SET}{name}\s+(?:to\s+)?{_NUM}{_UNIT}", s) or re.fullmatch(rf"{name}(?:\s+(?:ko|ki\s+matra))?\s+{_NUM}{_UNIT}{_DO_IT}", s)
    if m:
        said = m.group(1).strip()
        if said in _AMOUNT_WORDS:
            return {"amount": number(m.group(2))}
        if re.search(r"\b(?:bill|khata|khate|udhaar|jama|ne|ka|ke|ki|rs|rupaye)\b", said):
            return None
        return {"quantity": number(m.group(2)), **({} if said in _IT else {"item": said})}
    m = (re.fullmatch(rf"(?:remove|delete|drop|take\s+off)\s+(?:the\s+)?{name}", s) or re.fullmatch(rf"take\s+(?:the\s+)?{name}\s+(?:off|out)", s)
         or re.fullmatch(rf"{name}(?:\s+ko)?\s+(?:hatao|hata\s+do|hataiye|nikaalo|nikaal\s+do|nikalo|nikal\s+do|remove\s+kar(?:o|\s+do))", s))
    if m and m.group(1).strip() not in _IT | {"bill", "entry", "cart", "pichli entry", "last entry"} and not re.search(r"\b(?:pdf|excel|csv|report|print|bill|list)\b", m.group(1)):
        return {"item": m.group(1).strip(), "remove": True}
    return None


def other_customer(text: str) -> Optional[str]:
    """'Meenakshi ka likhna tha', 'I meant Meenakshi': the entry on the form belongs to someone else."""
    s = re.sub(r"\s+", " ", re.sub(r"[,.!?।]+(?=\s|$)", " ", text.lower())).strip()
    s = re.sub(rf"^(?:{_NO}\s+)*", "", s) if re.search(rf"^{_NO}\b", s) else s
    name = r"([^\W\d_][^\d,.]{1,28}?)"
    m = re.fullmatch(rf"{name}\s+(?:ji\s+)?(?:ka|ke|ki)\s+(?:naam\s+)?(?:likhna|naam|khata|udhaar|jama)?\s*(?:hai|tha|thi)", s)
    if not m and re.match(rf"^(?:sorry\s+|no\s+)*i\s+meant?\s+", text.lower()):
        m = re.fullmatch(name, s)
    return m.group(1).strip() if m else None


_ADD_TO_BILL = re.compile(
    r"\b(?:bill|parchi|cart)\s+(?:mein|me|main|par|pe)\b|\b(?:on|in|into|to)\s+(?:(?:the|this|my)\s+)?(?:bill|cart)\b|\bbill\s+(?:banao|bana\s+do|banaiye|bana\s+lo)\b"
)
_NOT_ADDING = re.compile(r"\b(?:kitn\w*|kaun\w*|kya|kab|kahan|kaise|how|what|which|who|when|where|why|is|are|did|does|kholo|open|show|dikha\w*|kharcha|bijli|print|cancel|hata\w*|remove|delete|return|wapas)\b")


def adds_to_bill(text: str, bill_open: bool = False) -> bool:
    """`bill_open`: while a bill is being made, "ek sabun bhi jodo" is about that bill."""
    put = re.search(r"\b(?:add|put|jodo|jodiye|daalo|dalo|daaliye|(?:jod|daal|dal)\s+do)\b", text)
    # "Do sabun daal do": a count, goods and "put" ask for a bill line even before a bill is open. It is only a draft.
    counted = re.match(r"^(?:\d+(?:\.\d+)?|ek|do|teen|char|chaar|paanch|aadha|adha|dedh|dhai|paav|one|two|three|four|five)\s+[a-z]", text)
    says_so = _ADD_TO_BILL.search(text) or (put and (bill_open or (counted and re.search(r"(?:daal|dal|jod)\w*(?:\s+do)?\s*$", text))))
    return bool(says_so) and not _NOT_ADDING.search(text)
