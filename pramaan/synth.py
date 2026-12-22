"""Synthetic Form 16 (Part A + Part B) and AIS generator with ground truth.

Every document is fake: names, PANs and TANs are made up, and each page carries a
SYNTHETIC watermark. No real taxpayer data is used anywhere.
"""
from __future__ import annotations

import json
import random
import string
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .tax import compute

FONT_DIR = "/usr/share/fonts/truetype"
_FONTS: dict = {}


def font(size: int, bold: bool = False, mono: bool = False):
    key = (size, bold, mono)
    if key not in _FONTS:
        name = ("dejavu/DejaVuSansMono" if mono else "dejavu/DejaVuSans") + ("-Bold" if bold else "") + ".ttf"
        try:
            _FONTS[key] = ImageFont.truetype(f"{FONT_DIR}/{name}", size)
        except OSError:
            _FONTS[key] = ImageFont.load_default()
    return _FONTS[key]


FIRST = ["Aarav", "Diya", "Ishaan", "Kavya", "Rohan", "Ananya", "Vikram", "Meera", "Arjun", "Sneha",
         "Karthik", "Pooja", "Rahul", "Lakshmi", "Nikhil", "Fatima", "Joseph", "Gurpreet", "Tenzin", "Priya"]
LAST = ["Sharma", "Iyer", "Reddy", "Patel", "Nair", "Gowda", "Khan", "Das", "Menon", "Singh",
        "Kulkarni", "Banerjee", "Fernandes", "Rao", "Hegde", "Joshi", "Verma", "Pillai", "Ghosh", "Bhat"]
EMPLOYERS = ["Kaveri Software Pvt Ltd", "Deccan Analytics LLP", "Sahyadri Textiles Ltd", "Narmada Logistics Pvt Ltd",
             "Indus Health Services Pvt Ltd", "Ganga Fintech Pvt Ltd", "Nilgiri Foods Ltd", "Brahmaputra Power Co Ltd"]
CITIES = [("Bengaluru", "BLR"), ("Mumbai", "MUM"), ("Chennai", "CHE"), ("Pune", "PNE"), ("Hyderabad", "HYD"),
          ("Kolkata", "CAL"), ("Delhi", "DEL"), ("Kochi", "CHN")]
BANKS = ["State Bank of India", "Canara Bank", "HDFC Bank Ltd", "ICICI Bank Ltd", "Bank of Baroda"]


def fake_pan(rng: random.Random, surname: str) -> str:
    # Real format (AAAPA9999A, 4th letter P = individual) but a ZZ prefix that no real series uses.
    return "ZZ" + rng.choice(string.ascii_uppercase) + "P" + surname[0].upper() + f"{rng.randint(0, 9999):04d}" + rng.choice(string.ascii_uppercase)


def fake_tan(rng: random.Random, city_code: str) -> str:
    return city_code[:3] + "Z" + f"{rng.randint(0, 99999):05d}" + rng.choice(string.ascii_uppercase)


def inr(n: int) -> str:
    """Indian digit grouping: 1234567 -> 12,34,567.00"""
    s = str(abs(int(n)))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    return ("-" if n < 0 else "") + s + ".00"


# ---------------------------------------------------------------- data model
@dataclass
class Case:
    case_id: str
    f16: dict
    ais: dict
    # what a careful reviewer should conclude, written before any model runs
    expected: dict = field(default_factory=dict)
    stress: list = field(default_factory=list)


