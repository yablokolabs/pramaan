"""Builds architecture.html / .svg / .png in the editorial diagram style used across Yabloko Labs entries. Run: python docs/diagrams/build_architecture.py"""
from pathlib import Path

import cairosvg

HERE = Path(__file__).parent
INK, MUTED, SOFT, ACC, LINK, PAPER = "#0f1b33", "#4f5d75", "#5a6580", "#b8560f", "#2e5aa8", "#f7f8fb"
ACCT = "rgba(184,86,15,0.08)"
SANS = "Geist, 'DejaVu Sans', Helvetica, Arial, sans-serif"
MONO = "'Geist Mono', 'DejaVu Sans Mono', monospace"
SERIF = "'Instrument Serif', 'DejaVu Serif', Georgia, serif"
W, H = 1120, 540
out: list[str] = []


def node(x, y, w, h, tag, title, sub, kind="plain", num=None):
    fill, stroke, tagc = {"accent": (ACCT, ACC, ACC), "ext": ("rgba(79,93,117,0.10)", SOFT, SOFT),
                          "out": ("#ffffff", INK, INK)}.get(kind, ("rgba(15,27,51,0.03)", "rgba(15,27,51,0.30)", SOFT))
    tw = len(tag) * 6 + 10
    s = (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{PAPER}"/>'
         f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{fill}" stroke="{stroke}" stroke-width="1"/>'
         f'<rect x="{x + 8}" y="{y + 8}" width="{tw}" height="13" rx="2" fill="none" stroke="{tagc}" stroke-opacity="0.5" stroke-width="0.8"/>'
         f'<text x="{x + 8 + tw / 2}" y="{y + 17.5}" fill="{tagc}" font-size="7.5" font-family="{MONO}" text-anchor="middle" letter-spacing="0.08em">{tag}</text>')
    if num:
        c = "rgba(184,86,15,0.45)" if kind == "accent" else "rgba(15,27,51,0.28)"
        s += f'<text x="{x + w - 10}" y="{y + 19}" fill="{c}" font-size="10" font-weight="600" font-family="{MONO}" text-anchor="end">{num}</text>'
    s += f'<text x="{x + w / 2}" y="{y + h / 2 + 4}" fill="{INK}" font-size="13" font-weight="600" font-family="{SANS}" text-anchor="middle">{title}</text>'
    for i, line in enumerate(sub):
        s += f'<text x="{x + w / 2}" y="{y + h / 2 + 21 + i * 13}" fill="{MUTED}" font-size="9.5" font-family="{MONO}" text-anchor="middle">{line}</text>'
    out.append(s)


def label(x, y, t, c=MUTED):
    w = len(t) * 5.8 + 10
    out.append(f'<rect x="{x - w / 2}" y="{y - 9}" width="{w}" height="13" rx="2" fill="{PAPER}"/>'
               f'<text x="{x}" y="{y}" fill="{c}" font-size="8" font-family="{MONO}" text-anchor="middle" letter-spacing="0.08em">{t}</text>')


def path(d, c=MUTED, dash=False, mk="arrow", w=1.2):
    da = 'stroke-dasharray="4,3"' if dash else ""
    out.append(f'<path d="{d}" fill="none" stroke="{c}" stroke-width="{w}" {da} marker-end="url(#{mk})"/>')


cols = [30, 250, 470, 690, 910]
NW, NH, TOP, BOT = 166, 92, 150, 400
gap = lambda i: (cols[i] + NW + cols[i + 1]) / 2
my, by = TOP + NH / 2, BOT + NH / 2

zones = f'''<rect x="236" y="118" width="414" height="140" rx="10" fill="rgba(184,86,15,0.035)" stroke="rgba(184,86,15,0.40)" stroke-width="0.9" stroke-dasharray="5,4"/>
<rect x="383" y="111" width="120" height="14" rx="2" fill="{PAPER}"/>
<text x="443" y="121" fill="{ACC}" font-size="8" font-family="{MONO}" text-anchor="middle" letter-spacing="0.16em">PATRAM 1.5 · 7B</text>
<rect x="676" y="118" width="414" height="140" rx="10" fill="rgba(15,27,51,0.02)" stroke="rgba(15,27,51,0.14)" stroke-width="0.8"/>
<rect x="236" y="368" width="854" height="140" rx="10" fill="rgba(15,27,51,0.02)" stroke="rgba(15,27,51,0.14)" stroke-width="0.8"/>
<rect x="815" y="111" width="136" height="14" rx="2" fill="{PAPER}"/>
<text x="883" y="121" fill="rgba(15,27,51,0.5)" font-size="8" font-family="{MONO}" text-anchor="middle" letter-spacing="0.16em">DETERMINISTIC CODE</text>
<rect x="595" y="361" width="136" height="14" rx="2" fill="{PAPER}"/>
<text x="663" y="371" fill="rgba(15,27,51,0.5)" font-size="8" font-family="{MONO}" text-anchor="middle" letter-spacing="0.16em">DETERMINISTIC CODE</text>'''


