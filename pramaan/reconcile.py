"""Form 16 vs AIS: what to fix or declare before filing. Uses only values the trust layer accepted;
anything that rests on a value under review is reported as 'check this', never as a finding."""
from __future__ import annotations

TOL = 2


def reconcile(a: dict, b: dict, ais: dict) -> list:
    def val(page, f):
        d = page["decisions"].get(f)
        return (d["value"], d["status"]) if d else (None, "abstain")

    out = []
    for q in range(1, 5):
        f16, s1 = val(a, f"q{q}_tds")
        ais_v, s2 = val(ais, f"ais_q{q}_tds")
        if f16 is None or ais_v is None:
            out.append({"type": "tds_unreadable", "quarter": f"Q{q}", "status": "check"})
            continue
        if abs(f16 - ais_v) > TOL:
            sure = s1 == "accept" and s2 == "accept"
            out.append({"type": "tds_mismatch", "quarter": f"Q{q}", "form16_tds": f16, "ais_tds": ais_v,
                        "status": "finding" if sure else "check",
                        "advice": "Ask the employer to correct its TDS return (Form 24Q) so the credit shows in AIS before you file."})
    pan_a, sa = val(a, "employee_pan")
    pan_c, sc = val(ais, "ais_pan")
    if pan_a and pan_c and pan_a != pan_c:
        out.append({"type": "pan_mismatch", "status": "finding" if sa == sc == "accept" else "check"})
    interest, si = val(ais, "sft_interest")
    other, so = val(b, "other_income")
    if interest is not None and other is not None and interest > other + 1000:
        out.append({"type": "undeclared_income", "source": "SFT-016", "ais_amount": interest,
                    "form16_other_income": other, "status": "finding" if si == so == "accept" else "check",
                    "advice": "Declare this interest under Income from Other Sources in the return."})
    return out
