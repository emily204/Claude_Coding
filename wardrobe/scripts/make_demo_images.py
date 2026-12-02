#!/usr/bin/env python3
"""Procedurally render garment images, in two *different* photographic conditions.

STAND-IN ONLY. Real retailer / closet photos weren't downloadable where this was built, so this
draws garments (silhouette + texture + hardware) and then makes two renders per garment:

  listing  - front view on a clean light background, centred, even light  (retailer-style)
  closet   - rotated + perspective-skewed, different sleeve pose, patterned wall / wood
             background, hanger, uneven lighting, blur, noise, off-centre framing and clutter

Use scripts/verify_photo_search.py on a folder of REAL photos for the true test.
"""
import math
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

W, H = 900, 1100
COL = {"black": (24, 24, 26), "brown": (96, 58, 36), "cream": (233, 222, 198), "ivory": (240, 236, 222),
       "navy": (28, 40, 78), "blue": (74, 110, 160), "red": (160, 28, 36), "green": (66, 96, 60),
       "white": (244, 244, 240), "grey": (120, 120, 124), "yellow": (222, 190, 60), "olive": (92, 96, 56),
       "camel": (190, 140, 84)}
SILVER, GOLD = (196, 200, 206), (206, 170, 76)


def shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c)


def poly(d, pts, fill, outline=None):
    d.polygon(pts, fill=fill, outline=outline)


