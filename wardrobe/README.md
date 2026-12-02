# My Wardrobe — a private clothing catalog with text and photo search

Save clothing items (several photos each), find them by typing a description, or find them by
photographing a garment. Runs on your own computer; works on phone and desktop browsers.

## Quick start

```bash
cd wardrobe
pip install -r requirements.txt

# One-time: fetch the open visual model and convert it (needs torch only for this step, ~3 GB of pip downloads)
pip install -r requirements-setup.txt
python setup_model.py            # ViT-B/16 (default). `--model vit_b_32` is ~3x faster, slightly less accurate

python run.py                    # http://127.0.0.1:8000
```

Text search and the catalog work even before the model is installed; photo search turns on once
`models/` is filled (photos saved earlier are embedded automatically at the next start).

**Using it on your phone:** `WARDROBE_PASSWORD=choose-something python run.py --host 0.0.0.0` and open the
printed `http://<computer-ip>:8000` on the same Wi-Fi. "Take photo" uses the phone camera through the
browser's normal file picker, so it works over plain `http` on your own network. Away from home, put it behind
a private tunnel such as Tailscale rather than exposing the port to the internet. Basic-auth over plain
`http` isn't encrypted; keep it to a network you trust or add HTTPS (Tailscale/Caddy).

## Where your data lives, and what leaves your machine

| What | Where |
|---|---|
| Item details (name, brand, notes, price…) | `wardrobe/data/wardrobe.db` (SQLite) |
| Photos (full size ≤1600 px + thumbnails) | `wardrobe/data/images/` |
| Visual fingerprints of each photo (512 numbers) | inside `wardrobe.db` |
| The model | `wardrobe/models/` (≈570 MB, gitignored) |

* **No image or text is ever sent to an external service.** The visual model runs locally through
  ONNX Runtime. The only network use is the one-time `setup_model.py` download of the open model weights
  (from the `open_clip` GitHub release) and `pip install`.
* **No accounts, no cloud, no tracking.** `data/` is gitignored; back it up by copying the folder. Set
  `WARDROBE_DATA=/some/path` to move it.
* **Search photos are temporary.** The photo you search with is sent as the raw request body, held in
  memory for the comparison, and dropped. It is not written to disk or the database unless you press
  "Add it to this item" on an item (a test asserts the file list and DB row count are unchanged by a search).
* **Cost: $0 required.** Everything is free/open source. No paid service is used or needed. Hosting it
  elsewhere (a small VPS, ~$5/month) is optional and not required.

## What it does

**Save items** — one or many photos (retailer images, screenshots, your own photos; JPEG/PNG/WebP/GIF),
name, description, category, brand, size, color, notes, and optionally listing URL, price, purchase date.
A photo alone is enough to save. Edit anything later, add/remove photos, choose the main photo, delete an item
(its files are removed too).

**Search by description** — natural language like "black cropped leather jacket with silver zippers" or
"cream ribbed sweater". Words are matched against name, category, color, brand, description, notes and size,
weighted by field. Built-in synonym groups (cream/ivory/ecru/off-white, jumper/sweater/pullover, trousers/pants,
moto/biker, zip/zipper…), plurals, light typo tolerance, and weaker "related" links (a *coat* query still finds a
*jacket*, ranked lower). Filter by category, color (synonym-aware) and brand. Items saved with only photos are
also found: the CLIP model scores how well the typed words describe each saved photo and adds a small boost.

**Search by photo** — take or pick a photo, drag the crop box around just the garment (or "Use whole photo"),
and the app compares it to **every saved image of every item**. One card per item, ranked by that item's
best-matching photo, with a *Close / Possible / Weak match* badge and the similarity %. If nothing clears the
"possible" bar you get a "No close match — the garment may not be in your catalog" banner (the nearest items are
still listed, labelled weak). Tap a card to see all of that item's photos (the best-matching one opens first).

### How photo matching works
An open CLIP vision model (OpenCLIP ViT-B/16, LAION-400M) turns each photo into a 512-number vector. Photos
are padded to a square (so the whole garment stays in frame) and compared by cosine similarity. It is
trained on image–text pairs, so it recognises garment type, colour, material and rough shape across
angle, light and background, but it is a *general* model, not a fashion-specific one.

## Verification (what was actually run, and what it does NOT prove)

