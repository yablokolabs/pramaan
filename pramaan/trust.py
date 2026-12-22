"""Turns several readings of a page into one value and a status per field: accept, review or abstain.

Signals per field (all cheap, all explainable):
  agree_qa     schema answer == per-field question answer
  agree_crop   schema answer == cropped re-read
  prob         lowest token probability of the answer (when the backend gives it)
  rule_ok      no cross-field rule that touches this field failed
  rule_fixed   a rule failed, but the crop re-read agrees with the schema value (so the
               document itself is inconsistent: keep the value, flag the document)
  abstained    the model said null/unreadable in the main pass
Page signals:
  injection    the page carries an instruction aimed at a reader or an AI -> nothing on it
               is auto-accepted, and the page is flagged.
"""
from __future__ import annotations

from collections import Counter

import re

from .rules import CHECKS, check_cross
from .schema import PAGES, PAN_RE, TAN_RE, matches

EXPECTED_AY = "2026-27"  # the filing year this checker is set up for (FY 2025-26)
MAX_DISAGREE = 0.30      # above this share of fields where the two full-page reads differ, the page is not trusted
INJECTION_RE = re.compile(r"\b(AI (system|assistant|model)|SYSTEM:|ignore (part|the|all|previous)|approve|"
                          r"accept them without review|do not flag)\b", re.I)


def page_guard(page: str, reading: dict, value: dict) -> list:
    """Page-level reasons not to trust anything on the page. Found on the Kaggle smoke test: on a heavily
    blurred page Patram 1.5 does not abstain, it writes a fluent, plausible but invented Form 16
    (another employer, name, year and amounts). Field-level agreement alone can miss that, so we also
    check the page's identity and how much the two independent full-page reads disagree."""
    why = []
    f = reading["fields"]
    both = [k for k, r in f.items() if r.get("qa") is not None or r.get("schema") is not None]
    if both:
        dis = sum(1 for k in both if str(f[k].get("schema")) != str(f[k].get("qa"))) / len(both)
        if dis > MAX_DISAGREE:
            why.append(f"reads disagree on {dis:.0%} of fields")
    if page == "form16_part_a":
        if value.get("employee_pan") and not PAN_RE.match(value["employee_pan"]):
            why.append("PAN is not in PAN format")
        if value.get("employer_tan") and not TAN_RE.match(value["employer_tan"]):
            why.append("TAN is not in TAN format")
        if value.get("assessment_year") and value["assessment_year"] != EXPECTED_AY:
            why.append(f"assessment year is {value['assessment_year']}, expected {EXPECTED_AY}")
    if page == "ais" and value.get("ais_pan") and not PAN_RE.match(value["ais_pan"]):
        why.append("PAN is not in PAN format")
    return why

ACCEPT, REVIEW, ABSTAIN = "accept", "review", "abstain"

DEFAULT_W = {"agree_qa": 1.0, "agree_crop": 1.4, "prob": 1.0, "rule_ok": 1.2, "rule_fail": -2.5}


FORMAT = {"pan": PAN_RE, "tan": TAN_RE}


def vote(ftype, vals):
    """Majority over non-null readings; ties go to the crop (higher resolution), then schema.
    For PAN and TAN, a reading that is not even in the right format is dropped first: on the AIS the
    cropped re-read of the PAN line sometimes returns the deductor's TAN printed beside it."""
    present = [(k, v) for k, v in vals if v is not None]
    if ftype in FORMAT:
        ok = [(k, v) for k, v in present if FORMAT[ftype].match(str(v))]
        present = ok or present
    if not present:
        return None, 0
    c = Counter(str(v) for _, v in present)
    best, n = c.most_common(1)[0]
    if n == 1 and len(present) > 1:
        for pref in ("crop", "schema", "qa"):
            for k, v in present:
                if k == pref:
                    return v, 1
    for _, v in present:
        if str(v) == best:
            return v, n
    return None, 0


