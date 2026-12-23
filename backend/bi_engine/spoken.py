"""Three things every sentence parser needs from spoken Hindi, Hinglish and English:

* `spoken_numbers`: "sava do sau" is 225, "saadhe teen sau" is 350, "one and a half kilos" is 1.5 kilos.
* `sounds_same`: whether a word in Devanagari and a word in Latin letters are the same word (पनीर and Paneer).
* `GOODS`: everyday words for one kind of goods (pyaaz, kanda and onion). Kinds only, never brands.

A number word on its own is left alone, because "do" is also "give" and "saath" is also "with".
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from functools import lru_cache
from typing import Dict, FrozenSet, List, Optional, Set, Tuple

# ── Numbers ───────────────────────────────────────────────────────────
_HINDI = """ek do teen char paanch chhe saat aath nau das gyarah barah terah chaudah pandrah solah satrah atharah unnis bees
ikkis bais teis chaubis pachchis chhabbis sattais atthais untis tees iktis battis taintis chautis paintis chhattis saintis adtis
untalis chalis iktalis bayalis taintalis chavalis paintalis chhiyalis saintalis adtalis unchas pachas ikyavan bavan tirpan chauvan
pachpan chhappan sattavan atthavan unsath saath iksath basath tirsath chausath painsath chhiyasath sadsath adsath unhattar sattar
ikhattar bahattar tihattar chauhattar pachhattar chhihattar satattar athattar unasi assi ikyasi bayasi tirasi chaurasi pachasi
chhiyasi satasi athasi navasi nabbe ikyanave banave tiranave chauranave pachanave chhiyanave sattanave atthanave ninyanave""".split()
_ENGLISH = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_ENGLISH_TENS = {w: 10 * n for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
SMALL: Dict[str, int] = {
    **{w: n for n, w in enumerate(_HINDI, 1)}, **{w: n for n, w in enumerate(_ENGLISH, 1)}, **_ENGLISH_TENS,
    "tin": 3, "chaar": 4, "panch": 5, "paach": 5, "chhah": 6, "chhey": 6, "cheh": 6, "baarah": 12, "pandra": 15, "pachis": 25, "pachees": 25, "chaalis": 40, "chalees": 40,
    "pachaas": 50, "pichhattar": 75, "pachattar": 75, "nabbey": 90,
}
_MULTIPLIER = {"sau": 100, "hundred": 100, "hazaar": 1000, "hazar": 1000, "thousand": 1000, "lakh": 100000, "lac": 100000}
_WHOLE_AND = {"dedh": 1.5, "derh": 1.5, "dhai": 2.5, "dhaai": 2.5, "adhai": 2.5, "aadha": 0.5, "adha": 0.5, "aadhi": 0.5, "aadhe": 0.5,
              "half": 0.5, "paav": 0.25, "pav": 0.25, "pao": 0.25, "quarter": 0.25, "paun": 0.75}
_MORE_OR_LESS = {"sava": 0.25, "sawa": 0.25, "savaa": 0.25, "paune": -0.25, "saadhe": 0.5, "sadhe": 0.5, "saade": 0.5, "sade": 0.5, "sarhe": 0.5}
UNITS = frozenset(
    "kilo kilos kg kgs kilogram kilograms gram grams gm gms g litre litres liter liters ltr l ml quintal dozen dozens darjan packet packets pack pkt "
    "piece pieces pcs pc bottle bottles box boxes bag bags rupaye rupay rupees rs inr".split()
)

MONEY = frozenset("rupaye rupay rupees rs inr".split())


def _value(word: str) -> Optional[float]:
    if re.fullmatch(r"\d+(?:\.\d+)?", word):
        return float(word)
    return float(SMALL[word]) if word in SMALL else None


def _show(n: float) -> str:
    return str(int(n)) if float(n).is_integer() else f"{n:.3f}".rstrip("0")


def _count(ws: List[str], i: int) -> Tuple[Optional[float], int]:
    """A number below 100, or one with a half or quarter in it: (value, index after it)."""
    at = lambda k: ws[k] if k < len(ws) else ""
    w = at(i)
    if w in _MORE_OR_LESS:
        base = _value(at(i + 1))
        if base is not None and base < 100:
            return base + _MORE_OR_LESS[w], i + 2
        return (1 + _MORE_OR_LESS[w], i + 1) if w not in ("saadhe", "sadhe", "saade", "sade", "sarhe") else (None, i)
    if w in _WHOLE_AND:
        return _WHOLE_AND[w], i + (2 if w in ("half", "quarter") and at(i + 1) in ("a", "an") else 1)
    if w in ("a", "an") and (at(i + 1) in _MULTIPLIER or at(i + 1) in ("dozen", "half", "quarter", "kilo", "litre", "packet")):
        return (_WHOLE_AND[at(i + 1)], i + 2) if at(i + 1) in _WHOLE_AND else (1.0, i + 1)
    base = _value(w)
    if base is None:
        return None, i
    if ws[i + 1:i + 4] == ["and", "a", "half"]:
        return base + 0.5, i + 4
    if w in _ENGLISH_TENS and at(i + 1) in _ENGLISH[:9]:
        return base + SMALL[at(i + 1)], i + 2
    return base, i + 1


def _amount(ws: List[str], i: int) -> Tuple[Optional[float], int]:
    """A count with its sau, hazaar or lakh, and what follows it: "do hazaar paanch sau"."""
    total, j, last = 0.0, i, float("inf")
    while True:
        start = j + 1 if last != float("inf") and j < len(ws) and ws[j] == "and" else j
        n, k = _count(ws, start)
        if n is None and start < len(ws) and ws[start] in _MULTIPLIER:
            n, k = 1.0, start
        if n is None:
            break
        scale = _MULTIPLIER.get(ws[k], 1) if k < len(ws) else 1
        if last == float("inf"):
            if scale == 1:
                return n, k
        elif scale >= last or (scale == 1 and (n >= last or not n.is_integer() or ws[start] == "do" or ws[start][0].isdigit() or (n < 10 and k < len(ws) and ws[k] in UNITS - MONEY))):
            break  # the next number is about something else: "do sau paanch kilo", "teen sau do" (give 300)
        total += n * scale
        j, last = (k + 1 if scale > 1 else k), scale
        if scale == 1:
            break
    return (total, j) if j > i else (None, i)


def spoken_numbers(text: str) -> str:
    """Write out-loud numbers as digits, wherever it is certain that they are numbers."""
    ws = re.findall(r"\d+(?:\.\d+)?|[^\W\d_]+(?:[\u0900-\u097f]*)|[^\w\s]|\S", str(text or ""))
    if not ws:
        return ""
    low = [w.lower() for w in ws]
    pieces, i, src = [], 0, str(text)
    ends: List[Tuple[int, int]] = []
    pos = 0
    for w in ws:
        s = src.index(w, pos)
        pos = s + len(w)
        ends.append((s, pos))
    done = 0
    while i < len(ws):
        n, j = _amount(low, i)
        sure = n is not None and (
            j - i > 1 or low[i] in _MULTIPLIER or low[i] in _WHOLE_AND or (j < len(ws) and low[j] in UNITS and not low[i][0].isdigit())
        ) and not (j - i == 1 and low[i] in ("half", "quarter", "pao", "pav", "sava", "paune") and (j >= len(ws) or low[j] not in UNITS))
        if sure:
            pieces += [src[done:ends[i][0]], _show(float(n or 0))]
            done, i = ends[j - 1][1], j
        else:
            i += 1
    return "".join(pieces) + src[done:]


# ── The same word in two scripts ──────────────────────────────────────
_CONSONANT = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ", "kkggnccjjnttddnttddnpfbbmyrlvSSshl"))
_SIGN: Dict[str, str] = {"ा": "ao", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "ृ": "ir", "े": "eia", "ै": "eia", "ो": "ou", "ौ": "oua", "ॉ": "oa", "ॅ": "ea", "ॆ": "e", "ॊ": "o"}
_VOWEL: Dict[str, str] = {"अ": "a", "आ": "ao", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ऋ": "ir", "ए": "eia", "ऐ": "eia", "ओ": "ou", "औ": "oua", "ऑ": "oa", "ऍ": "ea"}
_LATIN_VOWEL = {"a": "a", "e": "eia", "i": "i", "o": "ou", "u": "ua", "y": "i"}
Sound = Tuple[Tuple[str, ...], Tuple[FrozenSet[str], ...]]  # consonants, and the vowels that may stand around them


def _finish(cons: List[str], gaps: List[Set[str]]) -> Sound:
    out: List[str] = []
    between: List[Set[str]] = [gaps[0]]
    for c, gap in zip(cons, gaps[1:]):
        if out and c == out[-1] and "" in between[-1] and len(between[-1]) == 1:  # a doubled letter
            between[-1] = gap
            continue
        out.append(c)
        between.append(gap)
    for k in range(len(out) - 1):
        if out[k] in "nm" and out[k + 1] in "pb":
            out[k] = "n"
    return tuple(out), tuple(frozenset(g) for g in between)


@lru_cache(maxsize=4096)
def _sound_hindi(word: str) -> Sound:
    word = unicodedata.normalize("NFD", word).replace("\u093c", "")
    cons: List[str] = []
    gaps: List[Set[str]] = [{""}]
    for k, ch in enumerate(word):
        nxt = word[k + 1] if k + 1 < len(word) else ""
        if ch == "य" and k and not (nxt in _SIGN or nxt == "्") and (word[k - 1] in _SIGN or word[k - 1] in _VOWEL):
            gaps[-1] = (gaps[-1] | {"i"}) - {""}
        elif ch in _CONSONANT:
            cons.append(_CONSONANT[ch])
            gaps.append({"a", "e", "u", ""} if nxt else {""})  # the unwritten vowel, which may be silent
        elif ch in _SIGN:
            gaps[-1] = set(_SIGN[ch])
        elif ch in _VOWEL:
            gaps[-1] = (gaps[-1] | set(_VOWEL[ch])) - {""}
        elif ch == "्":
            gaps[-1] = {""}
        elif ch in "ंँ":
            cons.append("n")
            gaps.append({""})
    return _finish(cons, gaps)


@lru_cache(maxsize=4096)
def _sound_latin(word: str) -> Sound:
    s = word.lower()
    s = re.sub(r"c(?=[eiy])", "s", s.replace("ck", "k").replace("chh", "ch").replace("ch", "C"))
    for a, b in (("sh", "S"), ("ph", "f"), ("kh", "k"), ("gh", "g"), ("th", "t"), ("dh", "d"), ("bh", "b"), ("jh", "j"),
                 ("x", "ks"), ("q", "k"), ("c", "k"), ("w", "v"), ("z", "j"), ("C", "c")):
        s = s.replace(a, b)
    cons: List[str] = []
    gaps: List[Set[str]] = [{""}]
    parts = re.findall(r"[aeiou]+(?:y(?![aeiou]))?|y(?![aeiou])|[^aeiou]", s)
    for part, after in zip(parts, [*parts[1:], ""]):
        if part[0] in "aeiou" or (part == "y" and after[:1] not in tuple("aeiou")):
            gaps[-1] = {v for ch in part for v in _LATIN_VOWEL[ch]}
            if part in ("ee", "ea"):
                gaps[-1] = {"i"}
            if part in ("oo", "ou"):
                gaps[-1] = {"u"}
        else:
            cons.append(part)
            gaps.append({""})
    if s.endswith("e") and len(cons) > 1:
        gaps[-1].add("")
    return _finish(cons, gaps)


def is_hindi(word: str) -> bool:
    return not word.isascii() and bool(re.search(r"[\u0900-\u097f]", word))


def sounds_same(a: str, b: str) -> bool:
    """One word in two scripts. Two spellings in one script are for the caller to compare."""
    if is_hindi(a) == is_hindi(b):
        return a == b
    hindi, latin = (a, b) if is_hindi(a) else (b, a)
    # The य between two vowels is often only the way from one to the other: ओरियो and Oreo, but प्रिया and Priya.
    # A Latin g before e or i has two sounds: Gemini is जेमिनी, and gehu is गेहूं.
    return any(_same_sound(_sound_hindi(w), _sound_latin(l)) for w in {hindi, re.sub("[िीे]य(?=[ािीुूेैोौ])", "", hindi)} for l in {latin, re.sub("g(?=[eiy])", "j", latin)})


def _same_sound(one: Sound, two: Sound) -> bool:
    return bool(one[0]) and one[0] == two[0] and all(x & y for x, y in zip(one[1], two[1]))


def sounds_alike(a: str, b: str) -> bool:
    """The same for a name in any script: मीना, Meena and Mina. Menon is another name. Only good enough to ask about."""
    if is_hindi(a) != is_hindi(b):
        return sounds_same(a, b)
    return a == b or _same_sound(*(_sound_hindi(w) if is_hindi(w) else _sound_latin(w) for w in (a, b)))


# ── Everyday words for goods ──────────────────────────────────────────
GOODS: Tuple[FrozenSet[str], ...] = tuple(frozenset(line.split()) for line in """
onion onions pyaaz pyaz pyaj piyaz kanda
potato potatoes aloo alu aaloo aalu batata batate
tomato tomatoes tamatar tamater tamaatar
egg eggs anda ande andey
rice chawal chaawal chaval
sugar chini cheeni shakkar
salt namak
flour aata atta aataa
wheat gehu gehun genhu gehoo
tea chai
milk doodh dudh
oil tel
soap soaps sabun saabun
butter makkhan makhan
curd dahi yogurt
paneer panir
jaggery gud gur
turmeric haldi
chilli chili chillies chilies mirch mirchi
green hari hara hare
coriander dhaniya dhania
cumin jeera zeera jira
ginger adrak
garlic lahsun lehsun lahsan lasun
lemon lemons nimbu limbu
banana bananas kela kele
apple apples seb
dal daal daal lentil lentils
toor tur tuvar toovar arhar
moong mung moog
masoor masur malka
urad udad urid
chickpea chickpeas chana chane
kidney rajma
peanut peanuts moongfali mungfali
mustard sarson sarso sarsu
sunflower surajmukhi
biscuit biscuits
bread pav double-roti
water pani paani
matchbox matchboxes maachis machis
candle candles mombatti
broom jhaadu jhadu
notebook copy kaapi
semolina sooji suji rava rawa
gram besan
vermicelli sevai seviyan
raisin raisins kishmish
cashew cashews kaju
almond almonds badam
carrot carrots gajar gaajar
cauliflower gobhi gobi
cabbage pattagobhi bandgobhi
cucumber cucumbers kheera khira kakdi
okra bhindi ladyfinger ladyfingers
brinjal brinjals eggplant baingan baigan
peas matar mutter
radish mooli muli
spinach palak
pumpkin kaddu
bottlegourd lauki ghiya
capsicum shimlamirch
beetroot chukandar
orange oranges santra santre
grapes angoor angur
papaya papita
guava guavas amrood amrud
pomegranate anaar anar
watermelon tarbooz tarbuj
coconut coconuts nariyal
mint pudina
dates khajoor khajur
walnut walnuts akhrot
pistachio pistachios pista
cardamom elaichi ilaichi
clove cloves laung
cinnamon dalchini
pepper kalimirch
fennel saunf sonf
fenugreek methi
asafoetida hing
carom ajwain ajwayan
tamarind imli
pickle achaar achar
papad papadum
honey shahad shehad
vinegar sirka
incense agarbatti agarbathi
eraser erasers rubber
pencil pencils
bucket balti
lock taala
""".strip().splitlines())


@lru_cache(maxsize=4096)
def same_goods(word: str) -> FrozenSet[str]:
    """Every everyday word for what `word` names, in either script. Empty when it is not a general word."""
    out: Set[str] = set()
    for group in GOODS:
        if word in group or (is_hindi(word) and any(sounds_same(word, w) for w in group)):
            out |= group
    return frozenset(out)


# Kinds of goods that packets seldom name. Only good enough to ask "which one?", never to put one on a bill.
_BRANDS: Tuple[Tuple[FrozenSet[str], FrozenSet[str]], ...] = tuple((frozenset(a.split()), frozenset(b.split())) for a, b in (
    ("toothpaste manjan", "colgate pepsodent closeup sensodyne dabur meswak patanjali himalaya vicco babool"),
    ("soap sabun saabun", "lux lifebuoy dettol santoor cinthol dove pears margo hamam medimix rexona liril godrej"),
    ("shampoo", "clinic sunsilk dove head pantene tresemme himalaya chik"),
    ("detergent surf", "surf ariel tide wheel ghadi nirma rin henko"),
    ("biscuit biscuits", "parle oreo marie krackjack monaco bourbon tiger britannia unibic sunfeast hide good"),
    ("chips wafers", "lays kurkure bingo uncle balaji haldiram pringles"),
    ("chocolate chocolates", "kitkat dairy munch perk snickers amul gems star"),
    ("colddrink", "coca coke pepsi sprite thums fanta limca mirinda maaza frooti slice up"),
    ("noodles noodle", "maggi yippee ramen wai knorr"),
    ("coffee", "nescafe bru sunrise continental"),
    ("tea chai", "tata red taj wagh society tetley lipton brooke"),
    ("water pani paani", "bisleri kinley aquafina bailley"),
))


@lru_cache(maxsize=4096)
def brands_of(word: str) -> FrozenSet[str]:
    """Makers of the kind of goods `word` names, in either script."""
    return frozenset().union(*(brands for kinds, brands in _BRANDS if word in kinds or (is_hindi(word) and any(sounds_same(word, k) for k in kinds))))


# Two or three words that name one kind of goods. The right side is in the words above, so it still has to match a product.
_PHRASES: Tuple[Tuple[str, str], ...] = tuple((rf"\b(?:{a})\b", b) for a, b in (
    (r"(?:chai|tea)\s*(?:patti|pati|leaf|leaves|powder)|chaipatti", "tea"),
    (r"(?:gehu|gehun|wheat|chakki)\s+(?:ka\s+)?(?:atta|aata|aataa|flour)", "atta"),
    (r"(?:gram|chickpea|chana)\s+flour|chan[ae]\s+ka\s+a+t+a+", "besan"),
    (r"double\s*roti", "bread"),
    (r"(?:refined|all purpose)\s+(?:wheat\s+)?flour", "maida"),
    (r"flattened\s+rice|pohe|pohaa", "poha"),
    (r"(?:desi|shuddh|pure)\s+ghee", "ghee"),
    (r"(?:lal\s+mirchi?|red\s+chill?i(?:es)?|mirchi|chill?i)\s+(?:ka\s+)?powder|pisi\s+(?:lal\s+)?mirch", "mirch powder"),
    (r"(haldi|turmeric|jeera|cumin|dhaniya|coriander)\s+powder", r"\1"),
    (r"(?:sada|plain|normal)\s+(chawal|rice|namak|salt)", r"\1"),
    (r"(?:dhaniya|coriander)\s+(?:patta|patti|leaves)", "dhaniya"),
    (r"(?:washing|kapde\s+(?:dhone\s+)?(?:ka|wala))\s+powder", "detergent powder"),
    (r"bartan\s+(?:dhone\s+)?(?:(?:ka|wala|wali)\s+)?(?:sabun|soap|bar)|dish\s*wash(?:ing)?\s+(?:sabun|soap|bar)", "dishwash bar"),
    (r"naha?ne\s+(?:ka|wala)\s+(?:sabun|soap)|bathing\s+(?:soap|bar)", "bath soap"),
    (r"tooth\s+paste", "toothpaste"),
    (r"(?:patta|band)\s+gobh?i", "cabbage"),
    (r"phool\s+gobh?i", "gobhi"),
    (r"kali\s+mirch|black\s+pepper", "pepper"),
    (r"shimla\s+mirch", "capsicum"),
    (r"bottle\s+gourd", "lauki"),
    (r"lady'?s?\s+fingers?", "bhindi"),
    (r"(?:cooking|edible|refined)\s+oil|kha+ne\s+(?:ka|wala)\s+tel", "oil"),
    (r"match\s*(?:sticks?|box(?:es)?)", "matchbox"),
    (r"parle\s*ji", "parle g"),
))


def goods_phrase(text: str) -> str:
    """'chai patti' as 'tea', 'gehu ka atta' as 'atta'. The text itself when it holds no such phrase."""
    for pattern, name in _PHRASES:
        text = re.sub(pattern, name, text)
    return text


@lru_cache(maxsize=4096)
def misspelt_goods(word: str) -> str:
    """The everyday word this is probably a slip for. Only good enough to ask about."""
    known = {w for group in GOODS for w in group}
    if len(word) < 4 or word in known or is_hindi(word):
        return ""
    return next(iter(difflib.get_close_matches(word, sorted(known), n=1, cutoff=0.8)), "")
