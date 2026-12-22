"""Build the synthetic Form 16 + AIS stress set.

usage: python scripts/make_dataset.py --n 120 --out data/stress --seed 7
Each case gets one stress kind applied to all three pages, so results can be cut by kind.
Splits: dev (tune thresholds) and test (report), fixed by seed.
"""
import argparse, json, random, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image
from pramaan.synth import make_case, write_case
from pramaan import stress

ap = argparse.ArgumentParser()
ap.add_argument("--n", type=int, default=120)
ap.add_argument("--out", default="data/stress")
ap.add_argument("--seed", type=int, default=7)
a = ap.parse_args()
rng = random.Random(a.seed)
out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
index = []
for i in range(a.n):
    cid = f"case_{i:04d}"
    c = make_case(rng, cid)
    kind = stress.KINDS[i % len(stress.KINDS)]
    meta = write_case(c, out / cid)
    notes = {}
    for page, info in meta["pages"].items():
        p = out / cid / info["file"]
        img, note = stress.apply(Image.open(p).convert("RGB"), kind, rng, info["boxes"])
        img.save(p)
        if note: notes[page] = note
    meta["stress"] = kind; meta["stress_notes"] = notes
    meta["split"] = "dev" if rng.random() < 0.4 else "test"
    (out / cid / "truth.json").write_text(json.dumps(meta, indent=1))
    index.append({"case_id": cid, "stress": kind, "split": meta["split"], "issues": [x["type"] for x in c.expected["issues"]]})
(out / "index.json").write_text(json.dumps(index, indent=1))
from collections import Counter
print(len(index), Counter(x["split"] for x in index), Counter(t for x in index for t in x["issues"]))
