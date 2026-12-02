"""Natural-language search over the structured fields, with synonym handling.

No model is needed: queries are split into words, each word is mapped to a synonym group
("ivory" -> cream group), and every item is scored by how many query concepts appear in its
fields, weighted by how informative the field is (name/color/category count most).
"""
import difflib
import re

# Words that mean (almost) the same thing. First entry is the canonical word.
SYNONYM_GROUPS = [
    # colours
    ["cream", "ivory", "ecru", "offwhite", "eggshell", "bone", "creme", "vanilla"],
    ["white", "snow", "alabaster"],
    ["black", "noir", "jet", "onyx", "ebony"],
    ["grey", "gray", "charcoal", "slate", "ash", "graphite"],
    ["beige", "tan", "sand", "oatmeal", "nude", "stone", "taupe", "buff"],
    ["camel", "caramel", "cognac"],
    ["brown", "chocolate", "espresso", "chestnut", "mocha", "coffee"],
    ["navy", "midnight"],
    ["blue", "cobalt", "azure", "indigo", "royal"],
    ["lightblue", "babyblue", "skyblue", "powder"],
    ["green", "olive", "emerald", "sage", "forest", "khaki", "moss"],
    ["red", "crimson", "scarlet", "ruby", "cherry"],
    ["burgundy", "maroon", "wine", "oxblood", "bordeaux"],
    ["pink", "blush", "rose", "fuchsia", "magenta"],
    ["purple", "violet", "lavender", "lilac", "plum", "mauve"],
    ["yellow", "mustard", "lemon", "butter"],
    ["orange", "rust", "terracotta", "coral", "peach"],
    ["silver", "chrome", "metallic"],
    ["gold", "golden", "brass"],
    # garments
    ["jacket", "jackets"],
    ["coat", "overcoat", "trench", "parka", "peacoat"],
    ["blazer", "sportcoat", "suitjacket"],
    ["sweater", "jumper", "pullover", "knit", "knitwear", "sweaters"],
    ["cardigan", "cardi"],
    ["sweatshirt", "crewneck", "pullover"],
    ["hoodie", "hoody", "hooded"],
    ["shirt", "button-up", "buttonup", "buttondown", "blouse"],
    ["tshirt", "tee", "t-shirt", "tees"],
    ["top", "tops"],
    ["tank", "camisole", "cami", "singlet", "vest"],
    ["pants", "trousers", "slacks", "pant", "trouser"],
    ["jeans", "denim"],
    ["leggings", "tights"],
    ["joggers", "sweatpants", "trackpants"],
    ["shorts", "short"],
    ["skirt", "skirts", "skort"],
    ["dress", "gown", "frock", "dresses"],
    ["jumpsuit", "romper", "playsuit", "overalls", "dungarees"],
    ["sneakers", "trainers", "kicks", "runners"],
    ["boots", "booties", "boot"],
    ["heels", "pumps", "stilettos", "heel"],
    ["sandals", "slides", "flipflops"],
    ["loafers", "moccasins", "loafer"],
    ["bag", "handbag", "purse", "tote", "satchel", "clutch", "backpack"],
    ["scarf", "shawl", "wrap", "stole"],
    ["hat", "cap", "beanie", "beret"],
    ["belt", "waistband"],
    ["bomber", "flightjacket"],
    ["moto", "biker", "motorcycle"],
    ["puffer", "padded", "down", "quilted"],
    ["windbreaker", "anorak", "shell", "rainjacket"],
    # materials / details
    ["leather", "pleather", "suede", "lambskin"],
    ["cotton", "poplin"],
    ["wool", "woolen", "cashmere", "merino", "mohair", "tweed"],
    ["linen", "flax"],
    ["silk", "satin"],
    ["cropped", "crop", "short-length"],
    ["ribbed", "rib", "ribbing", "ribknit"],
    ["oversized", "oversize", "boxy", "baggy", "loose", "relaxed"],
    ["fitted", "slim", "bodycon", "tight", "tailored"],
    ["zipper", "zip", "zips", "zippers", "zipped", "zippered"],
    ["button", "buttons", "buttoned"],
    ["striped", "stripe", "stripes", "pinstripe"],
    ["plaid", "tartan", "checkered", "checked", "gingham", "check"],
    ["floral", "flower", "flowers", "botanical"],
    ["longsleeve", "long-sleeve", "sleeved"],
    ["sleeveless", "strapless"],
    ["vintage", "retro", "thrifted", "secondhand"],
]

# Weaker links: a "coat" query still finds a "jacket", at a reduced score.
RELATED = [
    ("cream", "white"), ("cream", "beige"), ("beige", "camel"), ("black", "grey"),
    ("navy", "blue"), ("jacket", "coat"), ("jacket", "blazer"), ("jacket", "bomber"),
    ("jacket", "moto"), ("jacket", "windbreaker"), ("jacket", "puffer"), ("coat", "blazer"),
    ("sweater", "cardigan"), ("sweater", "sweatshirt"), ("sweater", "hoodie"), ("shirt", "tshirt"),
    ("shirt", "top"), ("tshirt", "top"), ("tank", "top"), ("pants", "jeans"), ("pants", "joggers"),
    ("pants", "leggings"), ("silver", "grey"), ("gold", "yellow"), ("pink", "red"),
    ("burgundy", "red"), ("brown", "camel"), ("lightblue", "blue"), ("skirt", "dress"),
]

