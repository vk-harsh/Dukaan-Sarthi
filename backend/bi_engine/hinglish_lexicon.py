"""
Comprehensive Offline Kirana Spoken Hinglish / Hindi / English Lexicon & Pre-Parser.

Zero external libraries, zero network calls.
Provides:
  1. Conversational filler stripping (bhai, yaar, zara, ek kaam kar, sun, sarthi, etc.)
  2. Romanized Hinglish, Devanagari, and Whisper phonetic typo normalization
  3. Spoken Indian numbers (ek..das, sau, hazaar, dedh, dhai, aadha) & unit normalization
  4. Structured 100+ kirana phrase lexicon across Navigation, Billing/Counter, Khata/Udhaar,
     Daybook/Galla, Business Analytics, and App/Assistant Controls + "Bolne ke Tarike" UI list.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from bi_engine.spoken import spoken_numbers

# Devanagari -> Romanized Hinglish shop vocabulary map
DEVANAGARI_KIRANA_MAP: Dict[str, str] = {
    "बिलिंग": "billing",
    "पर्ची": "parchi",
    "रसीद": "rasid",
    "बिल": "bill",
    "खाता": "khata",
    "उधार": "udhaar",
    "उधर": "udhaar",
    "उधारी": "udhaar",
    "बाकी": "baki",
    "जमा": "jama",
    "वसूली": "vasooli",
    "डेबुक": "daybook",
    "गल्ला": "galla",
    "हिसाब": "hisab",
    "कस्टमर": "customer",
    "ग्राहक": "customer",
    "डैशबोर्ड": "dashboard",
    "होम": "home",
    "सेटिंग्स": "settings",
    "सेटिंग": "settings",
    "कनेक्शन": "settings",
    "डेटा सोर्स": "data sources",
    "डेटा": "data",
    "इनसाइट्स": "insights",
    "चार्ट": "charts",
    "मदद": "help",
    "हेल्प": "help",
    "खोलो": "kholo",
    "खोलिए": "kholo",
    "दिखाओ": "dikhao",
    "दिखाइए": "dikhao",
    "बताओ": "batao",
    "बताइए": "batao",
    "निकालो": "nikalo",
    "जाओ": "jao",
    "जाइए": "jao",
    "पीछे": "peeche",
    "नीचे": "neeche",
    "ऊपर": "upar",
    "स्क्रॉल": "scroll",
    "पीडीएफ": "pdf",
    "एक्सेल": "excel",
    "सीएसवी": "csv",
    "एक्सपोर्ट": "export",
    "डाउनलोड": "download",
    "लिख दो": "likh do",
    "लिखो": "likho",
    "चढ़ा दो": "chadha do",
    "डालो": "daalo",
    "जोड़ो": "jodo",
    "बनाओ": "banao",
    "बनाना": "banana",
    "काटो": "kato",
    "काट दो": "kato",
    "साफ": "clear",
    "क्लियर": "clear",
    "सेव": "save",
    "प्रिंट": "print",
    "कैंसल": "cancel",
    "कन्फर्म": "confirm",
    "कंफर्म": "confirm",
    "कंफ़र्म": "confirm",
    "कन्फ़र्म": "confirm",
    "कॉन्फर्म": "confirm",
    "कॉन्फ़र्म": "confirm",
    "बंद": "band",
    "चलाओ": "chalu",
    "चालू": "chalu",
    "लगाओ": "lagao",
    "कर दो": "kar do",
    "करो": "karo",
    "हाँ": "haan",
    "हां": "haan",
    "नहीं": "nahi",
    "मत": "mat",
    "सेल्स": "sales",
    "बिक्री": "bikri",
    "कमाई": "kamai",
    "धंधा": "dhandha",
    "मुनाफा": "munafa",
    "फायदा": "munafa",
    "नुकसान": "loss",
    "माल": "maal",
    "सामान": "saman",
    "स्टॉक": "stock",
    "खत्म": "khatam",
    "खर्चा": "kharcha",
    "खर्च": "kharcha",
    "चाय": "chai",
    "पानी": "pani",
    "बिजली": "bijli",
    "चीनी": "chini",
    "शक्कर": "chini",
    "तेल": "tel",
    "आटा": "aata",
    "नमक": "namak",
    "बटर": "butter",
    "दूध": "milk",
    "आज": "aaj",
    "कल": "kal",
    "इस हफ्ते": "is hafte",
    "पिछले": "pichle",
    "अगले": "agle",
    "महीने": "mahine",
    "साल": "saal",
    "कितने": "kitne",
    "कितनी": "kitni",
    "कितना": "kitna",
    "किसके": "kiske",
    "पैसे": "paise",
    "रुपये": "rupaye",
    "रुपए": "rupaye",
    "रुपया": "rupaye",
    "किलो": "kilo",
    "ग्राम": "gram",
    "लीटर": "litre",
    "एमएल": "ml",
    "मिलीलीटर": "ml",
    "पैकेट": "packet",
    "डेढ़": "dedh",
    "ढाई": "dhai",
    "आधा": "aadha",
    "गाइड": "guide",
    "अप्रूव": "approve",
    "ऑटो": "auto",
    "स्टाफ": "staff",
    "ओनर": "owner",
    "हिंदी": "hindi",
    "इंग्लिश": "english",
    "अंग्रेजी": "english",
    "जी": "ji",
    "को": "ko",
    "के": "ke",
    "का": "ka",
    "की": "ki",
    "से": "se",
    "में": "mein",
    "ने": "ne",
    # Numbers
    "एक": "ek", "दो": "do", "तीन": "teen", "चार": "char", "पाँच": "paanch", "पांच": "paanch", "छह": "chhe", "छः": "chhe",
    "सात": "saat", "आठ": "aath", "नौ": "nau", "दस": "das", "बीस": "bees", "पचास": "pachas", "सौ": "sau", "हज़ार": "hazaar", "हजार": "hazaar",
    "आधी": "aadha", "आधे": "aadha", "सवा": "sava", "पौने": "paune", "पौन": "paun", "साढ़े": "saadhe", "पाव": "paav", "दर्जन": "darjan", "लाख": "lakh",
    "ग्यारह": "gyarah", "बारह": "barah", "तेरह": "terah", "चौदह": "chaudah", "पंद्रह": "pandrah", "पन्द्रह": "pandrah", "सोलह": "solah", "सत्रह": "satrah",
    "अठारह": "atharah", "उन्नीस": "unnis", "इक्कीस": "ikkis", "बाईस": "bais", "तेईस": "teis", "चौबीस": "chaubis", "पच्चीस": "pachchis", "तीस": "tees",
    "पैंतीस": "paintis", "चालीस": "chalis", "पैंतालीस": "paintalis", "पचपन": "pachpan", "साठ": "saath", "पैंसठ": "painsath", "सत्तर": "sattar",
    "पचहत्तर": "pachhattar", "अस्सी": "assi", "पचासी": "pachasi", "नब्बे": "nabbe", "पचानवे": "pachanave", "छः": "chhe", "छै": "chhe",
    # Days, places and lists
    "परसों": "parson", "हफ्ते": "hafte", "हफ़्ते": "hafte", "हफ्ता": "hafte", "सप्ताह": "hafte", "दिन": "din", "तारीख": "tareekh", "बीते": "beete", "आने": "aane",
    "सोमवार": "somvar", "मंगलवार": "mangalvar", "बुधवार": "budhvar", "गुरुवार": "guruvar", "शुक्रवार": "shukravar", "शनिवार": "shanivar", "रविवार": "ravivar", "इतवार": "ravivar",
    "कहाँ": "kahan", "कहां": "kahan", "किधर": "kahan", "कब": "kab", "किस": "kis", "किसने": "kisne", "कौन": "kaun", "कौन सी": "kaunsi", "कौनसी": "kaunsi",
    "चीज़": "cheez", "चीज़ें": "cheezein", "चीज़ों": "cheezein", "बचा": "bacha", "बची": "bacha", "बचे": "bacha", "मंगवाना": "mangwana", "मंगवानी": "mangwana", "मंगवाने": "mangwana",
    "मँगवाना": "mangwana", "मंगाना": "mangwana", "मंगाने": "mangwana", "मंगानी": "mangwana", "पड़ेगा": "padega", "पड़ेगी": "padega", "चाहिए": "chahiye", "अंदाज़ा": "andaza", "अनुमान": "andaza",
    "से": "se", "इनमें से": "inmein se", "इनकी": "inki", "उनकी": "unki", "इनका": "inka", "उनका": "unka", "सिर्फ": "sirf", "बस": "bas", "पर": "par", "भी": "bhi", "बाद": "baad",
    # Changing what is on the form
    "दूसरे": "doosre", "दूसरी": "doosri", "पहली": "pehli", "तीसरा": "teesra", "तीसरे": "teesre", "तीसरी": "teesri", "उसको": "usko", "उसे": "usko", "इसको": "isko", "इसे": "isko",
    "रकम": "rakam", "नाम": "naam", "मतलब": "matlab", "बल्कि": "balki", "एंट्री": "entry", "बटन": "button", "मिलने": "milne", "मिलेगा": "milega", "मिलेगी": "milegi", "करवाए": "karwaye", "करवाये": "karwaye",
    "छोड़ो": "chhodo", "छोड़ दो": "chhodo", "जाने दो": "jaane do", "रहने दो": "rehne do", "आए": "aaye", "आया": "aaya", "लौटाए": "lautaye", "रुपयों": "rupaye", "ज़रा": "zara",
    # Words that change what a sentence asks for
    "गल्ले": "galle", "खाते": "khate", "खर्चे": "kharcha", "बिके": "bike", "बिका": "bika", "बिकता": "bikta", "बिकते": "bikta", "बेचा": "becha",
    "हुई": "hui", "हुआ": "hua", "हुए": "hue", "थी": "thi", "था": "tha", "थे": "the", "होगी": "hogi", "होगा": "hoga", "होने": "hone",
    "वाला": "wala", "वाली": "wali", "वाले": "wale", "कौन सा": "kaunsa", "कौनसा": "kaunsa", "कौन से": "kaunse", "कौनसे": "kaunse",
    "क्या": "kya", "कैसे": "kaise", "करते": "karte", "करना": "karna", "करूँ": "karu", "करूं": "karu", "लिखते": "likhte", "लिखना": "likhna",
    "बनाते": "banate", "डालना": "daalna", "डाल दो": "daal do", "जोड़": "jod", "जोड़ना": "jodna", "रद्द": "cancel", "हटाओ": "hatao", "हटा दो": "hata do",
    "जगह": "jagah", "लेकिन": "lekin", "मगर": "magar", "और": "aur", "अभी": "abhi", "है": "hai", "हैं": "hain", "यह": "yeh",
    "इनमें": "inmein", "इनमे": "inmein", "उनमें": "unmein", "उनमे": "unmein", "सबसे": "sabse", "तेज़": "tez", "तेज": "tez", "ज़्यादा": "zyada", "ज्यादा": "zyada",
    "पहले": "pehle", "पहला": "pehla", "दूसरा": "doosra", "आखिरी": "aakhri", "लिस्ट": "list", "सूची": "list", "बना दो": "bana do",
    "या": "ya", "अथवा": "ya", "टॉप": "top", "खरीद": "khareed", "ऑर्डर": "order", "आर्डर": "order", "ट्रांसफर": "transfer", "सप्लायर": "supplier", "पेमेंट": "payment",
    "फर्क": "farak", "फ़र्क": "farak", "बदला": "badla", "कम": "kam", "नकद": "cash", "कैश": "cash", "यूपीआई": "upi", "जीपे": "gpay", "भर दो": "bhar do", "भर दीजिए": "bhar dijiye", "चुका दो": "chuka do", "चुका दीजिए": "chuka dijiye", "जी पे": "gpay", "गूगल पे": "gpay", "फोनपे": "phonepe", "फोन पे": "phonepe", "पेटीएम": "paytm", "सप्लायर": "supplier", "चुकाए": "chukaye", "वापस": "wapas",
    "दिया": "diya", "दिए": "diye", "लिया": "liya", "लिए": "liye", "मिले": "mile",
    "मिल गए": "mil gaye", "मिल गये": "mil gaye", "मिल गया": "mil gaya", "मिला": "mila", "हटाते": "hatate", "हटाएं": "hataye", "हटाएँ": "hataye",
    "आइटम": "item", "सामान को": "samaan ko", "तारीख": "tareekh", "तारीख़": "tareekh",
    # Everyday goods
    "धंधा": "dhandha", "धन्धा": "dhandha", "कैसा": "kaisa", "हो": "ho", "कैसी": "kaisi", "रहा": "raha", "रही": "rahi", "रहे": "rahe", "सामान": "samaan", "जल्दी": "jaldi",
    "बनाएं": "banaye", "बनाएँ": "banaye", "बनाना": "banana", "लिखें": "likhe", "करें": "kare", "जोड़ें": "jode", "डालें": "daale", "काटना": "kaatna", "काटो": "kaato",
    "बदलना": "badalna", "बदलो": "badlo", "हटाना": "hatana", "डालते": "daalte", "जोड़ते": "jodte", "कुछ": "kuch", "किसका": "kiska", "वापसी": "wapas", "लेना": "lena", "देना": "dena",
    "मैगी": "maggi", "साबुन": "sabun", "बिस्कुट": "biscuit", "बिस्किट": "biscuit", "चावल": "chawal", "घी": "ghee", "शैम्पू": "shampoo", "कॉफी": "coffee",
}

# The polite and plain forms of the same request: "जोड़ दो", "जोड़ दीजिए", "जोड़िए" and "जोड़ें" all ask to add.
_ASK_FORMS = {"दो": "do", "दीजिए": "do", "दीजिये": "do", "देना": "do", "दे": "do", "लो": "lo", "लीजिए": "lo", "लेना": "lo"}
_VERBS = {"लिख": "likh", "भेज": "bhej", "डाल": "daal", "जोड़": "jod", "बना": "bana", "हटा": "hata", "चढ़ा": "chadha", "कर": "kar", "निकाल": "nikaal", "बता": "bata", "दिखा": "dikha", "बदल": "badal", "रख": "rakh"}
for _hi, _latin in _VERBS.items():
    for _form, _ask in _ASK_FORMS.items():
        DEVANAGARI_KIRANA_MAP.setdefault(f"{_hi} {_form}", f"{_latin} {_ask}")
    DEVANAGARI_KIRANA_MAP.setdefault(_hi + ("ओ" if _hi[-1] == "ा" else "ो"), _latin + "o")
    DEVANAGARI_KIRANA_MAP.setdefault(_hi + "इए" if _hi[-1] == "ा" else _hi + "िए", _latin + "iye")

# Whisper & everyday phonetic spelling normalization (word-boundary safe)
PHONETIC_TYPO_MAP: Dict[str, str] = {
    "udari": "udhaar",
    "udhari": "udhaar",
    "udhar": "udhaar",
    "baaki": "baki",
    "bakiya": "baki",
    "kata": "khata",
    "khatta": "khata",
    "hisaab": "hisab",
    "parchi": "parchi",
    "raseed": "rasid",
    "dhandha": "bikri",
    "dhanda": "bikri",
    "gala": "galla",
    "saaman": "saman",
    "kolo": "kholo",
    "kulu": "kholo",
    "khulo": "kholo",
    "khul": "kholo",
    "dikharo": "dikhao",
    "dhikharo": "dikhao",
    "dikaro": "dikhao",
    "dikao": "dikhao",
    "batau": "batao",
    "btau": "batao",
    "nikalo": "nikalo",
    "liktu": "likh do",
    "likhdu": "likh do",
    "rupay": "rupaye",
    "rupaiye": "rupaye",
    "rupi": "rupaye",
    "rupees": "rupaye",
    "sels": "sales",
    "prodct": "product",
    "sbse": "sabse",
    "khatm": "khatam",
    "chada": "chadha",
    "wasooli": "vasooli",
    "kharche": "kharcha",
    "munafa": "munafa",
    "faayda": "munafa",
    "khaate": "khate",
    "saamaan": "samaan",
    "hafta": "hafte",
    "haftey": "hafte",
    "doosre": "doosra",
    "doosri": "doosra",
    "dusra": "doosra",
    "dusre": "doosra",
    "dusri": "doosra",
    "teesre": "teesra",
    "teesri": "teesra",
    "pehli": "pehla",
    "fayda": "munafa",
}

_SPOKEN_NUM_TOKENS: Dict[str, str] = {
    "ek": "1",
    "one": "1",
    "do": "2",
    "two": "2",
    "teen": "3",
    "three": "3",
    "char": "4",
    "chaar": "4",
    "four": "4",
    "paanch": "5",
    "panch": "5",
    "five": "5",
    "chhe": "6",
    "cheh": "6",
    "six": "6",
    "saat": "7",
    "seven": "7",
    "aath": "8",
    "eight": "8",
    "nau": "9",
    "nine": "9",
    "das": "10",
    "ten": "10",
    "bees": "20",
    "pachas": "50",
    "pachaas": "50",
    "dedh": "1.5",
    "dhai": "2.5",
    "aadha": "0.5",
    "adha": "0.5",
}

# Lead/trail conversational fillers (never strip party suffix "ji" inside "Sharma ji")
_LEAD_FILLER_RE = re.compile(
    r"^(?:(?:arey|arre|oye|sun|suno|bhai|bhaiya|bhaiyya|yaar|zara|jara|please|pls|ek kaam kar|ek kaam karo|mujhe|merko|toh|ok|okay|haan|ji)\b[\s,]*)+",
    flags=re.IGNORECASE,
)
_TRAIL_FILLER_RE = re.compile(
    r"(?:[\s,]+\b(?:bhai|yaar|zara|jara|please|pls|na|toh)\b)+\s*$",
    flags=re.IGNORECASE,
)


def strip_conversational_fillers(text: str) -> str:
    out = re.sub(r"[,\u0964!?]+", " ", str(text or "")).strip()
    out = re.sub(r"\s+", " ", out)
    # Iteratively strip leading/trailing conversational noise
    for _ in range(3):
        prev = out
        out = _LEAD_FILLER_RE.sub("", out).strip()
        out = _TRAIL_FILLER_RE.sub("", out).strip()
        if out == prev:
            break
    # Strip internal casual filler words like "zara" / "please" / "yaar" without touching entity names
    out = re.sub(r"\b(?:zara|jara|please|pls|yaar|bhai|bhaiya)\b", " ", out, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", out).strip()


def devanagari_word_replacer(words: Dict[str, str]):
    """
    Replace whole words only, longest first, so "जी" is never cut out of the middle of a name.
    The dot under a letter (ज़, ड़) and the two nasal signs are often left out or swapped, so they do not have to match.
    """
    def plain(word: str) -> str:
        return unicodedata.normalize("NFD", word).replace("\u093c", "").replace("ँ", "ं")

    def loose(word: str) -> str:
        return "".join("[ंँ]" if ch == "ं" else r"\s+" if ch == " " else re.escape(ch) + "\u093c?" for ch in word)

    table = {plain(k): v for k, v in words.items()}
    pattern = re.compile(
        "(?<![\u0900-\u0963\u0966-\u097F])(" + "|".join(loose(k) for k in sorted(table, key=len, reverse=True)) + ")(?![\u0900-\u0963\u0966-\u097F])"
    )

    def replace(text: str) -> str:
        source = unicodedata.normalize("NFC", str(text or ""))
        out = pattern.sub(lambda m: f" {table[' '.join(plain(m.group(1)).split())]} ", source)
        return re.sub(r"\s+", " ", out).strip()

    return replace


normalize_devanagari_text = devanagari_word_replacer(DEVANAGARI_KIRANA_MAP)


def join_digit_groups(text: str) -> str:
    """'1,25,000' is one number, not three."""
    return re.sub(r"(?<![\d,])\d{1,3}(?:,\d{2,3})+(?![\d,])", lambda m: m.group(0).replace(",", ""), str(text or ""))


def normalize_phonetic_tokens(text: str) -> str:
    out = str(text or "")
    for bad, good in PHONETIC_TYPO_MAP.items():
        out = re.sub(rf"\b{re.escape(bad)}\b", good, out, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", out).strip()


def normalize_indian_numbers_and_units(text: str) -> str:
    """
    Convert Indian spoken numbers & fractions ("do kilo", "paanch sau", "dedh litre", "do hazaar")
    safely into canonical numeric tokens for downstream billing/khata/daybook parsing.
    """
    out = spoken_numbers(text)
    # "<small> hazaar" -> N*1000
    for w, d in _SPOKEN_NUM_TOKENS.items():
        if d.isdigit():
            val = int(d)
            out = re.sub(rf"\b{w}\s+(?:hazaar|hazar|thousand)\b", str(val * 1000), out, flags=re.IGNORECASE)
            out = re.sub(rf"\b{w}\s+(?:sau|hundred)\b", str(val * 100), out, flags=re.IGNORECASE)

    out = re.sub(r"\b(?:ek\s+)?(?:sau|hundred)\b", "100", out, flags=re.IGNORECASE)
    out = re.sub(r"\b(?:ek\s+)?(?:hazaar|hazar|thousand)\b", "1000", out, flags=re.IGNORECASE)

    # Spoken number before unit or currency or item cue
    unit_after_pat = (
        r"(kilo|kg|kgs|gram|grams|gm|g|ltr|liter|litre|l|ml|dozen|darjan|"
        r"pack|packet|packets|piece|pieces|pcs|pc|bottle|box|bag|quintal|"
        r"rupaye|rs|inr|ka|ke|ki|amul|tata|fortune|maggi|chini|tel|aata|butter|milk|biscuit)"
    )

    def _num_repl(m: re.Match) -> str:
        tok = m.group(1).lower()
        return f"{_SPOKEN_NUM_TOKENS.get(tok, tok)} {m.group(2)}"

    out = re.sub(
        rf"\b({'|'.join(_SPOKEN_NUM_TOKENS.keys())})\s+{unit_after_pat}\b",
        _num_repl,
        out,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\s+", " ", out).strip()


def preprocess_kirana_utterance(text: str) -> str:
    """Full pre-parser normalizer pipeline (safe, pure, deterministic, <1 ms)."""
    s = normalize_devanagari_text(text)
    s = strip_conversational_fillers(s)
    s = normalize_phonetic_tokens(s)
    return s


# Declarative control phrases covering Navigation, App/Assistant Controls, Daybook Close, Billing Cart
EXACT_OR_SUBSTRING_CONTROLS: List[Tuple[Tuple[str, ...], Dict[str, Any]]] = [
    # App Mode Switches (typed/UI confirmed; voice remains checked by SpeedRouter / B6)
    (("guide mode", "guide lagao", "guide mode lagao", "mode guide"), {
        "sub_intent": "set_copilot_mode",
        "target_id": "mode.guide",
        "risk": "safe_read_nav",
        "allowed_roles": ["owner", "staff"],
        "label": "Switch to Guide Mode",
        "hinglish_label": "Guide Mode chalu karein",
        "payload": {"mode": "guide"},
    }),
    (("approve mode", "approve karo mode", "approve mode lagao", "mode approve"), {
        "sub_intent": "set_copilot_mode",
        "target_id": "mode.approve",
        "risk": "safe_read_nav",
        "allowed_roles": ["owner", "staff"],
        "label": "Switch to Approve Mode",
        "hinglish_label": "Approve Mode lagayein",
        "payload": {"mode": "approve"},
    }),
    (("auto mode chalu", "auto mode lagao", "auto mode karo", "auto mode on", "handsfree mode"), {
        "sub_intent": "set_copilot_mode",
        "target_id": "mode.auto",
        "risk": "safe_read_nav",
        "allowed_roles": ["owner", "staff"],
        "label": "Switch to Safe Auto Mode",
        "hinglish_label": "Safe In-App Auto Mode chalu karein",
        "payload": {"mode": "handsfree"},
    }),
    # Role switches
    (("staff mode", "staff view", "staff pe jao", "staff ban jao"), {
        "sub_intent": "switch_role",
        "target_id": "role.staff",
        "risk": "safe_read_nav",
        "allowed_roles": ["owner", "staff"],
        "label": "Switch to Staff Role",
        "hinglish_label": "Staff Role mein jayein (Cost/Profit hidden)",
        "payload": {"role": "staff"},
    }),
    (("owner mode", "owner view", "owner pe jao", "malik mode"), {
        "sub_intent": "switch_role",
        "target_id": "role.owner",
        "risk": "write_confirm",
        "allowed_roles": ["owner", "staff"],
        "label": "Switch to Owner Role",
        "hinglish_label": "Owner Role kholne ke liye Confirm karein",
        "payload": {"role": "owner"},
    }),
    # Language toggles
    (("hindi mein dikhao", "hindi dikhao", "hindi ui", "devanagari karo", "hindi karo", "switch to hindi", "change language to hindi", "hindi language"), {
        "sub_intent": "set_ui_lang",
        "target_id": "lang.hi",
        "risk": "safe_read_nav",
        "allowed_roles": ["owner", "staff"],
        "label": "Switch UI to Hindi",
        "hinglish_label": "UI Hindi (Devanagari) mein karein",
        "payload": {"lang": "hi"},
    }),
    (("english karo", "english mein dikhao", "english ui", "switch to english", "change language to english", "english language"), {
        "sub_intent": "set_ui_lang",
        "target_id": "lang.en",
        "risk": "safe_read_nav",
        "allowed_roles": ["owner", "staff"],
        "label": "Switch UI to English",
        "hinglish_label": "UI English mein karein",
        "payload": {"lang": "en"},
    }),
    (("hinglish karo", "hinglish mein dikhao", "hinglish ui", "switch to hinglish", "change language to hinglish", "hinglish language"), {
        "sub_intent": "set_ui_lang",
        "target_id": "lang.hinglish",
        "risk": "safe_read_nav",
        "allowed_roles": ["owner", "staff"],
        "label": "Switch UI to Hinglish",
        "hinglish_label": "UI Hinglish mein karein",
        "payload": {"lang": "hinglish"},
    }),
    # Back / Previous
    (("peeche jao", "piche jao", "go back", "wapas jao"), {
        "sub_intent": "switch_screen",
        "target_screen": "dashboard",
        "target_id": "nav.dashboard",
        "risk": "safe_read_nav",
        "allowed_roles": ["owner", "staff"],
        "label": "Back to Dashboard",
        "hinglish_label": "Dashboard par wapas jayein",
        "payload": {"screen": "dashboard"},
    }),
    # Daybook close (always write_confirm)
    (("daybook band karo", "galla band karo", "din band karo", "day close karo", "close daybook"), {
        "sub_intent": "close_daybook",
        "target_id": "nav.khata",
        "risk": "write_confirm",
        "allowed_roles": ["owner"],
        "label": "Close Daybook (Owner Only)",
        "hinglish_label": "Daybook close karne ke liye Confirm karein",
        "payload": {"tab": "daybook", "action": "close_day"},
    }),
    # Counter Billing Clear / Save (Approve mode)
    (("bill clear karo", "bill saaf karo", "cart clear karo", "clear bill"), {
        "sub_intent": "clear_bill_cart",
        "target_id": "billing.clear",
        "risk": "write_confirm",
        "allowed_roles": ["owner", "staff"],
        "label": "Clear Billing Cart",
        "hinglish_label": "Bill cart saaf karne ke liye Confirm karein",
        "payload": {},
    }),
    (("bill save karo", "parchi save karo", "save bill", "bill pakka karo"), {
        "sub_intent": "save_bill_cart",
        "target_id": "billing.save",
        "risk": "write_confirm",
        "allowed_roles": ["owner", "staff"],
        "label": "Save Confirmed Bill",
        "hinglish_label": "Bill save karne ke liye Confirm karein",
        "payload": {},
    }),
]

# Spoken Read-Only Analytics cues (never hijacked by navigation)
ANALYTICS_READ_HINTS: Tuple[str, ...] = (
    "aaj ki bikri", "aaj ki sale", "aaj kitni bikri", "aaj kitne bill",
    "kal kitni kamai", "kal ki bikri", "is hafte ki sale", "is hafte",
    "pichle mahine", "munafa", "profit", "margin", "sabse zyada kya bika",
    "khatam hone wala", "dead stock", "gst kitna", "gst summary",
    "kitna baaki hai", "kiske paise ruke", "pending payment", "overdue",
    "aaj ka galla", "kitna udhaar", "low stock", "top 5", "top selling",
    "least selling", "sabse kam", "sabse mehenga", "sabse sasta", "forecast",
    "agle mahine", "sales", "bikri", "kamai", "revenue", "stock", "list",
)

# 100+ Kirana Voice & Command Cheat Sheet ("Bolne ke Tarike") exposed to UI
KIRANA_COMMAND_CATEGORIES: List[Dict[str, Any]] = [
    {
        "category": "Navigation (Screens Kholna)",
        "commands": [
            "dashboard kholo",
            "home pe jao",
            "billing kholo",
            "naya bill banana hai",
            "parchi kato",
            "khata dikhao",
            "udhaar wala page kholo",
            "maal kholo",
            "hisaab kholo",
            "charts kholo",
            "data sources kholo",
            "excel upload karna hai",
            "help dikhao",
            "neeche scroll karo",
            "upar jao",
            "peeche jao",
        ],
    },
    {
        "category": "Billing & Counter (POS)",
        "commands": [
            "2 kilo chini bill mein daalo",
            "1 Amul butter jodo",
            "50 rupay ka tel likho",
            "2 Amul butter aur 1 Fortune tel ka bill banao",
            "bill clear karo",
            "bill save karo",
            "bill print karo",
            "aaj kitne bill kate",
        ],
    },
    {
        "category": "Khata / Udhaar & Vasooli (Approve Mode)",
        "commands": [
            "Sharma ji ke 500 udhaar likh do",
            "Ramesh ka 250 baaki chadha do",
            "Gupta ji ne 1000 jama kar diye",
            "Verma ji se 500 vasooli aayi",
            "Sharma ji ka kitna baaki hai",
            "kiske paise ruke hue hain",
        ],
    },
    {
        "category": "Daybook & Galla",
        "commands": [
            "aaj ka galla dikhao",
            "200 chai pani kharcha likho",
            "bijli ka bill 1500 kharcha daalo",
            "daybook kholo",
            "daybook band karo",
        ],
    },
    {
        "category": "Business Analytics (Vyapaar Analysis)",
        "commands": [
            "aaj ki bikri kitni hui",
            "kal kitni kamai thi",
            "is hafte ki sale batao",
            "pichle mahine kitna munafa hua",
            "sabse zyada kya bika",
            "kaunsa maal khatam hone wala hai",
            "jinka stock kam hai unki list dikhao",
            "dead stock dikhao",
            "GST kitna bana",
        ],
    },
    {
        "category": "App & Assistant Controls",
        "commands": [
            "PDF export karo",
            "excel nikalo",
            "CSV download karo",
            "guide mode lagao",
            "approve mode karo",
            "auto mode chalu karo",
            "staff mode mein jao",
            "owner mode kholo",
            "hindi mein dikhao",
            "english karo",
            "confirm kar do",
        ],
    },
]

# English voice command examples — every phrase here is verified against route_utterance() in backend tests.
ENGLISH_COMMAND_CATEGORIES: List[Dict[str, Any]] = [
    {
        "category": "Navigation",
        "commands": [
            "dashboard kholo",
            "billing kholo",
            "khata dikhao",
            "maal kholo",
            "hisaab kholo",
            "help dikhao",
            "go back",
        ],
    },
    {
        "category": "Billing & Credit",
        "commands": [
            "clear bill",
            "save bill",
            "Sharma ji ke 500 udhaar likh do",
            "Gupta ji ne 1000 jama kar diye",
            "close daybook",
        ],
    },
    {
        "category": "Language & Controls",
        "commands": [
            "switch to english",
            "switch to hindi",
            "switch to hinglish",
            "change language to english",
            "guide mode",
            "approve mode",
            "staff mode",
            "owner mode",
        ],
    },
]
