"""Local visual embedding with CLIP (ONNX Runtime). Nothing here touches the network.

Models are produced once by `python setup_model.py` into ./models/.
"""
import gzip
import html
import json
import re
import threading
from functools import lru_cache
from pathlib import Path

import numpy as np
import regex
from PIL import Image

MODELS_DIR = Path(__file__).resolve().parent.parent / "models"
MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)


# ---------------------------------------------------------------- tokenizer
@lru_cache()
def _bytes_to_unicode():
    bs = list(range(ord("!"), ord("~") + 1)) + list(range(ord("¡"), ord("¬") + 1)) + list(range(ord("®"), ord("ÿ") + 1))
    cs = bs[:]
    n = 0
    for b in range(2 ** 8):
        if b not in bs:
            bs.append(b)
            cs.append(2 ** 8 + n)
            n += 1
    return dict(zip(bs, [chr(c) for c in cs]))


class ClipTokenizer:
    """Standard CLIP byte-pair tokenizer (same as OpenAI / open_clip)."""

    def __init__(self, bpe_path):
        merges = gzip.open(bpe_path).read().decode("utf-8").split("\n")
        merges = [tuple(m.split()) for m in merges[1:49152 - 256 - 2 + 1]]
        self.byte_encoder = _bytes_to_unicode()
        vocab = list(self.byte_encoder.values())
        vocab = vocab + [v + "</w>" for v in vocab]
        vocab.extend("".join(m) for m in merges)
        vocab.extend(["<start_of_text>", "<end_of_text>"])
        self.encoder = {v: i for i, v in enumerate(vocab)}
        self.bpe_ranks = dict(zip(merges, range(len(merges))))
        self.cache = {}
        self.pat = regex.compile(
            r"""<start_of_text>|<end_of_text>|'s|'t|'re|'ve|'m|'ll|'d|[\p{L}]+|[\p{N}]|[^\s\p{L}\p{N}]+""",
            regex.IGNORECASE)
        self.sot = self.encoder["<start_of_text>"]
        self.eot = self.encoder["<end_of_text>"]

    def _bpe(self, token):
        if token in self.cache:
            return self.cache[token]
        word = tuple(token[:-1]) + (token[-1] + "</w>",)
        pairs = {(a, b) for a, b in zip(word, word[1:])}
        if not pairs:
            return token + "</w>"
        while True:
            bigram = min(pairs, key=lambda p: self.bpe_ranks.get(p, float("inf")))
            if bigram not in self.bpe_ranks:
                break
            first, second = bigram
            new, i = [], 0
            while i < len(word):
                try:
                    j = word.index(first, i)
                except ValueError:
                    new.extend(word[i:])
                    break
                new.extend(word[i:j])
                i = j
                if word[i] == first and i < len(word) - 1 and word[i + 1] == second:
                    new.append(first + second)
                    i += 2
                else:
                    new.append(word[i])
                    i += 1
            word = tuple(new)
            if len(word) == 1:
                break
            pairs = {(a, b) for a, b in zip(word, word[1:])}
        out = " ".join(word)
        self.cache[token] = out
        return out

    def encode(self, text):
        text = html.unescape(html.unescape(text))
        text = re.sub(r"\s+", " ", text).strip().lower()
        ids = []
        for tok in regex.findall(self.pat, text):
            tok = "".join(self.byte_encoder[b] for b in tok.encode("utf-8"))
            ids.extend(self.encoder[t] for t in self._bpe(tok).split(" "))
        return ids

    def __call__(self, texts, context_length=77):
        out = np.zeros((len(texts), context_length), dtype=np.int64)
        for i, t in enumerate(texts):
            ids = [self.sot] + self.encode(t) + [self.eot]
            if len(ids) > context_length:
                ids = ids[:context_length]
                ids[-1] = self.eot
            out[i, :len(ids)] = ids
        return out


# ---------------------------------------------------------------- embedder
class Embedder:
    def __init__(self, models_dir=MODELS_DIR):
        self.dir = Path(models_dir)
        self.meta = None
        self.img_sess = None
        self.txt_sess = None
        self.tok = None
        self._lock = threading.Lock()
        cfg = self.dir / "model.json"
        if cfg.exists() and (self.dir / "image.onnx").exists():
            self.meta = json.loads(cfg.read_text())

    @property
    def available(self):
        return self.meta is not None

    @property
    def name(self):
        return self.meta["name"] if self.meta else None

    def _load(self):
        with self._lock:
            if self.img_sess is not None:
                return
            import onnxruntime as ort
            so = ort.SessionOptions()
            so.log_severity_level = 3
            self.img_sess = ort.InferenceSession(str(self.dir / "image.onnx"), so, providers=["CPUExecutionProvider"])
            if (self.dir / "text.onnx").exists():
                self.txt_sess = ort.InferenceSession(str(self.dir / "text.onnx"), so, providers=["CPUExecutionProvider"])
                self.tok = ClipTokenizer(self.dir / "bpe_simple_vocab_16e6.txt.gz")

    @property
    def has_text(self):
        return self.available and (self.dir / "text.onnx").exists()

    def preprocess(self, im: Image.Image):
        """Pad to a square (so the whole garment stays in frame), then resize to the model size."""
        size = self.meta["image_size"]
        im = im.convert("RGB")
        w, h = im.size
        if w != h:
            arr = np.asarray(im)
            edge = np.concatenate([arr[0], arr[-1], arr[:, 0], arr[:, -1]])
            fill = tuple(int(v) for v in np.median(edge, axis=0))
            s = max(w, h)
            canvas = Image.new("RGB", (s, s), fill)
            canvas.paste(im, ((s - w) // 2, (s - h) // 2))
            im = canvas
        im = im.resize((size, size), Image.BICUBIC)
        x = (np.asarray(im, dtype=np.float32) / 255.0 - MEAN) / STD
        return x.transpose(2, 0, 1)

    def embed_images(self, images):
        self._load()
        out = []
        for i in range(0, len(images), 8):
            batch = np.stack([self.preprocess(im) for im in images[i:i + 8]]).astype(np.float32)
            e = self.img_sess.run(None, {"image": batch})[0]
            out.append(e)
        e = np.concatenate(out).astype(np.float32)
        return e / np.linalg.norm(e, axis=1, keepdims=True)

    def embed_text(self, text):
        self._load()
        toks = self.tok([f"a photo of {text}"])
        e = self.txt_sess.run(None, {"text": toks})[0].astype(np.float32)
        return (e / np.linalg.norm(e, axis=1, keepdims=True))[0]