STOPWORDS = set("""a an the and or of with in on for to from my that this is it its are be as at by
into over under w without looking something item items thing one some very kind sort like
""".split())

FIELD_WEIGHTS = {"name": 3.0, "category": 2.6, "color": 2.6, "brand": 2.4,
                 "description": 1.6, "notes": 1.2, "size": 1.0}
RELATED_FACTOR = 0.55
SYN_FACTOR = 0.92
FUZZY_FACTOR = 0.8

_WORD = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)*")


def _stem(w):
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith(("ches", "shes", "sses", "xes")):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


_SYN = {}            # word or stem -> group id
_GROUP_CANON = {}    # group id -> canonical word
for gi, group in enumerate(SYNONYM_GROUPS):
    _GROUP_CANON[gi] = group[0]
    for w in group:
        for key in {w, _stem(w), w.replace("-", ""), _stem(w.replace("-", ""))}:
            _SYN.setdefault(key, gi)
_REL = {}
for a, b in RELATED:
    ga, gb = _SYN[a], _SYN[b]
    _REL.setdefault(ga, set()).add(gb)
    _REL.setdefault(gb, set()).add(ga)

_PHRASES = [(re.compile(p), r) for p, r in [
    (r"\boff[\s-]?white\b", "offwhite"), (r"\bt[\s-]shirt\b", "tshirt"),
    (r"\bbutton[\s-](?:up|down)\b", "buttonup"), (r"\bsky[\s-]blue\b", "skyblue"),
    (r"\bbaby[\s-]blue\b", "babyblue"), (r"\blight[\s-]blue\b", "lightblue"),
    (r"\bflight[\s-]jacket\b", "flightjacket"), (r"\bfaux[\s-]leather\b", "pleather"),
    (r"\bvegan[\s-]leather\b", "pleather"), (r"\blong[\s-]sleeve[sd]?\b", "longsleeve"),
    (r"\bsweat[\s-]?pants\b", "sweatpants"), (r"\bflip[\s-]flops?\b", "flipflops"),
    (r"\brain[\s-]jacket\b", "rainjacket"), (r"\bsuit[\s-]jacket\b", "suitjacket"),
]]


def tokens(text):
    text = (text or "").lower()
    for pat, rep in _PHRASES:
        text = pat.sub(rep, text)
    return [t for t in _WORD.findall(text)]


def _keys(word):
    s = _stem(word)
    return word, s, word.replace("-", ""), _stem(word.replace("-", ""))


def _group_of(word):
    for k in _keys(word):
        if k in _SYN:
            return _SYN[k]
    return None


def _item_index(item):
    """field -> (set of surface keys, set of synonym groups)."""
    idx = {}
    for f in FIELD_WEIGHTS:
        keys, groups = set(), set()
        for t in tokens(str(item.get(f) or "")):
            keys.update(_keys(t))
            g = _group_of(t)
            if g is not None:
                groups.add(g)
        idx[f] = (keys, groups)
    return idx


def build_vocab(items):
    v = set(_SYN)
    for it in items:
        for f in FIELD_WEIGHTS:
            for t in tokens(str(it.get(f) or "")):
                v.add(_stem(t))
    return v


def parse_query(q, vocab):
    """Return a list of query concepts: {word, key, group, fuzzy}."""
    concepts, seen = [], set()
    for t in tokens(q):
        if t in STOPWORDS or len(t) < 2:
            continue
        g = _group_of(t)
        fuzzy = False
        word = t
        if g is None and _stem(t) not in vocab and len(t) >= 4:
            m = difflib.get_close_matches(_stem(t), vocab, n=1, cutoff=0.82)
            if m:
                word, fuzzy = m[0], True
                g = _group_of(word)
        ident = ("g", g) if g is not None else ("w", _stem(word))
        if ident in seen:
            continue
        seen.add(ident)
        concepts.append({"word": t, "key": _stem(word), "group": g, "fuzzy": fuzzy})
    return concepts


def score_item(idx, concepts):
    """Return (score 0..1, matched concept words, matched field names)."""
    if not concepts:
        return 0.0, [], []
    max_w = max(FIELD_WEIGHTS.values())
    total, matched, fields = 0.0, [], set()
    for c in concepts:
        best, best_field = 0.0, None
        for f, w in FIELD_WEIGHTS.items():
            keys, groups = idx[f]
            if c["key"] in keys:
                s = w * (FUZZY_FACTOR if c["fuzzy"] else 1.0)
            elif c["group"] is not None and c["group"] in groups:
                s = w * SYN_FACTOR
            elif c["group"] is not None and (_REL.get(c["group"], set()) & groups):
                s = w * RELATED_FACTOR
            else:
                continue
            if s > best:
                best, best_field = s, f
        if best > 0:
            total += best
            matched.append(c["word"])
            fields.add(best_field)
    return total / (len(concepts) * max_w), matched, sorted(fields)


def search(items, query, vocab=None):
    """Return list of (item, score, matched_words, fields) sorted best first; score > 0 only."""
    vocab = vocab if vocab is not None else build_vocab(items)
    concepts = parse_query(query, vocab)
    out = []
    for it in items:
        s, m, f = score_item(_item_index(it), concepts)
        if s > 0:
            out.append((it, s, m, f))
    out.sort(key=lambda r: (-r[1], r[0].get("updated_at", "")), reverse=False)
    return out, concepts
