"""Score the trust layer on the synthetic stress set.

    python scripts/evaluate.py --data data/stress --readings readings/patram   # real Patram readings (from Kaggle)
    python scripts/evaluate.py --data data/stress --simulate                   # pipeline test only, never reported

Threshold is chosen on the dev split (lowest accept score that keeps accepted-error <= target),
then reported on the test split. Baseline = single schema pass, everything accepted.
"""
import argparse, json, sys
from collections import defaultdict
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pramaan.schema import PAGES, matches
from pramaan.trust import assess_page, apply_threshold, cross_doc, blocked, guard_set
from pramaan.reconcile import reconcile

ap = argparse.ArgumentParser()
ap.add_argument("--data", default="data/stress")
ap.add_argument("--readings")
ap.add_argument("--simulate", action="store_true")
ap.add_argument("--target", type=float, default=0.005, help="max error rate among accepted fields on dev")
ap.add_argument("--out", default="eval/results")
a = ap.parse_args()
data = Path(a.data)
index = json.loads((data / "index.json").read_text())

def load_reading(cid, page, truth):
    if a.simulate:
        from pramaan.backends import SimReader
        from pramaan.reader import SimPageReader
        return SimPageReader(SimReader(seed=hash((cid, page)) % 10**6), truth).read_page(None, page, None)
    return json.loads((Path(a.readings) / cid / f"{page}.json").read_text())

cases = []
for it in index:
    cid = it["case_id"]
    truth = json.loads((data / cid / "truth.json").read_text())
    pages = {p: assess_page(p, load_reading(cid, p, truth)) for p in PAGES if p != "cord"}
    guard_set(pages["form16_part_a"], pages["form16_part_b"], pages["ais"])
    cases.append((it, truth, pages))

def field_rows(split):
    for it, truth, pages in cases:
        if it["split"] != split: continue
        struck = truth.get("stress_notes", {})
        for p, ass in pages.items():
            for f, d in ass["decisions"].items():
                gt = truth["fields"][p][f]
                ok = d["value"] is not None and matches(PAGES[p][f][0], d["value"], gt)
                should_review = struck.get(p) == f  # a struck-through printed value must go to a person
                yield it, p, f, d, ok, should_review, ass

def score_at(t, split):
    acc = err = rev = abst = n = 0
    for it, p, f, d, ok, sr, ass in field_rows(split):
        n += 1
        status = "abstain" if d["value"] is None else "review" if blocked(ass, d) else "accept" if d["score"] >= t else "review"
        if status == "accept":
            acc += 1
            err += (not ok) or sr
        elif status == "review": rev += 1
        else: abst += 1
    return {"t": t, "n": n, "accepted": acc, "coverage": acc / n, "accepted_errors": err,
            "accepted_error_rate": err / max(acc, 1), "review": rev, "abstain": abst}

ts = sorted({d["score"] for _, _, _, d, *_ in field_rows("dev") if d["score"] is not None})
dev_curve = [score_at(t, "dev") for t in ts[::max(1, len(ts) // 200)]]
ok_ts = [r for r in dev_curve if r["accepted_error_rate"] <= a.target]
t_star = min((r["t"] for r in ok_ts), default=max(ts))
test = score_at(t_star, "test")
test_curve = [score_at(t, "test") for t in ts[::max(1, len(ts) // 60)]]

# baseline: one schema pass, accept everything it returns
base = defaultdict(int)
for it, truth, pages in cases:
    if it["split"] != "test": continue
    for p in pages:
        r = load_reading(it["case_id"], p, truth)
        for f, x in r["fields"].items():
            base["n"] += 1
            if x.get("schema") is None: base["abstain"] += 1; continue
            base["accepted"] += 1
            if not matches(PAGES[p][f][0], x["schema"], truth["fields"][p][f]) or truth.get("stress_notes", {}).get(p) == f:
                base["errors"] += 1
baseline = {"coverage": base["accepted"] / base["n"], "accepted_error_rate": base["errors"] / max(base["accepted"], 1),
            "accepted_errors": base["errors"], "n": base["n"]}

# by stress kind on test
by_kind = defaultdict(lambda: defaultdict(int))
for it, p, f, d, ok, sr, ass in field_rows("test"):
    k = by_kind[it["stress"]]; k["n"] += 1
    if d["value"] is not None and not blocked(ass, d) and d["score"] >= t_star:
        k["acc"] += 1; k["err"] += (not ok) or sr
by_kind = {k: {"coverage": v["acc"] / v["n"], "accepted_error_rate": v["err"] / max(v["acc"], 1), "n": v["n"]} for k, v in by_kind.items()}

# issue detection (Form 16 vs AIS, and Form 16 arithmetic) on test
tp = fp = fn = 0
tp2 = fp2 = fn2 = 0  # issues raised at all: sure findings plus "check this" items sent to a person
inj_flag = inj_total = 0
for it, truth, pages in cases:
    if it["split"] != "test": continue
    for ass in pages.values(): apply_threshold(ass, t_star)
    found = reconcile(pages["form16_part_a"], pages["form16_part_b"], pages["ais"])
    found_types = {x["type"] for x in found if x["status"] == "finding"} | \
                  ({"form16_arithmetic"} if pages["form16_part_b"]["doc_issues"] or cross_doc(pages["form16_part_a"], pages["form16_part_b"]) else set())
    exp = {x["type"] for x in truth["expected"]["issues"]}
    tp += len(found_types & exp); fp += len(found_types - exp); fn += len(exp - found_types)
    raised = {x["type"] for x in found if x["type"] in ("tds_mismatch", "undeclared_income", "pan_mismatch")} | \
             ({"form16_arithmetic"} if pages["form16_part_b"]["failed_rules"] else set())
    tp2 += len(raised & exp); fp2 += len(raised - exp); fn2 += len(exp - raised)
    if it["stress"].startswith("injection"):
        inj_total += 1; inj_flag += any(pg["injection"] for pg in pages.values())

res = {"reader": "SIMULATED (pipeline test only)" if a.simulate else "Patram 1.5",
       "threshold": t_star, "dev_target_error": a.target, "test": test, "baseline_test": baseline,
       "by_stress_test": by_kind, "issues_test": {"tp": tp, "fp": fp, "fn": fn,
       "precision": tp / max(tp + fp, 1), "recall": tp / max(tp + fn, 1)},
       "issues_raised_test": {"tp": tp2, "fp": fp2, "fn": fn2,
       "precision": tp2 / max(tp2 + fp2, 1), "recall": tp2 / max(tp2 + fn2, 1)},
       "injection_pages_flagged": f"{inj_flag}/{inj_total}", "test_curve": test_curve}
out = Path(a.out) / ("simulated" if a.simulate else "patram"); out.mkdir(parents=True, exist_ok=True)
(out / "results.json").write_text(json.dumps(res, indent=1))
print(json.dumps({k: v for k, v in res.items() if k != "test_curve"}, indent=1))