**Important limitation:** this was built in a sandbox with no access to photo sites or retailer CDNs, so I
could not get genuinely different real photographs of the same garment. The numbers below come from a
**synthetic stand-in** (`scripts/make_demo_images.py`): garments *drawn* with texture and hardware, each
rendered twice — a clean "listing" shot, and a separate "closet" shot with a different sleeve pose, rotation,
perspective, patterned wall/wood background, hanger, uneven lighting, blur, noise, off-centre crop and
clutter. It exercises the real pipeline and checks ranking logic against look-alikes, but cartoon garments are
easier *and* odder than real clothes, so **treat the absolute scores as indicative only and re-run with your own
photos** (below).

Catalog of 15 items, each saved with only its listing image, including **7 black jackets** (cropped leather
with silver zips, a near-identical cropped leather with *gold* zips, long leather, denim, nylon bomber,
puffer, blazer). Each was then searched using its *separately rendered* closet photo
(`docs/verification_synthetic_run.txt` has the full output). With the default ViT-B/16 model:

* Correct garment ranked **#1 in 13 of 15** searches, **top 3 in 15 of 15** (mean reciprocal rank 0.92).
* Misses at #1: **black long leather jacket → #2** (0.713 vs the cropped leather jacket at 0.715) and
  **black puffer → #3** (0.633 vs bomber 0.648, denim jacket 0.634).
* The deliberately confusable pair worked: searching the silver-zip jacket gave it 0.790 vs 0.754 for the gold-zip
  twin; searching the gold-zip one gave 0.612 vs 0.603 for the silver one (correct, but only by a hair).
* Same-garment similarity ranged **0.54–0.79 (median 0.67)**. Look-alike jackets typically scored 0.60–0.75.
* The same test with the smaller ViT-B/32 model: 13/15 at #1, 14/15 in the top 3 (MRR 0.90).
  Pad-to-square vs. center-crop vs. squash preprocessing, and flip-averaging, made no meaningful difference.

**Garment not in the catalog** (green trench coat, yellow dress, olive puffer vest — searched against the same
catalog): best similarities were **0.571, 0.576, 0.573**, all labelled *Weak* with the "No close match" banner.
The nearest items shown were e.g. black blazer / red dress / ivory cardigan. A real-photo test will vary.

**Confidence bands are provisional.** Defaults are Close ≥ 0.70, Possible ≥ 0.60, otherwise Weak. They flag the
3 absent garments as weak (best 0.576) while labelling 13 of 15 true matches at least "Possible"; the two that
fell below (0.55 and 0.54: brown leather jacket and cream ribbed sweater) would show as weak even though they
ranked #1. The margin between the best absent score (0.576) and the 0.60 cutoff is small, and was tuned on
only 18 queries. "Close" does **not** mean "same garment": look-alike jackets also reach 0.70+, so check the photos
when several are close (the app says so when the top two are within 3 points).

**Test it with your own photos:**
```
my_test/listing/<name>.jpg   # the photo you saved for each garment
my_test/closet/<name>.jpg    # a separate photo of the same garment, taken another way
my_test/closet/<other>.jpg   # a garment NOT in listing/ → tests the "not in catalog" case
python scripts/verify_photo_search.py my_test
```
It prints ranks, scores and suggested `WARDROBE_POSSIBLE` / `WARDROBE_STRONG` values for your photos.

**UI check.** A headless Chromium run at iPhone-13 size covered: save a photo-only item, save a two-photo item
with all fields, text search (top result correct), photo search with a dragged crop box, opening a result and
the "add search photo to this item" option, and the absent-garment banner; no console errors. I did not test on a
physical phone camera, Safari/iOS, or HEIC files (iOS normally converts to JPEG on upload).
That run found and fixed a real bug: quickly navigating could let a slow page load overwrite the newer page.

`python -m pytest tests` runs 22 automated tests (synonyms, CRUD, validation, persistence, deletion, auth,
photo search is temporary and ranks by best image per item).

## Known limitations
* General-purpose CLIP, not fashion-trained: very similar garments (same cut, different trim) can swap ranks;
  patterned or heavily-styled shots (garment worn, partly hidden) match less reliably. Cropping to the garment helps.
* Close-ups of a detail (a zipper) match the full-garment photo poorly. Save a full-garment photo too.
* Photo search compares by brute force in memory — instant for thousands of photos, not meant for millions.
* Single user. The optional password is HTTP Basic auth, not a full account system.
* Synonym lists are English and hand-written (`app/textsearch.py`); add your own terms there.
* Changing the model (`setup_model.py --model …`) re-embeds your existing photos automatically on next start.

## Layout
`app/` FastAPI server (`main.py`), SQLite (`db.py`), image handling, local CLIP (`embed.py`), text search
(`textsearch.py`), and the no-build web UI (`static/`). `setup_model.py` model download/convert.
`scripts/` verification + demo-image generator. `tests/` pytest.
