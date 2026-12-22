"""Score the trust layer on the public CORD v2 receipts (test split, first 100 receipts).

    python scripts/evaluate_cord.py --readings readings/patram/cord --raw readings/cord_raw.json

Readings: the Markdown pass (qa) and ground truth come from the main Kaggle run. The JSON pass is taken
from cord_raw.json (Patram's raw answer text, re-read so that 60.000 keeps its thousands) when given.
Receipts are split dev/test with a fixed seed; the accept threshold is picked on dev and reported on test.
"""
import argparse, json, random, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import re
import pramaan.receipts  # noqa: F401  registers the cord page and its rule
from pramaan.receipts import md_extract
from pramaan.schema import PAGES, normalise, matches
from pramaan.reader import parse_json
from pramaan.trust import assess_page

ap = argparse.ArgumentParser()
ap.add_argument("--readings", default="readings/patram/cord")
ap.add_argument("--raw")
ap.add_argument("--target", type=float, default=0.02)
ap.add_argument("--out", default="eval/results/patram/cord.json")
a = ap.parse_args()

raw = json.loads(Path(a.raw).read_text()) if a.raw else {}
rng = random.Random(11)
recs = []
for f in sorted(Path(a.readings).glob("*.json")):
    i = f.stem
    r = json.loads(f.read_text())
    md = md_extract(r.get("markdown") or "")  # re-parse the saved Markdown with the fixed number parser
    for k in PAGES["cord"]:
        r["fields"][k]["qa"] = md.get(k)
        if k == "discount_price" and md.get(k) is not None:
            r["fields"][k]["qa"] = abs(md[k])  # receipts print discounts as -67,000; the benchmark stores 67000
    if i in raw:
        js = parse_json(raw[i]["text"])
        for k in PAGES["cord"]:
            v = normalise("amount", js.get(k))
            if v is None and k in ("tax_price", "service_price", "discount_price"):
                v = 0  # the JSON prompt asks for null when a line is absent; the benchmark scores absent as 0
            if k == "discount_price" and v is not None:
                v = abs(v)
            r["fields"][k]["schema"] = v
            r["fields"][k]["schema_prob"] = raw[i]["prob"]
    # CORD keeps only the digits of each price, so "365,000.00" is stored as 36500000. On receipts printed
    # with two decimals we also accept the read if it equals the price with its two decimal digits restored.
    r["cents"] = bool(re.search(r"\d[.,]\d{2}\s*$", r.get("markdown") or "", re.M))
    split = "dev" if rng.random() < 0.4 else "test"
    recs.append((i, split, r, assess_page("cord", r)))


def same(v, gt, cents):
    if v is None:
        return False
    return v == gt or (cents and abs(v * 100 - gt) < 100)


def rows(split):
    for i, s, r, ass in recs:
        if s != split:
            continue
        for k, d in ass["decisions"].items():
            gt = r["truth"].get(k)
            if gt is None:
                continue
            ok = same(d["value"], gt, r["cents"])
            yield k, d, ok, ass


def score(t, split):
    n = acc = err = 0
    for k, d, ok, ass in rows(split):
        n += 1
        if d["value"] is not None and not ass["blocked"] and d["score"] >= t:
            acc += 1
            err += not ok
    return {"t": t, "n": n, "accepted": acc, "coverage": acc / max(n, 1), "accepted_errors": err,
            "accepted_error_rate": err / max(acc, 1)}


ts = sorted({d["score"] for _, d, _, _ in rows("dev") if d["score"] is not None})
dev = [score(t, "dev") for t in ts]
good = [x for x in dev if x["accepted_error_rate"] <= a.target and x["accepted"] > 0]
t_star = min((x["t"] for x in good), default=max(ts))
test = score(t_star, "test")

bn = bacc = berr = 0
for i, s, r, ass in recs:
    if s != "test":
        continue
    for k, x in r["fields"].items():
        gt = r["truth"].get(k)
        if gt is None:
            continue
        bn += 1
        if x.get("schema") is None:
            continue
        bacc += 1
        berr += not same(x["schema"], gt, r["cents"])
res = {"benchmark": "CORD v2 test, receipts 0-99", "json_pass": "raw re-read" if raw else "run A (lossy floats)",
       "receipts": {"dev": sum(s == "dev" for _, s, _, _ in recs), "test": sum(s == "test" for _, s, _, _ in recs)},
       "threshold": t_star, "dev_target_error": a.target, "test": test,
       "baseline_test": {"coverage": bacc / max(bn, 1), "accepted_error_rate": berr / max(bacc, 1), "n": bn}}
Path(a.out).parent.mkdir(parents=True, exist_ok=True)
Path(a.out).write_text(json.dumps(res, indent=1))
print(json.dumps(res, indent=1))
