import io
import os
import sys
import tempfile
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="wardrobe-test-")
os.environ["WARDROBE_DATA"] = TMP
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from app import config  # noqa: E402
from app.main import app, db, embedder  # noqa: E402


@pytest.fixture()
def client():
    for it in db.list_items():
        c = TestClient(app)
        c.delete(f"/api/items/{it['id']}")
    config.PASSWORD = ""
    return TestClient(app)


def make_jpeg(color=(30, 30, 30), size=(400, 520), fmt="JPEG", mode="RGB"):
    im = Image.new(mode, size, (240, 240, 240) if mode == "RGB" else (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle([80, 60, size[0] - 80, size[1] - 60], fill=color if mode == "RGB" else color + (255,))
    b = io.BytesIO()
    im.save(b, fmt)
    return b.getvalue()


def image_files():
    return sorted(p.name for p in config.IMAGES_DIR.glob("*"))


needs_model = pytest.mark.skipif(not embedder.available, reason="run setup_model.py to enable photo search")
