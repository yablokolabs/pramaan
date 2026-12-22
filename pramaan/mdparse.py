"""Second, independent reading: ask Patram for the whole page as Markdown, then pull the fields out of
that text with plain label matching. It shares no prompt with the JSON pass, so its mistakes are
largely different ones, which is what makes agreement worth something."""
from __future__ import annotations

import re

from .schema import PAGES, normalise

MD_PROMPT = "Parse this document to Markdown."  # the phrasing Patram 1.5 was trained on

AMT = r"(-?[\d,]+(?:\.\d{1,2})?)"

# field -> label pattern for the "label ... amount" rows of Part B
B_LABELS = {
    "salary_17_1": r"17\s*\(\s*1\s*\)", "perq_17_2": r"17\s*\(\s*2\s*\)", "profits_17_3": r"17\s*\(\s*3\s*\)",
    "gross_salary": r"\(d\)\s*Total", "exempt_10": r"section\s*10", "std_deduction": r"16\s*\(\s*ia\s*\)",
    "prof_tax": r"16\s*\(\s*iii\s*\)", "income_salaries": r"chargeable under the head",
    "other_income": r"other income reported", "gross_total_income": r"Gross total income",
    "ded_80c": r"80C", "ded_80d": r"80D", "total_via": r"Chapter VI-?A", "taxable_income": r"Total taxable income",
    "tax_on_income": r"Tax on total income", "rebate_87a": r"87A", "cess": r"cess", "net_tax_payable": r"Net tax payable",
}


def _lines(md: str):
    return [l for l in md.splitlines() if l.strip()]


def _last_amount(line: str):
    nums = re.findall(AMT, line.replace("₹", ""))
    nums = [n for n in nums if re.search(r"\d", n) and (("," in n) or ("." in n) or len(n.replace(",", "")) >= 1)]
    return nums[-1] if nums else None


def _cells(line: str):
    return [c.strip() for c in line.strip().strip("|").split("|")] if "|" in line else None


def extract(page: str, md: str) -> dict:
    spec = PAGES[page]
    out = {f: None for f in spec}
    L = _lines(md)
    text = "\n".join(L)
    if page == "form16_part_a":
        for l in L:
            c = _cells(l)
            if not c:
                continue
            m = re.match(r"^(Q[1-4]|Total)", c[0], re.I)
            nums = [x for x in c[1:] if re.search(r"\d", x)]
            if m and len(nums) >= 2:
                key = m.group(1).lower()
                key = "total" if key.startswith("total") else key
                out[f"{key}_paid"] = normalise("amount", nums[0])
                out[f"{key}_tds"] = normalise("amount", nums[1])
        m = re.search(r"\b([A-Z]{4}\d{5}[A-Z])\b", text); out["employer_tan"] = m.group(1) if m else None
        m = re.search(r"\b([A-Z]{3}P[A-Z]\d{4}[A-Z])\b", text); out["employee_pan"] = m.group(1) if m else None
        m = re.search(r"Assessment Year[:\s|]*([0-9]{4}-[0-9]{2})", text, re.I); out["assessment_year"] = m.group(1) if m else None
        for i, l in enumerate(L):
            if re.search(r"Name and address of the Employer", l, re.I):
                rest = " ".join(L[i:i + 3])
                m = re.search(r"([A-Z][A-Za-z ]+(?:Pvt Ltd|Ltd|LLP|Co Ltd))", rest)
                out["employer_name"] = normalise("text", m.group(1)) if m else None
        m = re.search(r"Employee[^\n]*\n?[^\n]*?\b([A-Z]{3,}(?: [A-Z]{2,})+)\b", text)
        out["employee_name"] = m.group(1) if m else None
    elif page == "form16_part_b":
        for f, pat in B_LABELS.items():
            for l in L:
                if re.search(pat, l, re.I):
                    a = _last_amount(l)
                    if a is not None:
                        out[f] = normalise("amount", a)
                        break
        m = re.search(r"115BAC\(1A\)\??[\s|*]*(Yes|No)", text, re.I)
        out["regime"] = normalise("regime", m.group(1)) if m else None
    elif page == "ais":
        m = re.search(r"PAN[:\s|]*([A-Z]{3}P[A-Z]\d{4}[A-Z])", text); out["ais_pan"] = m.group(1) if m else None
        for l in L:
            c = _cells(l)
            if not c:
                continue
            m = re.search(r"\((Q[1-4])\)", l)
            nums = [x for x in c if re.fullmatch(r"-?[\d,]+\.\d{2}", x.replace(" ", ""))]
            if m and len(nums) >= 2:
                q = m.group(1).lower()
                out[f"ais_{q}_paid"] = normalise("amount", nums[-2])
                out[f"ais_{q}_tds"] = normalise("amount", nums[-1])
        sft = [l for l in L if "SFT-016" in l]
        out["sft_interest"] = sum(normalise("amount", _last_amount(l)) or 0 for l in sft) if sft else (
            0 if re.search(r"No transactions reported", text, re.I) else None)
    return out
