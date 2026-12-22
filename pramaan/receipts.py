"""Public benchmark: CORD v2 receipts (CC BY 4.0, naver-clova-ix/cord-v2, test split).

Same trust layer, receipt fields instead of tax fields. The cross-field rule is
subtotal + tax + service - discount = total. No crop pass (no fixed layout), so the
signals are: JSON pass vs Markdown pass, token probability, the rule, and abstention.
"""
from __future__ import annotations

import json
import re

from . import schema, rules

CORD = {
    "total_price": ("amount", "What is the total amount to pay on this receipt?", None),
    "subtotal_price": ("amount", "What is the subtotal before tax and service?", None),
    "tax_price": ("amount", "What tax amount is shown? Answer 0 if none.", None),
    "service_price": ("amount", "What service charge is shown? Answer 0 if none.", None),
    "discount_price": ("amount", "What discount is shown? Answer 0 if none.", None),
}
schema.PAGES["cord"] = CORD


def check_cord(v: dict) -> list:
    if v.get("total_price") is None or v.get("subtotal_price") is None:
        return []
    s = v["subtotal_price"] + (v.get("tax_price") or 0) + (v.get("service_price") or 0) - abs(v.get("discount_price") or 0)
    return [("R.total", ["subtotal_price", "tax_price", "service_price", "discount_price", "total_price"],
             abs(s - v["total_price"]) <= max(2, 0.001 * v["total_price"]))]


rules.CHECKS["cord"] = check_cord


def _num(s):
    if s is None:
        return None
    if isinstance(s, list):
        s = s[0] if s else None
        if s is None:
            return None
    d = re.sub(r"[^\d-]", "", str(s))
    return int(d) if d not in ("", "-") else None


def cord_truth(gt_json: str) -> dict:
    """Ground truth amounts as integers of the printed digits (CORD prices have no decimals in practice).
    A field absent from the receipt counts as 0 for tax/service/discount and None for total/subtotal."""
    g = json.loads(gt_json)["gt_parse"]
    sub = g.get("sub_total") or {}
    tot = g.get("total") or {}
    if isinstance(sub, list): sub = sub[0] if sub else {}
    if isinstance(tot, list): tot = tot[0] if tot else {}
    return {"total_price": _num(tot.get("total_price")), "subtotal_price": _num(sub.get("subtotal_price")),
            "tax_price": _num(sub.get("tax_price")) or 0, "service_price": _num(sub.get("service_price")) or 0,
            "discount_price": abs(_num(sub.get("discount_price")) or 0)}


def md_extract(md: str) -> dict:
    out = {k: None for k in CORD}
    pats = {"total_price": r"^(?!.*sub).*\b(total|grand total|amount due)\b", "subtotal_price": r"sub\s*-?\s*total",
            "tax_price": r"\b(tax|pb1|ppn|vat)\b", "service_price": r"\b(service|svc)\b", "discount_price": r"\b(disc|discount)\b"}
    for line in md.splitlines():
        nums = re.findall(r"-?\d[\d.,]*", line)
        if not nums:
            continue
        for k, p in pats.items():
            if out[k] is None and re.search(p, line, re.I):
                out[k] = schema.normalise("amount", nums[-1])
    for k in ("tax_price", "service_price", "discount_price"):
        out[k] = out[k] or 0
    return out
