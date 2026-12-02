import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("WARDROBE_DATA", ROOT / "data")).resolve()
IMAGES_DIR = DATA_DIR / "images"
DB_PATH = DATA_DIR / "wardrobe.db"
MODELS_DIR = Path(os.environ.get("WARDROBE_MODELS", ROOT / "models")).resolve()
PASSWORD = os.environ.get("WARDROBE_PASSWORD", "")

# --- photo-search score bands (cosine similarity between CLIP image embeddings) -----------
# PROVISIONAL: fitted on a small synthetic stand-in set (README "Verification"). Re-check them with
# your own photos: python scripts/verify_photo_search.py DIR  prints a suggestion.
STRONG = float(os.environ.get("WARDROBE_STRONG", 0.70))
POSSIBLE = float(os.environ.get("WARDROBE_POSSIBLE", 0.60))

# --- how much a photo "looks like" the typed words may add to a text search --------------
TEXT_VISUAL_WEIGHT = float(os.environ.get("WARDROBE_TEXT_VISUAL_WEIGHT", 0.35))
TEXT_VISUAL_FLOOR = 0.17     # text-image cosine at/below this contributes nothing
TEXT_VISUAL_FULL = 0.30      # ... and at/above this contributes fully
