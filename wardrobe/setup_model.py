#!/usr/bin/env python3
"""One-time model setup: download open CLIP weights and convert them to ONNX.

    pip install -r requirements-setup.txt     # torch etc., only needed for this step
    python setup_model.py                     # ViT-B/16 (default: more accurate, ~130 ms/photo on CPU)
    python setup_model.py --model vit_b_32    # ~3x faster per photo, a bit less accurate

The weights come from the open_clip GitHub release (LAION-400M, MIT-licensed code, open data).
After this the app runs fully offline with onnxruntime only.
"""
import argparse
import gzip
import json
import shutil
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "models"
BASE = "https://github.com/mlfoundations/open_clip/releases/download/v0.2-weights/"
MODELS = {
    "vit_b_32": dict(arch="ViT-B-32", file="vit_b_32-quickgelu-laion400m_e32-46683a32.pt", size=224),
    "vit_b_16": dict(arch="ViT-B-16", file="vit_b_16-laion400m_e32-55e67d44.pt", size=224),
}


def download(url, dest):
    if dest.exists():
        return
    print(f"downloading {url}")
    tmp = dest.with_suffix(".part")
    with urllib.request.urlopen(url) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length", 0))
        done = 0
        while chunk := r.read(1 << 20):
            f.write(chunk)
            done += len(chunk)
            if total:
                print(f"\r  {done >> 20} / {total >> 20} MB", end="", flush=True)
    print()
    tmp.rename(dest)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", choices=MODELS, default="vit_b_16")
    ap.add_argument("--keep-weights", action="store_true", help="keep the downloaded .pt file")
    a = ap.parse_args()
    spec = MODELS[a.model]
    OUT.mkdir(exist_ok=True)

    import numpy as np
    import onnx
    import open_clip
    import torch

    pt = OUT / spec["file"]
    download(BASE + spec["file"], pt)

    model, _, _ = open_clip.create_model_and_transforms(spec["arch"], pretrained=str(pt), force_quick_gelu=True)
    model.eval()

    class Img(torch.nn.Module):
        def __init__(s, m):
            super().__init__()
            s.m = m

        def forward(s, image):
            return s.m.encode_image(image)

    class Txt(torch.nn.Module):
        def __init__(s, m):
            super().__init__()
            s.m = m

        def forward(s, text):
            return s.m.encode_text(text)

    size = spec["size"]
    dummy_i = torch.randn(2, 3, size, size)
    tok = open_clip.get_tokenizer(spec["arch"])
    dummy_t = tok(["a photo of a black leather jacket", "cream ribbed sweater"])
    kw = dict(opset_version=17, dynamic_axes={"image": {0: "n"}, "embedding": {0: "n"}})
    try:
        torch.onnx.export(Img(model), (dummy_i,), str(OUT / "image.onnx"), input_names=["image"],
                          output_names=["embedding"], dynamo=False, **kw)
        torch.onnx.export(Txt(model), (dummy_t,), str(OUT / "text.onnx"), input_names=["text"],
                          output_names=["embedding"], dynamo=False,
                          opset_version=17, dynamic_axes={"text": {0: "n"}, "embedding": {0: "n"}})
    except TypeError:  # older torch without the dynamo kwarg
        torch.onnx.export(Img(model), (dummy_i,), str(OUT / "image.onnx"), input_names=["image"],
                          output_names=["embedding"], **kw)
        torch.onnx.export(Txt(model), (dummy_t,), str(OUT / "text.onnx"), input_names=["text"],
                          output_names=["embedding"], opset_version=17,
                          dynamic_axes={"text": {0: "n"}, "embedding": {0: "n"}})

    # tokenizer vocabulary (the app has its own small tokenizer, so torch isn't needed at runtime)
    vocab_src = Path(open_clip.__file__).parent / "bpe_simple_vocab_16e6.txt.gz"
    shutil.copy(vocab_src, OUT / "bpe_simple_vocab_16e6.txt.gz")

    # parity check: ONNX must agree with torch
    import onnxruntime as ort
    with torch.no_grad():
        ref_i = model.encode_image(dummy_i).numpy()
        ref_t = model.encode_text(dummy_t).numpy()
    oi = ort.InferenceSession(str(OUT / "image.onnx"), providers=["CPUExecutionProvider"]).run(None, {"image": dummy_i.numpy()})[0]
    ot = ort.InferenceSession(str(OUT / "text.onnx"), providers=["CPUExecutionProvider"]).run(None, {"text": dummy_t.numpy()})[0]

    def cos(a, b):
        return float(np.mean(np.sum(a * b, 1) / np.linalg.norm(a, axis=1) / np.linalg.norm(b, axis=1)))
    ci, ct = cos(ref_i, oi), cos(ref_t, ot)
    print(f"ONNX vs torch cosine: image {ci:.5f}, text {ct:.5f}")
    if ci < 0.999 or ct < 0.999:
        sys.exit("ONNX export does not match the torch model; aborting")

    (OUT / "model.json").write_text(json.dumps(dict(
        name=f"open_clip {spec['arch']} laion400m_e32", key=a.model, image_size=size, dim=int(oi.shape[1]))))
    if not a.keep_weights:
        pt.unlink()
    print("done:", ", ".join(f"{p.name} {p.stat().st_size >> 20}MB" for p in sorted(OUT.glob("*.onnx*"))))


if __name__ == "__main__":
    main()
