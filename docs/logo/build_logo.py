"""Pramaan logo: a tax page with a saffron seal of proof. Writes logo.svg, mark.svg and PNGs."""
from pathlib import Path
import cairosvg

INK, MUTED, ACC, LINK, PAPER = "#0f1b33", "#4f5d75", "#b8560f", "#2e5aa8", "#ffffff"
OUT = Path(__file__).parent


def mark(x=0, y=0, s=1.0):
    """120x120 mark: rounded ink tile, white page with folded corner, three lines, saffron check seal."""
    g = f'<g transform="translate({x},{y}) scale({s})">'
    g += f'<rect width="120" height="120" rx="26" fill="{INK}"/>'
    # page with a folded top-right corner
    g += f'<path d="M30 22 H72 L90 40 V98 H30 Z" fill="{PAPER}"/>'
    g += f'<path d="M72 22 V40 H90 Z" fill="#c9d3e6"/>'
    for i, w in enumerate((40, 34, 26)):
        g += f'<rect x="38" y="{50 + i * 11}" width="{w}" height="5" rx="2.5" fill="{LINK}" opacity="{0.9 - i * 0.2}"/>'
    # seal of proof
    g += f'<circle cx="86" cy="88" r="20" fill="{ACC}" stroke="{INK}" stroke-width="5"/>'
    g += f'<path d="M77 88.5 L83.5 95 L96 81" fill="none" stroke="{PAPER}" stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round"/>'
    return g + "</g>"


def svg(w, h, body, bg=None):
    b = f'<rect width="{w}" height="{h}" fill="{bg}"/>' if bg else ""
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">{b}{body}</svg>'


SANS = "Inter, 'DejaVu Sans', Helvetica, Arial, sans-serif"
word = (f'<text x="150" y="74" fill="{INK}" font-size="58" font-weight="700" font-family="{SANS}" letter-spacing="-1">Pramaan</text>'
        f'<text x="152" y="104" fill="{MUTED}" font-size="17" font-family="{SANS}">Zero silent errors on Form 16 and AIS</text>')
logo = svg(520, 120, mark() + word)
(OUT / "logo.svg").write_text(logo)
(OUT / "mark.svg").write_text(svg(120, 120, mark()))
cairosvg.svg2png(bytestring=logo.encode(), write_to=str(OUT / "logo.png"), output_width=1040)
cairosvg.svg2png(bytestring=svg(120, 120, mark()).encode(), write_to=str(OUT / "mark.png"), output_width=512)

# dark-mode variant for GitHub: light text, the tile gets a thin outline so it shows on a dark page
dark_word = word.replace(f'fill="{INK}"', 'fill="#e8edf6"').replace(f'fill="{MUTED}"', 'fill="#9aa6bd"')
dark = svg(520, 120, mark().replace('rx="26" fill="#0f1b33"/>', 'rx="26" fill="#0f1b33" stroke="#3a4a6b" stroke-width="2"/>', 1) + dark_word)
(OUT / "logo-dark.svg").write_text(dark)
cairosvg.svg2png(bytestring=dark.encode(), write_to=str(OUT / "logo-dark.png"), output_width=1040)
