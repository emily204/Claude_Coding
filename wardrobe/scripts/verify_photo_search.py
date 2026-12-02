#!/usr/bin/env python3
"""End-to-end check of photo search, run against a throw-away catalog.

    python scripts/verify_photo_search.py DIR [--model-dir models]

DIR must contain:
    listing/<name>.jpg   one saved catalog photo per garment (retailer / listing style)
    closet/<name>.jpg    a SEPARATELY TAKEN photo of the same garment  -> the search photo
Any closet/<name>.jpg with no listing/<name>.jpg is treated as a garment that is NOT in the
catalog, and we report what the app shows for it.

Runs the real API in-process (same code path as the phone UI) against a temp data folder,
so your own catalog is never touched. Add --json to also print raw results.
"""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("dir")
ap.add_argument("--model-dir", default=None)
ap.add_argument("--json", action="store_true")
ap.add_argument("--no-crop", action="store_true")
a = ap.parse_args()

tmp = tempfile.mkdtemp(prefix="wardrobe-verify-")
os.environ["WARDROBE_DATA"] = tmp
if a.model_dir:
    os.environ["WARDROBE_MODELS"] = a.model_dir
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.main import app, embedder  # noqa: E402

c = TestClient(app)
root = Path(a.dir)
listing = {p.stem: p for p in sorted((root / "listing").glob("*.jpg"))}
closet = {p.stem: p for p in sorted((root / "closet").glob("*.jpg"))}
ids = {}
for k, p in listing.items():
    r = c.post("/api/items", data={"name": k.replace("_", " ")}, files=[("photos", (p.name, p.read_bytes(), "image/jpeg"))])
    assert r.status_code == 200, r.text
    ids[k] = r.json()["id"]
name_of = {v: k for k, v in ids.items()}
print(f"model: {embedder.name}\ncatalog: {len(ids)} items, each saved with its listing photo\n")


def search(path):
    r = c.post("/api/search/photo", content=path.read_bytes(), headers={"content-type": "image/jpeg"})
    assert r.status_code == 200, r.text
    return r.json()


print("=== Garment IS in the catalog (search with the separately taken photo) ===")
ranks, rows = [], []
for k in listing:
    d = search(closet[k])
    order = [name_of[x["id"]] for x in d["results"]]
    rank = order.index(k) + 1 if k in order else None
    ranks.append(rank)
    top = ", ".join(f"{name_of[x['id']]} {x['similarity']:.3f}" for x in d["results"][:3])
    own = next(x for x in d["results"] if name_of[x["id"]] == k) if rank else None
    print(f"{k:28s} rank {rank}  own={own['similarity']:.3f} [{own['tier']}]  top3: {top}")
    rows.append(dict(garment=k, rank=rank, own=own and own["similarity"], tier=own and own["tier"], top3=order[:3]))
n = len(ranks)
print(f"\ntop-1: {sum(r == 1 for r in ranks)}/{n}   top-3: {sum(r is not None and r <= 3 for r in ranks)}/{n}   "
      f"mean reciprocal rank: {sum(1 / r for r in ranks if r) / n:.3f}")

absent = [k for k in closet if k not in listing]
import statistics
own_sims = [r["own"] for r in rows if r["own"] is not None]
print(f"\nown-garment similarity: min {min(own_sims):.3f}  median {statistics.median(own_sims):.3f}  max {max(own_sims):.3f}")
if absent:
    print("\n=== Garment is NOT in the catalog ===")
    for k in absent:
        d = search(closet[k])
        top = ", ".join(f"{name_of[x['id']]} {x['similarity']:.3f}[{x['tier']}]" for x in d["results"][:3])
        print(f"{k:28s} top sim {d['top_similarity']:.3f}  weak={d['weak']}  banner={d['message']!r}\n{'':28s} nearest: {top}")

if absent:
    atops = [search(closet[k])["top_similarity"] for k in absent]
    print(f"\nabsent-garment best similarity: max {max(atops):.3f}")
    print(f"suggested WARDROBE_POSSIBLE ~ {max(atops) + 0.02:.2f} (just above the best look-alike seen for a garment "
          f"you don't own); WARDROBE_STRONG ~ {statistics.median(own_sims):.2f} (median same-garment score)")
    print(f"  -> would flag {sum(o < max(atops) + 0.02 for o in own_sims)}/{len(own_sims)} of your real matches as weak")
print(f"\nscore bands in use: strong >= {config.STRONG}, possible >= {config.POSSIBLE}, otherwise weak")
if a.json:
    print(json.dumps(rows, indent=1))