def texture(img, mask, kind, base, rng):
    """Apply surface texture inside mask."""
    arr = np.asarray(img).astype(np.float32)
    h, w = arr.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    t = np.zeros((h, w), np.float32)
    if kind == "leather":
        n = rng.normal(0, 1, (h // 6 + 1, w // 6 + 1)).astype(np.float32)
        n = np.asarray(Image.fromarray(n).resize((w, h), Image.BICUBIC))
        t = 7 * n + 22 * np.sin((xx + yy * 0.4) / 38.0) ** 3
    elif kind == "denim":
        t = 10 * np.sin((xx + yy) / 2.2) + rng.normal(0, 5, (h, w))
    elif kind == "knit":
        t = 16 * np.sin(xx / 4.5) + rng.normal(0, 4, (h, w))
    elif kind == "quilt":
        t = 30 * np.abs(np.sin(yy / 46.0)) - 12 + rng.normal(0, 2, (h, w))
    elif kind == "cotton":
        t = rng.normal(0, 4, (h, w))
    elif kind == "nylon":
        t = 9 * np.sin(yy / 30.0 + xx / 120.0) + rng.normal(0, 2, (h, w))
    m = (np.asarray(mask) > 127)[..., None]
    arr = np.where(m, np.clip(arr + t[..., None], 0, 255), arr)
    return Image.fromarray(arr.astype(np.uint8))


def draw_garment(kind, color, tex, hw=SILVER, pose=0.0, rng=None, **o):
    """Return an RGBA garment image (transparent bg) on a W x H canvas. pose = sleeve swing."""
    rng = rng or np.random.default_rng(0)
    S = 2
    img = Image.new("RGB", (W * S, H * S), (0, 0, 0))
    mask = Image.new("L", (W * S, H * S), 0)
    d = ImageDraw.Draw(img); md = ImageDraw.Draw(mask)
    base = COL[color]
    dark = shade(base, 0.72)
    cx = W * S // 2

    def P(pts):
        return [(cx + x * S, y * S) for x, y in pts]

    def both(pts, f=base):
        poly(d, P(pts), f); poly(md, P(pts), 255)

    if kind in ("jacket", "blazer", "bomber", "puffer", "denimjacket", "cardigan", "sweater"):
        top = 190
        length = o.get("length", 420)       # body length
        bw = o.get("bw", 215)               # half body width
        sl = o.get("sleeve", 470)
        s = pose                              # sleeve swing (px)
        bot = top + length
        hem_in = o.get("hem_in", 0)
        # sleeves first (behind body)
        for sign in (-1, 1):
            sx = sign * bw
            pts = [(sx * 0.93, top + 8), (sx + sign * 98 + sign * s, top + sl * 0.55 + 20), (sx + sign * 80 + sign * s * 1.5, top + sl),
                   (sx + sign * 8 + sign * s * 1.5, top + sl + 10), (sx * 0.9 + sign * 6, top + sl * 0.5), (sx * 0.8, top + 200)]
            both(pts, dark if kind != "sweater" else base)
        body = [(-bw * 0.62, top - 10), (-bw, top + 40), (-bw * 0.96, bot - 20), (-bw + hem_in, bot), (bw - hem_in, bot),
                (bw * 0.96, bot - 20), (bw, top + 40), (bw * 0.62, top - 10), (bw * 0.28, top - 28), (0, top + 6), (-bw * 0.28, top - 28)]
        both(body)
        neck = o.get("neck", "collar")
        if neck == "collar":
            both([(-bw * 0.30, top - 30), (-bw * 0.52, top - 4), (-bw * 0.14, top + 50), (0, top + 8)], dark)
            both([(bw * 0.30, top - 30), (bw * 0.52, top - 4), (bw * 0.14, top + 50), (0, top + 8)], dark)
        elif neck == "crew":
            both([(-bw * 0.30, top - 34), (bw * 0.30, top - 34), (bw * 0.26, top - 2), (-bw * 0.26, top - 2)], shade(base, 0.85))
            poly(md, P([(-bw * 0.2, top - 34), (bw * 0.2, top - 34), (0, top + 20)]), 0)
            poly(d, P([(-bw * 0.2, top - 34), (bw * 0.2, top - 34), (0, top + 20)]), (205, 190, 178))
        elif neck == "vneck":
            poly(md, P([(-bw * 0.2, top - 34), (bw * 0.2, top - 34), (0, top + 90)]), 0)
            poly(d, P([(-bw * 0.2, top - 34), (bw * 0.2, top - 34), (0, top + 90)]), (205, 190, 178))
        img_t = texture(img, mask, tex, base, rng)
        d = ImageDraw.Draw(img_t)
        # details (drawn after texture, not masked)
        if kind in ("jacket", "bomber", "denimjacket", "puffer"):
            d.line(P([(0, top + 8), (0, bot)]), fill=shade(hw, 0.8), width=5 * S)       # centre zip
            for yy in range(top + 20, bot, 24):
                d.line(P([(-6, yy), (6, yy)]), fill=hw, width=3 * S)
            d.rectangle([cx - 12 * S, (top + 20) * S, cx + 12 * S, (top + 50) * S], fill=hw)
        if o.get("pockets") == "zip":
            for sign in (-1, 1):
                y0 = bot - 150
                d.line(P([(sign * bw * 0.42, y0), (sign * bw * 0.58, y0 + 100)]), fill=hw, width=5 * S)
        if o.get("pockets") == "flap":
            for sign in (-1, 1):
                d.rectangle([cx + (sign * bw * 0.5 - 40) * S, (bot - 130) * S, cx + (sign * bw * 0.5 + 40) * S, (bot - 100) * S], outline=dark, width=3 * S)
        if o.get("sleeve_zips"):
            for sign in (-1, 1):
                x0 = sign * (bw + 70 + s * 0.8)
                d.line(P([(x0, top + 320), (x0 + sign * 8, top + sl - 20)]), fill=hw, width=4 * S)
        if o.get("buttons"):
            for yy in range(top + 40, bot - 10, 70):
                d.ellipse([cx - 9 * S, yy * S - 9 * S, cx + 9 * S, yy * S + 9 * S], fill=shade(base, 0.5), outline=hw)
        if o.get("rib_hem"):
            for sign in (-1, 1):
                for k in range(0, 14):
                    xx = sign * (bw + 8 + s * 1.5 + k * 5) if False else None
            d.rectangle([cx - (bw - hem_in) * S, (bot - 30) * S, cx + (bw - hem_in) * S, bot * S], fill=shade(base, 0.8))
            for xx in range(int(-bw + hem_in), int(bw - hem_in), 8):
                d.line(P([(xx, bot - 30), (xx, bot)]), fill=shade(base, 0.6), width=2 * S)
        if o.get("rib_all"):
            for xx in range(int(-bw), int(bw), 12):
                d.line(P([(xx, top + 20), (xx, bot - 4)]), fill=shade(base, 0.86), width=3 * S)
        if o.get("stripe"):
            d.line(P([(-bw, top + 120), (bw, top + 120)]), fill=o["stripe"], width=10 * S)
        out = img_t
    elif kind in ("jeans", "trousers"):
        top, bot, hw_ = 160, 990, 190
        leg = o.get("leg", 105)
        both([(-hw_, top), (hw_, top), (hw_ + 10, top + 120), (leg + 60 + pose, bot), (leg - 70 + pose, bot), (0, top + 330),
              (-leg + 70 - pose, bot), (-leg - 60 - pose, bot), (-hw_ - 10, top + 120)])
        out = texture(img, mask, tex, base, rng); d = ImageDraw.Draw(out)
        d.rectangle([cx - hw_ * S, top * S, cx + hw_ * S, (top + 40) * S], fill=shade(base, 0.7))
        d.line(P([(0, top + 40), (0, top + 330)]), fill=shade(base, 0.55), width=3 * S)
        d.ellipse([cx - 10 * S, (top + 8) * S, cx + 10 * S, (top + 28) * S], fill=hw)
        if tex == "denim":
            for sign in (-1, 1):
                d.line(P([(sign * 190, top + 120), (sign * 150, top + 310)]), fill=(210, 200, 170), width=3 * S)
    elif kind == "dress":
        top = 150
        both([(-95, top), (95, top), (110, top + 220), (320 + pose, 1030), (-320 - pose, 1030), (-110, top + 220)])
        both([(-95, top), (-60, top - 40), (-30, top), (30, top), (60, top - 40), (95, top)], shade(base, 0.9))
        out = texture(img, mask, tex, base, rng); d = ImageDraw.Draw(out)
        d.rectangle([cx - 112 * S, (top + 215) * S, cx + 112 * S, (top + 240) * S], fill=shade(base, 0.7))
    elif kind == "sneaker":
        both([(-330, 700), (-300, 520), (-120, 470), (40, 560), (250, 590), (330, 680), (330, 780), (-330, 780)], base)
        both([(-330, 780), (330, 780), (340, 840), (-340, 840)], (236, 236, 232))
        out = texture(img, mask, tex, base, rng); d = ImageDraw.Draw(out)
        for k in range(5):
            d.line(P([(-60 + k * 38, 520 + k * 14), (-30 + k * 38, 560 + k * 14)]), fill=(240, 240, 240), width=5 * S)
        d.line(P([(-300, 740), (300, 740)]), fill=shade(base, 0.6), width=4 * S)
    else:
        raise ValueError(kind)
    rgba = out.convert("RGBA"); rgba.putalpha(mask)
    # soft inner lighting
    return rgba.resize((W, H), Image.LANCZOS)


def listing_photo(g, seed):
    rng = np.random.default_rng(seed)
    bg = Image.new("RGB", (W, H), (246, 245, 243))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh.paste((0, 0, 0, 70), mask=g.getchannel("A"))
    sh = sh.filter(ImageFilter.GaussianBlur(22)).transform((W, H), Image.AFFINE, (1, 0, -10, 0, 1, -14))
    bg.paste(sh, (0, 0), sh)
    bg.paste(g, (0, 0), g)
    return bg


def closet_photo(g, seed, cond):
    rng = np.random.default_rng(seed)
    r = random.Random(seed)
    wall = [(200, 188, 170), (150, 150, 158), (176, 140, 104), (214, 210, 200), (120, 128, 118)][cond % 5]
    bg = Image.new("RGB", (W, H), wall)
    arr = np.asarray(bg).astype(np.float32)
    yy, xx = np.mgrid[0:H, 0:W]
    if cond % 2 == 0:   # wood planks / wall texture
        arr += 10 * np.sin(xx / 9.0 + 0.3 * np.sin(yy / 50.0))[..., None]
        arr += 14 * (np.floor(yy / 160) % 2)[..., None] * -1
    else:               # closet door edge + shelf
        arr[:, : 90 + 30 * cond] *= 0.78
        arr[int(H * 0.88):] *= 0.7
    arr += rng.normal(0, 3, arr.shape)
    bg = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(bg)
    # clutter: other fabric blobs at the edges
    for _ in range(3):
        x0 = r.choice([-80, W - 140]); y0 = r.randint(60, H - 300)
        d.ellipse([x0, y0, x0 + 220, y0 + 280], fill=tuple(r.randint(40, 200) for _ in range(3)))
    # hanger
    d.line([(W // 2, 60), (W // 2, 150)], fill=(90, 90, 90), width=8)
    d.arc([W // 2 - 26, 40, W // 2 + 26, 100], 200, 520, fill=(90, 90, 90), width=8)
    d.line([(W // 2, 150), (W // 2 - 260, 235)], fill=(110, 90, 70), width=9)
    d.line([(W // 2, 150), (W // 2 + 260, 235)], fill=(110, 90, 70), width=9)
    g2 = g.copy()
    # lighting: strong side light + vignette
    a = np.asarray(g2).astype(np.float32)
    grad = 0.72 + 0.5 * (xx / W) if cond % 2 == 0 else 1.15 - 0.45 * (xx / W)
    a[..., :3] *= grad[..., None]
    g2 = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGBA")
    bg.paste(g2, (0, 0), g2)
    # camera: rotate, perspective, crop/zoom
    ang = r.uniform(-14, 14)
    bg = bg.rotate(ang, resample=Image.BICUBIC, expand=False, fillcolor=wall)
    c = np.array([1 + r.uniform(-.0004, .0004), r.uniform(-.0003, .0003), 0, r.uniform(-.0003, .0003), 1 + r.uniform(-.0004, .0004), 0, r.uniform(-4e-4, 4e-4), r.uniform(-4e-4, 4e-4)])
    bg = bg.transform((W, H), Image.PERSPECTIVE, tuple(c), Image.BICUBIC, fillcolor=wall)
    z = r.uniform(0.78, 1.0)
    cw, ch = int(W * z), int(H * z)
    x0 = r.randint(0, W - cw); y0 = r.randint(0, H - ch)
    bg = bg.crop((x0, y0, x0 + cw, y0 + ch)).resize((W * 3 // 4, H * 3 // 4), Image.LANCZOS)
    bg = bg.filter(ImageFilter.GaussianBlur(r.uniform(0.8, 1.8)))
    arr = np.asarray(bg).astype(np.float32)
    arr += rng.normal(0, 6, arr.shape)
    arr = (arr - 128) * r.uniform(0.85, 1.0) + 128 + r.uniform(-12, 12)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


# (key, kind, color, texture, kwargs, description for the catalog)
CATALOG = [
    ("black_crop_leather_silver", "jacket", "black", "leather", dict(hw=SILVER, length=300, bw=205, hem_in=10, pockets="zip", sleeve_zips=True), "black cropped leather jacket with silver zippers"),
    ("black_crop_leather_gold", "jacket", "black", "leather", dict(hw=GOLD, length=300, bw=205, hem_in=10, pockets="zip", sleeve_zips=True), "black cropped leather jacket with gold hardware"),
    ("black_long_leather", "jacket", "black", "leather", dict(hw=SILVER, length=500, bw=220, pockets="flap"), "black long leather jacket"),
    ("black_denim_jacket", "denimjacket", "black", "denim", dict(hw=SILVER, length=390, bw=215, buttons=True, pockets="flap", neck="collar"), "black denim jacket"),
    ("black_bomber", "bomber", "black", "nylon", dict(hw=SILVER, length=360, bw=215, rib_hem=True, hem_in=20, neck="crew"), "black nylon bomber jacket"),
    ("black_puffer", "puffer", "black", "quilt", dict(hw=SILVER, length=440, bw=235, neck="crew"), "black puffer jacket"),
    ("black_blazer", "blazer", "black", "cotton", dict(length=470, bw=205, buttons=True), "black tailored blazer"),
    ("brown_leather", "jacket", "brown", "leather", dict(hw=GOLD, length=360, bw=215, pockets="flap"), "brown leather jacket"),
    ("cream_rib_sweater", "sweater", "cream", "knit", dict(length=430, bw=205, neck="crew", rib_all=True, rib_hem=True, hem_in=14), "cream ribbed sweater"),
    ("ivory_cardigan", "cardigan", "ivory", "knit", dict(length=470, bw=215, neck="vneck", buttons=True), "ivory knit cardigan"),
    ("navy_sweater", "sweater", "navy", "knit", dict(length=430, bw=205, neck="crew", rib_hem=True, hem_in=14), "navy crewneck sweater"),
    ("blue_jeans", "jeans", "blue", "denim", dict(), "blue straight jeans"),
    ("black_trousers", "trousers", "black", "cotton", dict(), "black tailored trousers"),
    ("red_dress", "dress", "red", "cotton", dict(), "red dress"),
    ("white_sneakers", "sneaker", "white", "cotton", dict(), "white sneakers"),
]
# Garments that are NOT in the catalog (used for the absent-garment test)
ABSENT = [
    ("green_trench", "jacket", "green", "cotton", dict(length=560, bw=225, buttons=True, pockets="flap", neck="collar"), "green trench coat"),
    ("yellow_dress", "dress", "yellow", "cotton", dict(), "yellow dress"),
    ("olive_puffer_vest", "puffer", "olive", "quilt", dict(length=400, bw=235, neck="crew"), "olive puffer"),
]


def render_all(outdir, with_absent=True):
    out = Path(outdir)
    (out / "listing").mkdir(parents=True, exist_ok=True)
    (out / "closet").mkdir(parents=True, exist_ok=True)
    seed = 100
    for key, kind, color, tex, kw, desc in CATALOG + (ABSENT if with_absent else []):
        seed += 1
        kw0 = kw
        kw = dict(kw)
        hw = kw.pop("hw", SILVER)
        lg = draw_garment(kind, color, tex, hw=hw, pose=0, rng=np.random.default_rng(seed), **kw)
        cg = draw_garment(kind, color, tex, hw=hw, pose=40, rng=np.random.default_rng(seed + 5000), **kw)  # different pose/noise
        if (key, kind, color, tex, kw0, desc) not in ABSENT:   # absent garments only get a search photo
            listing_photo(lg, seed).save(out / "listing" / f"{key}.jpg", quality=92)
        closet_photo(cg, seed, seed).save(out / "closet" / f"{key}.jpg", quality=88)


if __name__ == "__main__":
    render_all(sys.argv[1] if len(sys.argv) > 1 else "demo_images")
    print("rendered")