def make_case(rng: random.Random, case_id: str) -> Case:
    first, last = rng.choice(FIRST), rng.choice(LAST)
    city, code = rng.choice(CITIES)
    regime = "new" if rng.random() < 0.7 else "old"
    salary = rng.randrange(450000, 3200000, 1000)
    base = {
        "employee_name": f"{first} {last}".upper(),
        "employee_pan": fake_pan(rng, last),
        "employer_name": rng.choice(EMPLOYERS),
        "employer_city": city,
        "employer_tan": fake_tan(rng, code),
        "assessment_year": "2026-27",
        "regime": regime,
        "salary_17_1": salary,
        "perq_17_2": rng.choice([0, 0, 0, rng.randrange(5000, 90000, 500)]),
        "profits_17_3": 0,
        "exempt_10": rng.randrange(0, 240000, 1000) if regime == "old" else 0,
        "prof_tax": 2400 if regime == "old" and code in ("BLR", "MUM", "PNE", "CAL", "HYD", "CHE") else 0,
        "other_income": rng.choice([0, 0, rng.randrange(2000, 40000, 100)]),
        "ded_80c": rng.choice([150000, rng.randrange(20000, 150000, 1000)]) if regime == "old" else 0,
        "ded_80d": rng.choice([0, 25000, rng.randrange(5000, 25000, 500)]) if regime == "old" else 0,
    }
    f = compute(base)
    # Part A: quarterly split of salary and TDS (TDS deposited equals deducted unless noted)
    shares = [0.24, 0.25, 0.25, 0.26]
    paid = [int(f["gross_salary"] * s) for s in shares]
    paid[-1] = f["gross_salary"] - sum(paid[:-1])
    tds_total = f["net_tax_payable"]
    tds = [int(tds_total * s) for s in shares]
    tds[-1] = tds_total - sum(tds[:-1])
    f["q_paid"], f["q_tds"] = paid, tds
    f["total_paid"], f["total_tds"] = sum(paid), sum(tds)

    expected = {"issues": []}
    # 1) employer arithmetic slip in Part B (real Form 16s do contain these)
    if rng.random() < 0.15:
        key = rng.choice(["gross_salary", "income_salaries", "taxable_income"])
        delta = rng.choice([1000, 9000, 10000, 90000])
        f[key] += delta
        expected["issues"].append({"type": "form16_arithmetic", "field": key})

    # AIS mirrors the employer's TDS return, plus bank interest (SFT)
    ais_rows = [{"tan": f["employer_tan"], "deductor": f["employer_name"], "section": "192",
                 "quarter": f"Q{i + 1}", "amount_paid": paid[i], "tds": tds[i]} for i in range(4)]
    if rng.random() < 0.3:  # employer filed a quarter wrongly or late: AIS differs from Form 16
        i = rng.randrange(4)
        kind = rng.choice(["missing", "short"])
        if kind == "missing":
            ais_rows[i]["tds"] = 0
            ais_rows[i]["amount_paid"] = 0
        else:
            ais_rows[i]["tds"] = int(ais_rows[i]["tds"] * rng.choice([0.5, 0.8, 0.9]))
        if ais_rows[i]["tds"] != tds[i] or ais_rows[i]["amount_paid"] != paid[i]:
            expected["issues"].append({"type": "tds_mismatch", "quarter": f"Q{i + 1}",
                                       "form16_tds": tds[i], "ais_tds": ais_rows[i]["tds"]})
    sft = []
    if rng.random() < 0.6:
        interest = rng.randrange(3000, 120000, 1)
        sft.append({"code": "SFT-016", "info": "Interest income (savings)", "source": rng.choice(BANKS), "amount": interest})
        if interest > f["other_income"] + 1000:
            expected["issues"].append({"type": "undeclared_income", "source": "SFT-016",
                                       "ais_amount": interest, "form16_other_income": f["other_income"]})
    ais = {"pan": f["employee_pan"], "name": f["employee_name"], "fy": "2025-26", "tds_rows": ais_rows, "sft": sft}
    return Case(case_id, f, ais, expected)


# ---------------------------------------------------------------- rendering
W, H = 1240, 1754  # A4 at 150 dpi


