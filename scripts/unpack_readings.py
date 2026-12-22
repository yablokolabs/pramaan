"""Unpack the single readings_all.json that the Kaggle run writes into one file per page.

    python scripts/unpack_readings.py readings_all.json --out readings/patram

Gives readings/patram/<case_id>/<page>.json (what evaluate.py --readings expects) and
readings/patram/cord/<i>.json for the receipt benchmark.
"""
import argparse, json
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("src")
ap.add_argument("--out", default="readings/patram")
a = ap.parse_args()
allr = json.loads(Path(a.src).read_text())
out = Path(a.out)
n = 0
for cid, rec in allr.get("cases", {}).items():
    d = out / cid
    d.mkdir(parents=True, exist_ok=True)
    for page, r in rec.items():
        (d / f"{page}.json").write_text(json.dumps(r))
        n += 1
c = out / "cord"
c.mkdir(parents=True, exist_ok=True)
for i, r in allr.get("cord", {}).items():
    (c / f"{i}.json").write_text(json.dumps(r))
complete = sum(len(v) == 4 for v in allr.get("cases", {}).values())
print(f"cases {len(allr.get('cases', {}))} (complete {complete}), files {n}, receipts {len(allr.get('cord', {}))}")
