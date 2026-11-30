r"""Give each machine-translated passage a second meaning-vector made from its ENGLISH . Reads <rag>\translations\<model>\<source>.jsonl (translate.py) and writes,
beside it, <source>.npy (vectors, float16) and <source>.ids.npy (passage ids, same order); search.py picks them up.
Uses half the processor's cores, ~1 passage/s. Skips sources whose vectors are already up to date.
    python -I -X utf8 -m kbengine.embed --kb <KB> [--model claude-opus-5-5]
"""
import argparse, glob, json, os, site, sys, time
sys.path.append(site.getusersitepackages())
import numpy as np
from kbengine.config import current

ap = argparse.ArgumentParser()
ap.add_argument("--model", default=current().translation_model)
args = ap.parse_args()

todo = []
for f in sorted(glob.glob(os.path.join(current().rag, "translations", args.model, "*.jsonl"))):
    recs = {}
    for line in open(f, encoding="utf-8"):
        r = json.loads(line)
        recs[r["id"]] = r["en"]                       # a later line for the same id wins
    ids = sorted(recs)
    out = f[:-len(".jsonl")]
    if os.path.exists(out + ".ids.npy") and np.load(out + ".ids.npy").tolist() == ids:
        print("up to date:", os.path.basename(out)); continue
    todo.append((out, ids, [recs[i] for i in ids]))

if todo:
    from sentence_transformers import SentenceTransformer
    import torch
    torch.set_num_threads(max(1, (os.cpu_count() or 2) // 2))
    model = SentenceTransformer(current().model, device="cpu")
    model.max_seq_length = 1024                         # English runs ~2x the Arabic's length; keep it whole
for out, ids, texts in todo:
    print(os.path.basename(out), len(texts), "passages", flush=True)
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
    vecs = np.zeros((len(texts), 1024), dtype=np.float16)
    t0, B = time.time(), 16
    for s in range(0, len(order), B):
        idx = order[s:s + B]
        vecs[idx] = model.encode([texts[i] for i in idx], batch_size=B, normalize_embeddings=True,
                                 show_progress_bar=False).astype(np.float16)
        done = s + len(idx)
        if done % 160 < B or done == len(order):
            el = time.time() - t0
            print("  %d/%d  %.0fs  (%.1f/s, ~%.0f min left)" % (done, len(order), el, done / el,
                  (len(order) - done) / (done / el) / 60), flush=True)
    np.save(out + ".tmp.npy", vecs)
    os.replace(out + ".tmp.npy", out + ".npy")
    np.save(out + ".ids.npy", np.array(ids, dtype=np.int64))
    print("  saved", out + ".npy")