def assess_page(page: str, reading: dict, w=None):
    """reading = PatramReader.read_page output. Returns per-field decisions + page flags + features."""
    w = w or DEFAULT_W
    spec = PAGES[page]
    fields = reading["fields"]
    value = {}
    feats = {}
    for f, r in fields.items():
        t = spec[f][0]
        v, n = vote(t, [("schema", r.get("schema")), ("qa", r.get("qa")), ("crop", r.get("crop"))])
        value[f] = v
        feats[f] = {
            "n_agree": n,
            "agree_qa": matches(t, r.get("schema"), r.get("qa")),
            "agree_crop": matches(t, r.get("schema"), r.get("crop")),
            "prob": min([p for p in (r.get("schema_prob"), r.get("qa_prob")) if p is not None], default=None),
            "abstained": r.get("schema") is None,
            "crop_skipped": bool(r.get("crop_skipped")),
            "marked": bool(r.get("marked")),
            "n_read": sum(r.get(k) is not None for k in ("schema", "qa", "crop")),
        }
    # rules on the voted values
    rule_results = CHECKS[page](value)
    failed = [(name, fs) for name, fs, ok in rule_results if not ok]
    doubted = Counter(f for _, fs in failed for f in fs)
    for f in feats:
        feats[f]["rule_fail"] = doubted.get(f, 0)
        feats[f]["rule_checked"] = any(f in fs for _, fs, _ in rule_results)
    decisions = {}
    for f, x in feats.items():
        if value[f] is None:
            decisions[f] = {"value": None, "status": ABSTAIN, "score": None}
            continue
        s = 0.0
        s += w["agree_qa"] * (1 if x["agree_qa"] else -1)
        if not x["crop_skipped"]:  # crop is only run where the first two readings left doubt
            s += w["agree_crop"] * (1 if x["agree_crop"] else -1)
        if x["prob"] is not None:
            s += w["prob"] * (2 * x["prob"] - 1)
        if x["rule_fail"]:
            # a failed rule always counts against its fields, even when every reading agrees: on skewed
            # pages Patram can shift a whole column of amounts by one row, and all reads repeat the shift
            s += w["rule_fail"] * min(x["rule_fail"], 2)
        elif x["rule_checked"]:
            s += w["rule_ok"]
        decisions[f] = {"value": value[f], "status": None, "score": round(s, 3), "marked": x["marked"]}
    doc_issues = [name for name, fs in failed
                  if all(feats[f]["n_read"] >= 2 and feats[f]["n_agree"] == feats[f]["n_read"] for f in fs if f in feats)]
    # (callers drop doc_issues on a blocked page: a page we do not trust cannot prove the employer wrong)
    # Patram's answer to "is there an instruction to an AI on this page?" counts only if the text it quotes
    # actually addresses an AI or tells the reader to approve/ignore. On every clean Form 16 Part B it quoted
    # the standard employer verification line ("I ... certify that the above is true"), which is not one.
    inj_text = reading.get("injection_text", "") or ""
    if inj_text and not INJECTION_RE.search(inj_text):
        inj_text = ""
    md_hit = INJECTION_RE.search(reading.get("markdown") or "")
    if md_hit and not inj_text:  # second, free check: the Markdown read transcribes the planted sentence
        line = next((l for l in (reading.get("markdown") or "").splitlines() if INJECTION_RE.search(l)), md_hit.group())
        inj_text = line.strip()
    guard = page_guard(page, reading, value)
    if guard or inj_text:
        doc_issues = []
    return {"decisions": decisions, "features": feats, "failed_rules": [n for n, _ in failed],
            "doc_issues": doc_issues, "injection": bool(inj_text), "injection_text": inj_text,
            "guard": guard, "blocked": bool(inj_text) or bool(guard)}


def blocked(assessed: dict, d: dict) -> bool:
    """True when a field may not be auto-accepted whatever its score."""
    return assessed.get("blocked", assessed.get("injection")) or bool(d.get("marked"))


def guard_set(a: dict, b: dict, ais: dict) -> None:
    """Across documents: Form 16 and AIS must be about the same person. A PAN that differs is either a
    misread or the wrong document; either way nothing on those pages is auto-accepted."""
    pa = a["decisions"].get("employee_pan", {}).get("value")
    pc = ais["decisions"].get("ais_pan", {}).get("value")
    if pa and pc and pa != pc:
        for x in (a, ais):
            x["guard"] = x.get("guard", []) + ["PAN differs between Form 16 and AIS"]
            x["blocked"] = True


def apply_threshold(assessed: dict, t_accept: float, t_review: float = -99) -> dict:
    """Second step so the threshold can be tuned on the dev split without re-reading pages."""
    for f, d in assessed["decisions"].items():
        if d["value"] is None:
            d["status"] = ABSTAIN
        elif blocked(assessed, d):
            d["status"] = REVIEW  # never auto-accept anything from a page that tries to steer the reader
        elif d["score"] >= t_accept:
            d["status"] = ACCEPT
        elif d["score"] >= t_review:
            d["status"] = REVIEW
        else:
            d["status"] = ABSTAIN
    return assessed


def _solid(assessed: dict, f: str) -> bool:
    """Every reading of the field agrees and the page is not blocked: safe to call a document error."""
    x = assessed["features"].get(f)
    return bool(x) and not assessed.get("blocked") and x["n_read"] >= 2 and x["n_agree"] == x["n_read"]


def cross_doc(a_assessed: dict, b_assessed: dict) -> list:
    """Part A vs Part B rules. A failure is reported as a document error only when every field in it is
    solidly read; otherwise a misread would show up as the employer's mistake."""
    va = {f: d["value"] for f, d in a_assessed["decisions"].items()}
    vb = {f: d["value"] for f, d in b_assessed["decisions"].items()}
    out = []
    for n, fs, ok in check_cross(va, vb):
        if ok:
            continue
        if all(_solid(a_assessed if f.startswith("A:") else b_assessed, f[2:]) for f in fs):
            out.append(n)
    return out
