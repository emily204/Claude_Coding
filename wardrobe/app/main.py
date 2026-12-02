import base64
import hmac
import re
import threading
from contextlib import asynccontextmanager
from datetime import date

import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import config, images, textsearch
from .db import DB
from .embed import Embedder

STATIC = config.ROOT / "app" / "static"
config.IMAGES_DIR.mkdir(parents=True, exist_ok=True)

db = DB(config.DB_PATH)
embedder = Embedder(config.MODELS_DIR)
@asynccontextmanager
async def lifespan(_app):
    # embed any photo that has no embedding yet (e.g. saved before the model was installed)
    threading.Thread(target=reindex_missing, daemon=True).start()
    yield


app = FastAPI(title="Wardrobe catalog", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

_index = {"version": 0, "built": -1, "emb": None, "image_ids": None, "item_ids": None}
_index_lock = threading.Lock()


def bump():
    _index["version"] += 1


# ------------------------------------------------------------------ auth
@app.middleware("http")
async def basic_auth(request: Request, call_next):
    if config.PASSWORD:
        ok = False
        h = request.headers.get("authorization", "")
        if h.lower().startswith("basic "):
            try:
                _, _, pw = base64.b64decode(h[6:]).decode("utf-8").partition(":")
                ok = hmac.compare_digest(pw.encode(), config.PASSWORD.encode())
            except Exception:  # noqa: BLE001
                ok = False
        if not ok:
            return Response("Password required", 401, headers={"WWW-Authenticate": 'Basic realm="Wardrobe"'})
    resp = await call_next(request)
    resp.headers["Cache-Control"] = resp.headers.get("Cache-Control", "no-store")
    return resp


# ------------------------------------------------------------------ helpers
def img_json(r):
    return {"id": r["id"], "url": f"/media/{r['filename']}", "thumb": f"/media/{r['thumb']}",
            "width": r["width"], "height": r["height"]}


def item_json(it, imgs):
    d = dict(it)
    d["images"] = [img_json(i) for i in imgs]
    return d


def all_items_json():
    by_item = {}
    for r in db.all_images_meta():
        by_item.setdefault(r["item_id"], []).append(r)
    return [item_json(it, by_item.get(it["id"], [])) for it in db.list_items()]


def clean_fields(raw, partial=False):
    out = {}
    for f in ("name", "description", "category", "brand", "size", "color", "notes"):
        if raw.get(f) is not None:
            out[f] = str(raw[f]).strip()[:4000]
    if raw.get("url") is not None:
        u = str(raw["url"]).strip()
        if u and re.match(r"^[a-z][a-z0-9+.-]*:(?!\d|//)", u, re.I):
            raise HTTPException(422, "Listing URL must be a web address (http or https)")
        if u and not re.match(r"^https?://", u, re.I):
            u = "https://" + u
        if u and not re.match(r"^https?://[^\s]+$", u, re.I):
            raise HTTPException(422, "Listing URL doesn't look valid")
        out["url"] = u[:2000]
    if raw.get("price") is not None:
        p = str(raw["price"]).strip().replace("$", "").replace(",", "")
        if p == "":
            out["price"] = None
        else:
            try:
                out["price"] = round(float(p), 2)
            except ValueError:
                raise HTTPException(422, "Price must be a number")
            if out["price"] < 0:
                raise HTTPException(422, "Price can't be negative")
    if raw.get("purchase_date") is not None:
        d = str(raw["purchase_date"]).strip()
        if d:
            try:
                date.fromisoformat(d)
            except ValueError:
                raise HTTPException(422, "Purchase date must be YYYY-MM-DD")
        out["purchase_date"] = d
    return out


def store_images(item_id, files_bytes):
    """Save uploaded photos for an item. Returns count saved; raises 422 on a bad image."""
    prepared = []
    for data in files_bytes:
        try:
            prepared.append(images.process(data))
        except images.BadImage as e:
            raise HTTPException(422, str(e))
    embs = [None] * len(prepared)
    if prepared and embedder.available:
        try:
            e = embedder.embed_images([p[0] for p in prepared])
            embs = [x.astype(np.float32).tobytes() for x in e]
        except Exception:  # noqa: BLE001 - saving must not fail because of the model
            embs = [None] * len(prepared)
    for (_, full, thumb, w, h), emb in zip(prepared, embs):
        fn, tn = images.new_names()
        (config.IMAGES_DIR / fn).write_bytes(full)
        (config.IMAGES_DIR / tn).write_bytes(thumb)
        db.add_image(item_id, fn, tn, w, h, emb, embedder.name if emb else None)
    bump()
    return len(prepared)


def remove_files(names):
    for n in names:
        try:
            (config.IMAGES_DIR / n).unlink()
        except FileNotFoundError:
            pass


def load_index():
    """In-memory matrix of every saved image embedding (fast brute-force cosine search)."""
    with _index_lock:
        if _index["built"] == _index["version"]:
            return _index
        rows = db.embeddings(embedder.name) if embedder.available else []
        if rows:
            _index["emb"] = np.stack([np.frombuffer(r["embedding"], dtype=np.float32) for r in rows])
        else:
            _index["emb"] = np.zeros((0, 1), dtype=np.float32)
        _index["image_ids"] = [r["id"] for r in rows]
        _index["item_ids"] = [r["item_id"] for r in rows]
        _index["built"] = _index["version"]
        return _index


def matches_filters(it, category, color, brand):
    def eq(a, b):
        return a.strip().casefold() == b.strip().casefold()
    if category and not eq(it["category"], category):
        return False
    if brand and not eq(it["brand"], brand):
        return False
    if color and not eq(it["color"], color):
        gc = {textsearch._group_of(t) for t in textsearch.tokens(color)} - {None}
        gi = {textsearch._group_of(t) for t in textsearch.tokens(it["color"])} - {None}
        if not (gc and gc & gi):
            return False
    return True


def reindex_missing():
    if not embedder.available:
        return
    todo = db.images_needing_embedding(embedder.name)
    for r in todo:
        try:
            im = images.load((config.IMAGES_DIR / r["filename"]).read_bytes())
            e = embedder.embed_images([im])[0]
            db.set_embedding(r["id"], e.astype(np.float32).tobytes(), embedder.name)
        except Exception:  # noqa: BLE001
            continue
    if todo:
        bump()




# ------------------------------------------------------------------ info & facets
@app.get("/api/info")
def info():
    return {
        "photo_search": embedder.available,
        "text_visual": embedder.has_text,
        "model": embedder.name,
        "data_dir": str(config.DATA_DIR),
        "images_sent_externally": False,
        "password_protected": bool(config.PASSWORD),
        "items": len(db.list_items()),
        "bands": {"strong": config.STRONG, "possible": config.POSSIBLE},
    }


@app.get("/api/facets")
def facets():
    items = db.list_items()

    def uniq(f):
        seen = {}
        for it in items:
            v = it[f].strip()
            if v:
                seen.setdefault(v.casefold(), v)
        return sorted(seen.values(), key=str.casefold)
    return {"categories": uniq("category"), "colors": uniq("color"), "brands": uniq("brand"), "sizes": uniq("size")}


# ------------------------------------------------------------------ items
@app.get("/api/items")
def list_items(category: str = "", color: str = "", brand: str = ""):
    return [i for i in all_items_json() if matches_filters(i, category, color, brand)]


@app.post("/api/items")
async def create_item(
    name: str = Form(""), description: str = Form(""), category: str = Form(""), brand: str = Form(""),
    size: str = Form(""), color: str = Form(""), notes: str = Form(""), url: str = Form(""),
    price: str = Form(""), purchase_date: str = Form(""), photos: list[UploadFile] = File(default=[]),
):
    fields = clean_fields(dict(name=name, description=description, category=category, brand=brand, size=size,
                               color=color, notes=notes, url=url, price=price, purchase_date=purchase_date))
    datas = [await p.read() for p in photos if p.filename]
    if not fields.get("name") and not datas:
        raise HTTPException(422, "Add a photo or give the item a name")
    # validate images before creating anything, so a bad file doesn't leave a half-saved item
    for d in datas:
        try:
            images.load(d)
        except images.BadImage as e:
            raise HTTPException(422, str(e))
    item_id = db.create_item(fields)
    store_images(item_id, datas)
    bump()
    return get_item(item_id)


@app.get("/api/items/{item_id}")
def get_item(item_id: int):
    it = db.get_item(item_id)
    if not it:
        raise HTTPException(404, "Item not found")
    return item_json(it, db.images_for(item_id))


@app.post("/api/items/{item_id}")  # form-friendly update (also available as PUT)
@app.put("/api/items/{item_id}")
async def update_item(
    item_id: int, name: str = Form(None), description: str = Form(None), category: str = Form(None),
    brand: str = Form(None), size: str = Form(None), color: str = Form(None), notes: str = Form(None),
    url: str = Form(None), price: str = Form(None), purchase_date: str = Form(None),
):
    if not db.get_item(item_id):
        raise HTTPException(404, "Item not found")
    fields = clean_fields(dict(name=name, description=description, category=category, brand=brand, size=size,
                               color=color, notes=notes, url=url, price=price, purchase_date=purchase_date))
    db.update_item(item_id, fields)
    bump()
    return get_item(item_id)


@app.delete("/api/items/{item_id}")
def delete_item(item_id: int):
    if not db.get_item(item_id):
        raise HTTPException(404, "Item not found")
    remove_files(db.delete_item(item_id))
    bump()
    return {"ok": True}


@app.post("/api/items/{item_id}/photos")
async def add_photos(item_id: int, photos: list[UploadFile] = File(...)):
    if not db.get_item(item_id):
        raise HTTPException(404, "Item not found")
    datas = [await p.read() for p in photos if p.filename]
    if not datas:
        raise HTTPException(422, "No photos received")
    store_images(item_id, datas)
    return get_item(item_id)


@app.delete("/api/photos/{image_id}")
def delete_photo(image_id: int):
    img = db.delete_image(image_id)
    if not img:
        raise HTTPException(404, "Photo not found")
    remove_files([img["filename"], img["thumb"]])
    bump()
    return get_item(img["item_id"])


@app.post("/api/photos/{image_id}/primary")
def primary_photo(image_id: int):
    img = db.get_image(image_id)
    if not img or not db.make_primary(image_id):
        raise HTTPException(404, "Photo not found")
    return get_item(img["item_id"])


# ------------------------------------------------------------------ text search
@app.get("/api/search")
def search_text(q: str = "", category: str = "", color: str = "", brand: str = ""):
    items = [i for i in all_items_json() if matches_filters(i, category, color, brand)]
    q = q.strip()
    if not q:
        return {"query": "", "results": [{**i, "score": None, "matched": [], "why": []} for i in items]}

    ranked, concepts = textsearch.search(items, q, textsearch.build_vocab(db.list_items()))
    lex = {it["id"]: (s, m, f) for it, s, m, f in ranked}

    # Optional: how well the saved photos look like the typed words (CLIP text <-> image).
    vis = {}
    if embedder.has_text:
        idx = load_index()
        if len(idx["image_ids"]):
            tq = embedder.embed_text(q)
            sims = idx["emb"] @ tq
            for iid, s in zip(idx["item_ids"], sims):
                vis[iid] = max(vis.get(iid, -1.0), float(s))

    def vscore(iid):
        v = vis.get(iid)
        if v is None:
            return 0.0
        return float(np.clip((v - config.TEXT_VISUAL_FLOOR) / (config.TEXT_VISUAL_FULL - config.TEXT_VISUAL_FLOOR), 0, 1))

    out = []
    for it in items:
        s, m, f = lex.get(it["id"], (0.0, [], []))
        v = vscore(it["id"])
        total = s + config.TEXT_VISUAL_WEIGHT * v
        if s <= 0 and v < 0.5:
            continue  # a photo-only hit has to look clearly like the query
        why = [f"matches {', '.join(m)}"] if m else []
        if v >= 0.5:
            why.append("photo looks like your description")
        out.append({**it, "score": round(total, 4), "matched": m, "why": why})
    out.sort(key=lambda r: -r["score"])
    return {"query": q, "understood": [c["word"] if not c["fuzzy"] else f'{c["word"]}→{c["key"]}' for c in concepts],
            "results": out}


# ------------------------------------------------------------------ photo search
@app.post("/api/search/photo")
async def search_photo(request: Request, category: str = "", color: str = "", brand: str = "", limit: int = 12):
    """Body = the raw image bytes. Kept in memory only; never written to disk or stored."""
    if not embedder.available:
        raise HTTPException(503, "Photo search needs the visual model. Run `python setup_model.py` once.")
    data = await request.body()
    if not data:
        raise HTTPException(422, "No image received")
    try:
        im = images.load(data)
    except images.BadImage as e:
        raise HTTPException(422, str(e))
    q = embedder.embed_images([im])[0]
    idx = load_index()
    items = {i["id"]: i for i in all_items_json() if matches_filters(i, category, color, brand)}
    best = {}
    if len(idx["image_ids"]):
        sims = idx["emb"] @ q
        for iid, item_id, s in zip(idx["image_ids"], idx["item_ids"], sims):
            if item_id in items and (item_id not in best or s > best[item_id][0]):
                best[item_id] = (float(s), iid)
    ranked = sorted(best.items(), key=lambda kv: -kv[1][0])[:max(1, min(limit, 50))]
    results = []
    for item_id, (s, img_id) in ranked:
        it = items[item_id]
        tier = "strong" if s >= config.STRONG else "possible" if s >= config.POSSIBLE else "weak"
        results.append({**it, "similarity": round(s, 4), "tier": tier, "best_image_id": img_id})
    top = results[0]["similarity"] if results else None
    weak = not results or results[0]["tier"] == "weak"
    ambiguous = (not weak and len(results) > 1 and results[0]["similarity"] - results[1]["similarity"] < 0.03
                 and results[1]["tier"] != "weak")
    msg = None
    if not items:
        msg = "No items in the catalog yet."
    elif not results:
        msg = "None of the matching items have photos that can be compared."
    elif weak:
        msg = ("No close match. The garment may not be in your catalog — "
               "the items below are only the most similar looking.")
    elif ambiguous:
        msg = "Several items look very alike. Open the top ones and compare their photos."
    return {"results": results, "weak": weak, "ambiguous": ambiguous, "top_similarity": top, "message": msg,
            "bands": {"strong": config.STRONG, "possible": config.POSSIBLE}, "model": embedder.name}


# ------------------------------------------------------------------ static
_MEDIA_RE = re.compile(r"^[0-9a-f]{32}(_t)?\.jpg$")


@app.get("/media/{name}")
def media(name: str):
    if not _MEDIA_RE.match(name):
        raise HTTPException(404)
    p = config.IMAGES_DIR / name
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=31536000, immutable"})


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=STATIC), name="static")
