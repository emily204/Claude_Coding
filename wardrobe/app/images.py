"""Image upload handling: decode, fix orientation, downscale, make thumbnails."""
import io
import uuid

from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 80_000_000
MAX_SIDE = 1600
THUMB_SIDE = 480
MAX_UPLOAD_BYTES = 30 * 1024 * 1024


class BadImage(ValueError):
    pass


def load(data: bytes) -> Image.Image:
    if len(data) > MAX_UPLOAD_BYTES:
        raise BadImage("Image is larger than 30 MB")
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception as e:  # noqa: BLE001 - Pillow raises many types
        raise BadImage("That file is not a readable image (JPEG, PNG, WebP, GIF, BMP supported)") from e
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.getchannel("A"))
        im = bg
    elif im.mode != "RGB":
        im = im.convert("RGB")
    return im


def _fit(im, side):
    w, h = im.size
    s = side / max(w, h)
    if s >= 1:
        return im.copy()
    return im.resize((max(1, round(w * s)), max(1, round(h * s))), Image.LANCZOS)


def process(data: bytes):
    """Return (pil_image_for_embedding, full_jpeg_bytes, thumb_jpeg_bytes, width, height)."""
    im = _fit(load(data), MAX_SIDE)
    full = io.BytesIO()
    im.save(full, "JPEG", quality=88, optimize=True)
    th = io.BytesIO()
    _fit(im, THUMB_SIDE).save(th, "JPEG", quality=82, optimize=True)
    return im, full.getvalue(), th.getvalue(), im.size[0], im.size[1]


def new_names():
    base = uuid.uuid4().hex
    return f"{base}.jpg", f"{base}_t.jpg"