path(f"M {cols[0] + NW},{my} H {cols[1] - 4}", LINK, mk="arrow-link")
path(f"M {cols[1] + NW},{my} H {cols[2] - 4}", ACC, mk="arrow-accent", w=1.4)
path(f"M {cols[2] + NW},{my} H {cols[3] - 4}")
path(f"M {cols[3] + NW},{my} H {cols[4] - 4}")
path(f"M {cols[4] + NW / 2},{TOP + NH} V {BOT - 4}")
path(f"M {cols[4]},{by} H {cols[3] + NW + 4}")
path(f"M {cols[3]},{by} H {cols[2] + NW + 4}")
path(f"M {cols[2]},{by} H {cols[1] + NW + 4}")
path(f"M {cols[1]},{by} H {cols[0] + NW + 4}", ACC, mk="arrow-accent", w=1.4)
path(f"M {cols[0] + NW / 2},{TOP + NH} V {BOT - 60} H {cols[1] + NW / 2} V {BOT - 4}", dash=True)
path(f"M {cols[3] + NW / 2 - 40},{TOP} V {TOP - 22} H {cols[2] + NW / 2} V {TOP - 4}", dash=True)
label(gap(0), my - 10, "PAGES", LINK)
label(gap(1), my - 10, "2 READS", ACC)
label(gap(2), my - 10, "3 READS")
label(gap(3), my - 10, "CHECKS")
label(cols[4] + NW / 2, TOP + NH + 70, "SCORE PER FIELD")
label(gap(3), by - 10, "STATUS")
label(gap(2), by - 10, "ISSUES")
label(gap(1), by - 10, "CLEARED", ACC)
label(cols[0] + NW / 2 + 120, BOT - 70, "INJECTION + STRIKE-THROUGH SCAN")
label(cols[2] + NW / 2 + 110, TOP - 30, "RULE FAILS: RE-READ")

node(cols[0], TOP, NW, NH, "INPUT", "Tax documents", ["Form 16 Part A · Part B", "AIS · scans or photos"], "ext")
node(cols[1], TOP, NW, NH, "READ", "Two independent reads", ["key-value JSON prompt", "page to Markdown, parsed"], "accent", "01")
node(cols[2], TOP, NW, NH, "RE-READ", "Crop where in doubt", ["section cropped, 2x", "only if reads disagree"], "accent", "02")
node(cols[3], TOP, NW, NH, "RULES", "Tax maths", ["slabs · 87A · cess · 80C cap", "quarters sum to totals"], "plain", "03")
node(cols[4], TOP, NW, NH, "TRUST", "Score each field", ["agreement · token prob.", "rule pass or fail"], "plain", "04")
node(cols[4], BOT, NW, NH, "DECIDE", "Three statuses", ["accept · review · abstain", "threshold tuned on dev"], "accent", "05")
node(cols[3], BOT, NW, NH, "RECONCILE", "Form 16 vs AIS", ["TDS per quarter · PAN", "undeclared interest"], "plain", "06")
node(cols[2], BOT, NW, NH, "EVIDENCE", "Typed findings", ["field · page · both values", "finding or needs check"], "plain", "07")
node(cols[1], BOT, NW, NH, "GUARD", "Steering check", ["AI-aimed text or struck", "amount: send to review"], "plain", "08")
node(cols[0], BOT, NW, NH, "OUTPUT", "Trust report", ["accepted values", "review queue · findings"], "out")

svg = f'''<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="t d">
<title id="t">Pramaan architecture</title>
<desc id="d">Form 16 and AIS page images are read twice by Patram 1.5 (a key-value JSON prompt and a page-to-Markdown parse). Where the two disagree or a tax rule fails, the section is cropped and read again. Deterministic code checks the tax maths, scores each field, and gives it one of three statuses: accept, review or abstain. Form 16 is reconciled against AIS, and any page with an instruction aimed at an AI, or a struck-through amount, goes to review.</desc>
<defs>
<pattern id="dots" width="22" height="22" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r="0.9" fill="rgba(15,27,51,0.10)"/></pattern>
<marker id="arrow" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto"><polygon points="0 0, 8 3, 0 6" fill="{MUTED}"/></marker>
<marker id="arrow-accent" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto"><polygon points="0 0, 8 3, 0 6" fill="{ACC}"/></marker>
<marker id="arrow-link" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto"><polygon points="0 0, 8 3, 0 6" fill="{LINK}"/></marker>
</defs>
<rect width="100%" height="100%" fill="{PAPER}"/>
<rect width="100%" height="100%" fill="url(#dots)" opacity="0.55"/>
<text x="30" y="48" fill="{MUTED}" font-size="10" font-family="{MONO}" letter-spacing="0.18em">ARCHITECTURE · PRAMAAN</text>
<text x="30" y="82" fill="{INK}" font-size="26" font-family="{SERIF}">Patram reads twice. Code checks the maths. Nothing doubtful is accepted.</text>
{zones}
{chr(10).join(out)}
</svg>'''

html = f'''<!DOCTYPE html>
<html lang="en-GB"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Pramaan · Architecture</title>
<link href="https://fonts.googleapis.com/css2?family=Instrument+Serif&family=Geist:wght@400;600&family=Geist+Mono:wght@400;500;600&display=swap" rel="stylesheet">
<style>body{{margin:0;background:{PAPER};display:flex;justify-content:center;padding:2rem}} svg{{width:100%;max-width:1200px;min-width:900px;display:block}}</style>
</head><body>
{svg}
</body></html>'''

(HERE / "architecture.html").write_text(html)
(HERE / "architecture.svg").write_text(svg)
cairosvg.svg2png(bytestring=svg.encode(), write_to=str(HERE / "architecture.png"), output_width=2240)
print("wrote architecture.html, architecture.svg, architecture.png")
