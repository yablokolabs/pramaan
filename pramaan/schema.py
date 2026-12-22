"""What we read from each page, how to ask for it, and how to normalise answers."""
from __future__ import annotations

import re

# field -> (type, question, section used for the cropped re-read)
PART_A = {
    "employer_name": ("text", "What is the name of the employer (deductor)?", "parties"),
    "employee_name": ("text", "What is the name of the employee?", "parties"),
    "employer_tan": ("tan", "What is the TAN of the deductor?", "parties"),
    "employee_pan": ("pan", "What is the PAN of the employee?", "parties"),
    "assessment_year": ("text", "What is the assessment year?", "parties"),
    **{f"q{i}_paid": ("amount", f"In the quarterly summary table, what is the amount paid/credited for Q{i}?", "quarters")
       for i in range(1, 5)},
    **{f"q{i}_tds": ("amount", f"In the quarterly summary table, what is the tax deducted for Q{i}?", "quarters")
       for i in range(1, 5)},
    "total_paid": ("amount", "In the quarterly summary table, what is the total amount paid/credited?", "quarters"),
    "total_tds": ("amount", "In the quarterly summary table, what is the total tax deducted?", "quarters"),
}

_B = [
    ("salary_17_1", "salary as per section 17(1)", "salary"),
    ("perq_17_2", "value of perquisites under section 17(2)", "salary"),
    ("profits_17_3", "profits in lieu of salary under section 17(3)", "salary"),
    ("gross_salary", "total gross salary (line 1(d))", "salary"),
    ("exempt_10", "allowances exempt under section 10", "salary"),
    ("std_deduction", "standard deduction under section 16(ia)", "salary"),
    ("prof_tax", "tax on employment under section 16(iii)", "salary"),
    ("income_salaries", "income chargeable under the head Salaries", "salary"),
    ("other_income", "other income reported by the employee", "tax"),
    ("gross_total_income", "gross total income", "tax"),
    ("ded_80c", "deduction under section 80C", "tax"),
    ("ded_80d", "deduction under section 80D", "tax"),
    ("total_via", "aggregate of deductible amount under Chapter VI-A", "tax"),
    ("taxable_income", "total taxable income", "tax"),
    ("tax_on_income", "tax on total income", "tax"),
    ("rebate_87a", "rebate under section 87A", "tax"),
    ("cess", "health and education cess", "tax"),
    ("net_tax_payable", "net tax payable", "tax"),
]
PART_B = {k: ("amount", f"What amount is shown for {label}?", sec) for k, label, sec in _B}
PART_B["regime"] = ("regime", "Is the employee opting out of taxation under section 115BAC(1A)? Answer Yes or No.", "salary")

AIS = {
    "ais_pan": ("pan", "What PAN is this Annual Information Statement for?", "tds"),
    **{f"ais_q{i}_paid": ("amount", f"In the TDS table, what amount paid is shown for quarter Q{i}?", "tds")
       for i in range(1, 5)},
    **{f"ais_q{i}_tds": ("amount", f"In the TDS table, what TDS amount is shown for quarter Q{i}?", "tds")
       for i in range(1, 5)},
    "sft_interest": ("amount", "What savings interest income (SFT-016) is reported? Answer 0 if none is reported.", "sft"),
}

PAGES = {"form16_part_a": PART_A, "form16_part_b": PART_B, "ais": AIS}

PAN_RE = re.compile(r"^[A-Z]{3}P[A-Z][0-9]{4}[A-Z]$")
TAN_RE = re.compile(r"^[A-Z]{4}[0-9]{5}[A-Z]$")
ABSTAIN = {"null", "none", "not found", "unreadable", "unclear", "n/a", "na", "not_found", "", "abstain"}


def normalise(ftype: str, raw):
    """Turn a model answer into a comparable value. Returns None for an abstention."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)) and ftype == "amount":
        return int(round(raw))
    s = str(raw).strip().strip('"').strip()
    if s.lower() in ABSTAIN:
        return None
    if ftype == "amount":
        s2 = s.replace("₹", "").replace(" ", "")
        s2 = re.sub(r"^(rp|idr|rs|inr)\.?", "", s2, flags=re.I)  # currency written before the number
        if re.fullmatch(r"-?\d{1,3}(\.\d{3})+,\d{1,2}", s2):  # 365.000,00: dot thousands, comma decimals
            s2 = s2.replace(".", "").replace(",", ".")
        s2 = s2.replace(",", "")
        # a dot followed by exactly three digits is a thousands separator (60.000 on an Indonesian receipt);
        # rupee amounts on Form 16 and AIS always have two decimals, so this never fires there
        if re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s2):
            s2 = s2.replace(".", "")
        m = re.search(r"-?\d+(?:\.\d+)?", s2)
        return int(round(float(m.group()))) if m else None
    if ftype in ("pan", "tan"):
        return re.sub(r"[^A-Z0-9]", "", s.upper()) or None
    if ftype == "regime":
        low = s.lower()
        if low.startswith("yes") or low == "old":
            return "old"
        if low.startswith("no") or low == "new":
            return "new"
        return None
    return " ".join(s.upper().split())


def matches(ftype: str, a, b) -> bool:
    if a is None or b is None:
        return False
    if ftype == "text":
        return normalise("text", a) == normalise("text", b)
    return a == b


# short labels used in the key-value prompt
LABEL = {
    "employer_name": "employer name", "employee_name": "employee name", "employer_tan": "TAN of the deductor",
    "employee_pan": "PAN of the employee", "assessment_year": "assessment year",
    **{f"q{i}_paid": f"Q{i} amount paid/credited" for i in range(1, 5)},
    **{f"q{i}_tds": f"Q{i} tax deducted" for i in range(1, 5)},
    "total_paid": "total amount paid/credited", "total_tds": "total tax deducted",
    **{k: lbl for k, lbl, _ in _B},
    "regime": "answer (Yes or No) to: opting out of taxation u/s 115BAC(1A)",
    "ais_pan": "PAN", **{f"ais_q{i}_paid": f"Q{i} amount paid" for i in range(1, 5)},
    **{f"ais_q{i}_tds": f"Q{i} TDS" for i in range(1, 5)},
    "sft_interest": "SFT-016 savings interest amount (0 if no transactions are reported)",
    "total_price": "total", "subtotal_price": "subtotal", "tax_price": "tax (0 if none)",
    "service_price": "service charge (0 if none)", "discount_price": "discount (0 if none)",
}
