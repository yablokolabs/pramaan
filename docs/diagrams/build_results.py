"""Risk-coverage chart from eval/results/patram/results.json, in the same style as the architecture diagram.

    python docs/diagrams/build_results.py   ->  docs/diagrams/results.svg and results.png
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INK, MUTED, ACC, LINK, PAPER = "#0f1b33", "#4f5d75", "#b8560f", "#2e5aa8", "#f7f8fb"
SANS = "Geist, 'DejaVu Sans', Helvetica, Arial, sans-serif"
MONO = "'Geist Mono', 'DejaVu Sans Mono', monospace"
SERIF = "'Instrument Serif', 'DejaVu Serif', Georgia, serif"

d = json.loads((ROOT / "eval/results/patram/results.json").read_text())
curve = sorted(((p["coverage"], p["accepted_error_rate"]) for p in d["test_curve"]), key=lambda x: x[0])
op = (d["test"]["coverage"], d["test"]["accepted_error_rate"])
base = (d["baseline_test"]["coverage"], d["baseline_test"]["accepted_error_rate"])

W, H = 1120, 560
X0, X1, Y0, Y1 = 110, 1060, 470, 150   # plot box: x = share accepted (0..1), y = error among accepted (0..0.20)
YMAX = 0.20


def px(c):
    return X0 + (X1 - X0) * c


def py(e):
    return Y0 - (Y0 - Y1) * min(e, YMAX) / YMAX


s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
     f'<rect width="{W}" height="{H}" fill="{PAPER}"/>',
     f'<text x="30" y="48" fill="{MUTED}" font-size="10" font-family="{MONO}" letter-spacing="0.18em">RESULTS · REAL PATRAM 1.5 READINGS · TEST SPLIT</text>',
     f'<text x="30" y="82" fill="{INK}" font-size="26" font-family="{SERIF}">Accept less, but almost never wrongly.</text>',
     f'<text x="30" y="106" fill="{MUTED}" font-size="12" font-family="{SANS}">67 synthetic tax packs, {d["test"]["n"]:,} fields. Each dot is one accept threshold; the threshold used was picked on the dev split.</text>']
for e in (0, 0.05, 0.10, 0.15, 0.20):
    y = py(e)
    s.append(f'<line x1="{X0}" y1="{y}" x2="{X1}" y2="{y}" stroke="rgba(15,27,51,0.10)"/>')
    s.append(f'<text x="{X0 - 12}" y="{y + 4}" fill="{MUTED}" font-size="10" font-family="{MONO}" text-anchor="end">{e:.0%}</text>')
for c in (0, 0.25, 0.5, 0.75, 1.0):
    x = px(c)
    s.append(f'<line x1="{x}" y1="{Y0}" x2="{x}" y2="{Y0 + 5}" stroke="{MUTED}"/>')
    s.append(f'<text x="{x}" y="{Y0 + 20}" fill="{MUTED}" font-size="10" font-family="{MONO}" text-anchor="middle">{c:.0%}</text>')
s.append(f'<text x="{(X0 + X1) / 2}" y="{Y0 + 44}" fill="{INK}" font-size="12" font-family="{SANS}" text-anchor="middle">Share of fields accepted without a person</text>')
s.append(f'<text x="34" y="{(Y0 + Y1) / 2}" fill="{INK}" font-size="12" font-family="{SANS}" text-anchor="middle" transform="rotate(-90 34 {(Y0 + Y1) / 2})">Wrong among accepted</text>')
pts = " ".join(f"{px(c):.1f},{py(e):.1f}" for c, e in curve)
s.append(f'<polyline points="{pts}" fill="none" stroke="{LINK}" stroke-width="2"/>')
for c, e in curve:
    s.append(f'<circle cx="{px(c):.1f}" cy="{py(e):.1f}" r="2.2" fill="{LINK}"/>')
# baseline
bx, by = px(base[0]), py(base[1])
s.append(f'<circle cx="{bx}" cy="{by}" r="7" fill="{INK}"/>')
s.append(f'<text x="{bx - 14}" y="{by + 4}" fill="{INK}" font-size="12" font-weight="600" font-family="{SANS}" text-anchor="end">Accept every Patram read: {base[1]:.1%} wrong</text>')
# operating point
ox, oy = px(op[0]), py(op[1])
s.append(f'<circle cx="{ox}" cy="{oy}" r="8" fill="{ACC}"/>')
s.append(f'<line x1="{ox}" y1="{oy - 10}" x2="{ox}" y2="{oy - 62}" stroke="{ACC}" stroke-width="1"/>')
s.append(f'<text x="{ox - 8}" y="{oy - 84}" fill="{ACC}" font-size="13" font-weight="600" font-family="{SANS}" text-anchor="end">Pramaan: accepts {op[0]:.0%}, {op[1]:.1%} wrong</text>')
s.append(f'<text x="{ox - 8}" y="{oy - 67}" fill="{MUTED}" font-size="11" font-family="{SANS}" text-anchor="end">the other {1 - op[0]:.0%} goes to a person, with the reason</text>')
s.append('</svg>')
svg = "\n".join(s)
out = ROOT / "docs/diagrams"
(out / "results.svg").write_text(svg)
try:
    import cairosvg
    cairosvg.svg2png(bytestring=svg.encode(), write_to=str(out / "results.png"), output_width=W * 2)
except ImportError:
    print("cairosvg not installed: wrote SVG only")
print("wrote", out / "results.svg")