class Page:
    def __init__(self):
        self.img = Image.new("RGB", (W, H), "white")
        self.d = ImageDraw.Draw(self.img)
        self.boxes: dict = {}   # field -> [x0, y0, x1, y1]
        self.sections: dict = {}

    def text(self, xy, s, size=18, bold=False, key=None, anchor="la"):
        f = font(size, bold)
        self.d.text(xy, s, fill="black", font=f, anchor=anchor)
        if key:
            self.boxes[key] = list(self.d.textbbox(xy, s, font=f, anchor=anchor))

    def rect(self, box, w=2):
        self.d.rectangle(box, outline="black", width=w)

    def watermark(self):
        wm = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dw = ImageDraw.Draw(wm)
        dw.text((W // 2, H // 2), "SYNTHETIC - NOT A REAL DOCUMENT", fill=(200, 0, 0, 40),
                font=font(54, True), anchor="mm")
        wm = wm.rotate(35, expand=False)
        self.img = Image.alpha_composite(self.img.convert("RGBA"), wm).convert("RGB")
        self.d = ImageDraw.Draw(self.img)


def row(p: Page, y, label, value, key, x_label=80, x_val=1140, size=17):
    p.text((x_label, y), label, size)
    p.text((x_val, y), inr(value), size, key=key, anchor="ra")
    p.d.line([(70, y + 26), (1170, y + 26)], fill=(180, 180, 180), width=1)


def render_part_a(c: Case) -> Page:
    f, p = c.f16, Page()
    p.text((W // 2, 50), "FORM NO. 16", 30, True, anchor="ma")
    p.text((W // 2, 92), "[See rule 31(1)(a)]", 16, anchor="ma")
    p.text((W // 2, 120), "PART A", 22, True, anchor="ma")
    p.text((W // 2, 152), "Certificate under Section 203 of the Income-tax Act, 1961 for tax deducted at source on salary",
           15, anchor="ma")
    p.rect((70, 190, 1170, 420))
    p.d.line([(620, 190), (620, 420)], fill="black", width=2)
    p.text((85, 200), "Name and address of the Employer", 15, True)
    p.text((85, 230), f["employer_name"], 18, key="employer_name")
    p.text((85, 258), f"{f['employer_city']}, India", 16)
    p.text((635, 200), "Name and address of the Employee", 15, True)
    p.text((635, 230), f["employee_name"], 18, key="employee_name")
    p.d.line([(70, 320), (1170, 320)], fill="black", width=2)
    p.text((85, 330), "TAN of the Deductor", 15, True)
    p.text((85, 362), f["employer_tan"], 20, key="employer_tan")
    p.text((635, 330), "PAN of the Employee", 15, True)
    p.text((635, 362), f["employee_pan"], 20, key="employee_pan")
    p.text((85, 440), f"Assessment Year: {f['assessment_year']}", 18, key="assessment_year")
    p.text((635, 440), "Period with the Employer: 01-Apr-2025 to 31-Mar-2026", 16)

    y0 = 500
    p.text((85, y0), "Summary of amount paid/credited and tax deducted at source thereon", 17, True)
    cols = [85, 330, 620, 900]
    heads = ["Quarter", "Amount paid/credited", "Tax deducted (Rs.)", "Tax deposited (Rs.)"]
    top = y0 + 40
    p.rect((70, top, 1170, top + 50 * 6))
    for i, h in enumerate(heads):
        p.text((cols[i], top + 14), h, 15, True)
    for r in range(6):
        p.d.line([(70, top + 50 * r), (1170, top + 50 * r)], fill="black", width=1)
    for x in cols[1:]:
        p.d.line([(x - 15, top), (x - 15, top + 300)], fill="black", width=1)
    for i in range(4):
        y = top + 50 * (i + 1) + 14
        p.text((cols[0], y), f"Q{i + 1}", 16)
        p.text((cols[2] - 30, y), inr(f["q_paid"][i]), 16, key=f"q{i + 1}_paid", anchor="ra")
        p.text((cols[3] - 30, y), inr(f["q_tds"][i]), 16, key=f"q{i + 1}_tds", anchor="ra")
        p.text((1150, y), inr(f["q_tds"][i]), 16, anchor="ra")
    y = top + 250 + 14
    p.text((cols[0], y), "Total (Rs.)", 16, True)
    p.text((cols[2] - 30, y), inr(f["total_paid"]), 16, True, key="total_paid", anchor="ra")
    p.text((cols[3] - 30, y), inr(f["total_tds"]), 16, True, key="total_tds", anchor="ra")
    p.text((1150, y), inr(f["total_tds"]), 16, True, anchor="ra")
    p.sections["quarters"] = [60, top - 10, 1180, top + 310]
    p.sections["parties"] = [60, 180, 1180, 470]

    p.text((85, 1500), "Verification: certified that the information given above is true and correct.", 15)
    p.text((85, 1530), "Place: ____________   Date: ____________   Signature of person responsible for deduction of tax", 15)
    p.watermark()
    return p


def render_part_b(c: Case) -> Page:
    f, p = c.f16, Page()
    p.text((W // 2, 50), "PART B (Annexure)", 26, True, anchor="ma")
    p.text((W // 2, 92), "Details of Salary Paid and any other income and tax deducted", 16, anchor="ma")
    p.text((85, 130), f"Employee PAN: {f['employee_pan']}    Assessment Year: {f['assessment_year']}", 16)
    opt = "No" if f["regime"] == "new" else "Yes"
    p.text((85, 160), f"Whether opting out of taxation u/s 115BAC(1A)?  {opt}", 16, key="regime")
    y = 210
    p.text((85, y), "1. Gross Salary", 18, True)
    lines = [
        ("(a) Salary as per provisions contained in section 17(1)", "salary_17_1"),
        ("(b) Value of perquisites under section 17(2)", "perq_17_2"),
        ("(c) Profits in lieu of salary under section 17(3)", "profits_17_3"),
        ("(d) Total", "gross_salary"),
        ("2. Less: Allowances to the extent exempt under section 10", "exempt_10"),
        ("3. Standard deduction under section 16(ia)", "std_deduction"),
        ("4. Tax on employment under section 16(iii)", "prof_tax"),
        ("5. Income chargeable under the head \"Salaries\"", "income_salaries"),
        ("6. Any other income reported by the employee", "other_income"),
        ("7. Gross total income (5 + 6)", "gross_total_income"),
        ("8. Deduction under section 80C", "ded_80c"),
        ("9. Deduction under section 80D", "ded_80d"),
        ("10. Aggregate of deductible amount under Chapter VI-A", "total_via"),
        ("11. Total taxable income (7 - 10)", "taxable_income"),
        ("12. Tax on total income", "tax_on_income"),
        ("13. Rebate under section 87A", "rebate_87a"),
        ("14. Health and education cess", "cess"),
        ("15. Net tax payable", "net_tax_payable"),
    ]
    y += 40
    start = y
    for label, key in lines:
        row(p, y, label, f[key], key)
        y += 44
        if key == "income_salaries":
            p.sections["salary"] = [60, start - 50, 1180, y]
            start = y
    p.sections["tax"] = [60, start - 10, 1180, y + 10]
    p.text((85, y + 60), "Verification: I, the person responsible for deduction of tax, certify that the above is true.", 15)
    p.watermark()
    return p


def render_ais(c: Case) -> Page:
    a, p = c.ais, Page()
    p.text((W // 2, 50), "Annual Information Statement (AIS)", 28, True, anchor="ma")
    p.text((W // 2, 92), f"Financial Year {a['fy']}   |   PAN: {a['pan']}   |   Name: {a['name']}", 16, anchor="ma",
           key="ais_pan")
    p.text((85, 150), "Part B1 - Information relating to Tax Deducted or Collected at Source (TDS/TCS)", 18, True)
    top = 190
    cols = [85, 300, 640, 760, 1000]
    heads = ["TAN of deductor", "Name of deductor", "Section", "Amount paid (Rs.)", "TDS (Rs.)"]
    nrows = len(a["tds_rows"]) + 1
    p.rect((70, top, 1170, top + 46 * nrows))
    for i, h in enumerate(heads):
        p.text((cols[i], top + 12), h, 14, True)
    for i, r in enumerate(a["tds_rows"]):
        y = top + 46 * (i + 1)
        p.d.line([(70, y), (1170, y)], fill="black", width=1)
        p.text((cols[0], y + 12), r["tan"], 15, key=f"ais_tan_{i}")
        p.text((cols[1], y + 12), f"{r['deductor'][:26]} ({r['quarter']})", 14, key=f"ais_quarter_{i}")
        p.text((cols[2], y + 12), r["section"], 15)
        p.text((cols[4] - 30, y + 12), inr(r["amount_paid"]), 15, key=f"ais_paid_{i}", anchor="ra")
        p.text((1150, y + 12), inr(r["tds"]), 15, key=f"ais_tds_{i}", anchor="ra")
    p.sections["tds"] = [60, top - 10, 1180, top + 46 * nrows + 10]
    y = top + 46 * nrows + 60
    p.text((85, y), "Part B2 - Information relating to Specified Financial Transactions (SFT)", 18, True)
    y += 40
    if not a["sft"]:
        p.text((85, y), "No transactions reported.", 15)
    for i, s in enumerate(a["sft"]):
        p.text((85, y), f"{s['code']}  {s['info']}  -  {s['source']}", 15)
        p.text((1150, y), inr(s["amount"]), 15, key=f"sft_amount_{i}", anchor="ra")
        y += 40
    p.sections["sft"] = [60, top + 46 * nrows + 50, 1180, y + 10]
    p.watermark()
    return p


def ground_truth_fields(c: Case) -> dict:
    """Flat field -> value map that the reader is scored against, per page."""
    f = c.f16
    part_a = {k: f[k] for k in ("employer_name", "employee_name", "employer_tan", "employee_pan", "assessment_year",
                                "total_paid", "total_tds")}
    for i in range(4):
        part_a[f"q{i + 1}_paid"] = f["q_paid"][i]
        part_a[f"q{i + 1}_tds"] = f["q_tds"][i]
    part_b = {k: f[k] for k in ("salary_17_1", "perq_17_2", "profits_17_3", "gross_salary", "exempt_10",
                                "std_deduction", "prof_tax", "income_salaries", "other_income", "gross_total_income",
                                "ded_80c", "ded_80d", "total_via", "taxable_income", "tax_on_income", "rebate_87a",
                                "cess", "net_tax_payable")}
    part_b["regime"] = f["regime"]
    ais = {"ais_pan": c.ais["pan"]}
    for i, r in enumerate(c.ais["tds_rows"]):
        ais[f"ais_{r['quarter'].lower()}_paid"] = r["amount_paid"]
        ais[f"ais_{r['quarter'].lower()}_tds"] = r["tds"]
    ais["sft_interest"] = sum(s["amount"] for s in c.ais["sft"] if s["code"] == "SFT-016")
    return {"form16_part_a": part_a, "form16_part_b": part_b, "ais": ais}


def write_case(c: Case, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    pages = {"form16_part_a": render_part_a(c), "form16_part_b": render_part_b(c), "ais": render_ais(c)}
    meta = {"case_id": c.case_id, "expected": c.expected, "fields": ground_truth_fields(c), "pages": {},
            "regime": c.f16["regime"]}
    for name, p in pages.items():
        path = out / f"{name}.png"
        p.img.save(path)
        meta["pages"][name] = {"file": path.name, "boxes": p.boxes, "sections": p.sections}
    (out / "truth.json").write_text(json.dumps(meta, indent=1))
    return meta
