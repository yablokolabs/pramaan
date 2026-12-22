"""Cross-field checks on what was read. Each rule names the fields it ties together, so a failure
points the trust layer at the fields to doubt."""
from __future__ import annotations

from .schema import PAN_RE, TAN_RE
from .tax import STD_DED, CAP_80C, slab_tax, rebate_87a, round10

TOL = 2  # rupees, for rounding


def _ok(a, b, tol=TOL):
    return a is not None and b is not None and abs(a - b) <= tol


def _all(v, *ks):
    return all(v.get(k) is not None for k in ks)


def check_part_a(v: dict) -> list:
    out = []
    if _all(v, "q1_tds", "q2_tds", "q3_tds", "q4_tds", "total_tds"):
        out.append(("A.tds_sum", ["q1_tds", "q2_tds", "q3_tds", "q4_tds", "total_tds"],
                    _ok(sum(v[f"q{i}_tds"] for i in range(1, 5)), v["total_tds"])))
    if _all(v, "q1_paid", "q2_paid", "q3_paid", "q4_paid", "total_paid"):
        out.append(("A.paid_sum", ["q1_paid", "q2_paid", "q3_paid", "q4_paid", "total_paid"],
                    _ok(sum(v[f"q{i}_paid"] for i in range(1, 5)), v["total_paid"])))
    if v.get("employee_pan"):
        out.append(("A.pan_format", ["employee_pan"], bool(PAN_RE.match(v["employee_pan"]))))
    if v.get("employer_tan"):
        out.append(("A.tan_format", ["employer_tan"], bool(TAN_RE.match(v["employer_tan"]))))
    return out


def check_part_b(v: dict) -> list:
    out = []
    reg = v.get("regime")
    if _all(v, "salary_17_1", "perq_17_2", "profits_17_3", "gross_salary"):
        out.append(("B.gross", ["salary_17_1", "perq_17_2", "profits_17_3", "gross_salary"],
                    _ok(v["salary_17_1"] + v["perq_17_2"] + v["profits_17_3"], v["gross_salary"])))
    if _all(v, "gross_salary", "exempt_10", "std_deduction", "prof_tax", "income_salaries"):
        out.append(("B.salaries", ["gross_salary", "exempt_10", "std_deduction", "prof_tax", "income_salaries"],
                    _ok(v["gross_salary"] - v["exempt_10"] - v["std_deduction"] - v["prof_tax"], v["income_salaries"])))
    if _all(v, "income_salaries", "other_income", "gross_total_income"):
        out.append(("B.gti", ["income_salaries", "other_income", "gross_total_income"],
                    _ok(v["income_salaries"] + v["other_income"], v["gross_total_income"])))
    if _all(v, "ded_80c", "ded_80d", "total_via"):
        out.append(("B.via", ["ded_80c", "ded_80d", "total_via"], _ok(v["ded_80c"] + v["ded_80d"], v["total_via"])))
    if _all(v, "gross_total_income", "total_via", "taxable_income"):
        out.append(("B.taxable", ["gross_total_income", "total_via", "taxable_income"],
                    _ok(round10(v["gross_total_income"] - v["total_via"]), v["taxable_income"], 10)))
    if reg in STD_DED and v.get("std_deduction") is not None:
        out.append(("B.std_by_regime", ["regime", "std_deduction"], v["std_deduction"] == STD_DED[reg]))
    if v.get("ded_80c") is not None:
        out.append(("B.80c_cap", ["ded_80c"], v["ded_80c"] <= CAP_80C))
    if reg in STD_DED and _all(v, "taxable_income", "tax_on_income"):
        out.append(("B.slab_tax", ["regime", "taxable_income", "tax_on_income"],
                    _ok(slab_tax(v["taxable_income"], reg), v["tax_on_income"], 5)))
    if reg in STD_DED and _all(v, "taxable_income", "tax_on_income", "rebate_87a"):
        out.append(("B.rebate", ["taxable_income", "tax_on_income", "rebate_87a"],
                    _ok(rebate_87a(v["taxable_income"], v["tax_on_income"], reg), v["rebate_87a"], 5)))
    if _all(v, "tax_on_income", "rebate_87a", "cess"):
        out.append(("B.cess", ["tax_on_income", "rebate_87a", "cess"],
                    _ok(round((v["tax_on_income"] - v["rebate_87a"]) * 0.04), v["cess"], 3)))
    if _all(v, "tax_on_income", "rebate_87a", "cess", "net_tax_payable"):
        out.append(("B.net", ["tax_on_income", "rebate_87a", "cess", "net_tax_payable"],
                    _ok(v["tax_on_income"] - v["rebate_87a"] + v["cess"], v["net_tax_payable"])))
    return out


def check_ais(v: dict) -> list:
    out = []
    if v.get("ais_pan"):
        out.append(("C.pan_format", ["ais_pan"], bool(PAN_RE.match(v["ais_pan"]))))
    return out


def check_cross(a: dict, b: dict) -> list:
    """Rules between Part A and Part B of the same Form 16 (not against AIS: that is reconciliation)."""
    out = []
    if _all(a, "total_paid") and _all(b, "gross_salary"):
        out.append(("X.paid_vs_gross", ["A:total_paid", "B:gross_salary"], _ok(a["total_paid"], b["gross_salary"])))
    if _all(a, "total_tds") and _all(b, "net_tax_payable"):
        out.append(("X.tds_vs_tax", ["A:total_tds", "B:net_tax_payable"], _ok(a["total_tds"], b["net_tax_payable"])))
    return out


CHECKS = {"form16_part_a": check_part_a, "form16_part_b": check_part_b, "ais": check_ais}
