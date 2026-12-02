import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import textsearch as ts  # noqa: E402

ITEMS = [
    dict(id=1, name="Moto jacket", category="Outerwear", color="black", brand="AllSaints", description="cropped leather, silver zippers on pockets and cuffs", notes="", size="S"),
    dict(id=2, name="Long coat", category="Outerwear", color="camel", brand="Zara", description="wool blend", notes="", size="M"),
    dict(id=3, name="Rib knit", category="Tops", color="Ivory", brand="Everlane", description="ribbed crew neck pullover", notes="runs small", size="M"),
    dict(id=4, name="Navy sweater", category="Tops", color="navy", brand="J.Crew", description="chunky", notes="", size="L"),
    dict(id=5, name="Black bomber", category="Outerwear", color="black", brand="Alpha", description="nylon", notes="", size="M"),
]


def ids(q):
    res, _ = ts.search(ITEMS, q)
    return [r[0]["id"] for r in res]


def test_cream_finds_ivory():
    assert ids("cream ribbed sweater")[0] == 3


def test_full_sentence_ranks_best_item_first():
    got = ids("black cropped leather jacket with silver zippers")
    assert got[0] == 1
    assert 5 in got and got.index(1) < got.index(5)


def test_synonyms_garment_words():
    assert ids("jumper")[0] in (3, 4)        # jumper == sweater
    assert 1 in ids("biker jacket")          # biker == moto


def test_related_terms_rank_lower_than_exact():
    got = ids("coat")
    assert got[0] == 2 and 1 in got          # a jacket is a weaker match for "coat"


def test_typo_tolerance():
    assert ids("leathr jaket")[0] == 1


def test_notes_and_brand_searched():
    assert ids("runs small") == [3]
    assert ids("zara")[0] == 2


def test_no_match():
    assert ids("tuxedo") == []


def test_plurals_and_phrases():
    assert ids("zippers")[0] == 1
    assert ids("off-white pullover")[0] == 3
