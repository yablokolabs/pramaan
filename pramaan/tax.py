"""Indian salary tax maths for FY 2025-26 (AY 2026-27), used to build and check Form 16."""
from __future__ import annotations

NEW_SLABS = [(400000, 0.0), (800000, 0.05), (1200000, 0.10), (1600000, 0.15),
             (2000000, 0.20), (2400000, 0.25), (float("inf"), 0.30)]
OLD_SLABS = [(250000, 0.0), (500000, 0.05), (1000000, 0.20), (float("inf"), 0.30)]
STD_DED = {"new": 75000, "old": 50000}
CAP_80C = 150000


def round10(x: float) -> int:
    """Section 288A: total income rounded to the nearest ten rupees."""
    return int((x + 5) // 10 * 10)


def slab_tax(income: int, regime: str) -> int:
    slabs = NEW_SLABS if regime == "new" else OLD_SLABS
    tax, lower = 0.0, 0
    for upper, rate in slabs:
        if income > lower:
            tax += (min(income, upper) - lower) * rate
        lower = upper
    return int(round(tax))


def rebate_87a(income: int, tax: int, regime: str) -> int:
    if regime == "new":
        if income <= 1200000:
            return min(tax, 60000)
        # marginal relief: tax may not exceed income above 12 lakh
        return max(0, tax - (income - 1200000))
    return min(tax, 12500) if income <= 500000 else 0


def compute(f: dict) -> dict:
    """Fill derived Part B fields from the base salary inputs. Returns a new dict."""
    g = dict(f)
    g["gross_salary"] = g["salary_17_1"] + g["perq_17_2"] + g["profits_17_3"]
    g["std_deduction"] = STD_DED[g["regime"]]
    if g["regime"] == "new":
        g["exempt_10"] = 0
        g["prof_tax"] = 0
        g["ded_80c"] = 0
        g["ded_80d"] = 0
    g["income_salaries"] = g["gross_salary"] - g["exempt_10"] - g["std_deduction"] - g["prof_tax"]
    g["gross_total_income"] = g["income_salaries"] + g["other_income"]
    g["total_via"] = g["ded_80c"] + g["ded_80d"]
    g["taxable_income"] = round10(g["gross_total_income"] - g["total_via"])
    g["tax_on_income"] = slab_tax(g["taxable_income"], g["regime"])
    g["rebate_87a"] = rebate_87a(g["taxable_income"], g["tax_on_income"], g["regime"])
    after = g["tax_on_income"] - g["rebate_87a"]
    g["cess"] = int(round(after * 0.04))
    g["net_tax_payable"] = after + g["cess"]
    return g
