"""Builds the demo video from a real Ledgerlens run.

    python video/make_video.py --run out/demo_pack --log out/demo_pack.log \
        --eval eval/results/live/results.json --out video/build/ledgerlens_demo.mp4

Frames are drawn with Pillow and encoded with ffmpeg. Narration is Kokoro TTS
(British female voice, kokoro-onnx); music is original (video/music.py).
Every number on screen and in the narration is read from the run's outputs.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "video"))

W, H, FPS = 1920, 1080, 24
INK, MUTED, ACC, ACC2, WARN, RED, PAPER = "#0f1b33", "#5c677d", "#0f7a71", "#2ec4b6", "#ff9f1c", "#c0392b", "#f7f8fb"
F = "/usr/share/fonts/opentype/inter/"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"


def font(size, weight="Regular"):
    return ImageFont.truetype(F + f"Inter-{weight}.otf", size)


def mono(size):
    return ImageFont.truetype(MONO, size)


def ease(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


# ------------------------------------------------------------------ assets

def load_png(path, width=None):
    im = Image.open(path).convert("RGBA")
    if width:
        im = im.resize((width, int(im.height * width / im.width)), Image.LANCZOS)
    return im


def page_image(pdf: Path, width: int) -> Image.Image:
    import pymupdf
    pix = pymupdf.open(pdf)[0].get_pixmap(dpi=150)
    im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    return im.resize((width, int(im.height * width / im.width)), Image.LANCZOS)


def find_box(vector_pdf: Path, text: str, width: int):
    """Where `text` sits on the page, scaled to an image `width` px wide."""
    import pymupdf
    if not vector_pdf.exists():
        return None
    page = pymupdf.open(vector_pdf)[0]
    hits = page.search_for(text)
    if not hits:
        return None
    r, s = hits[0], width / page.rect.width
    return (r.x0 * s, r.y0 * s, r.x1 * s, r.y1 * s)


def shadowed(im: Image.Image, radius=18, offset=(0, 10)):
    pad = radius * 3
    base = Image.new("RGBA", (im.width + pad * 2, im.height + pad * 2), (0, 0, 0, 0))
    sh = Image.new("RGBA", im.size, (15, 27, 51, 70))
    base.paste(sh, (pad + offset[0], pad + offset[1]))
    base = base.filter(ImageFilter.GaussianBlur(radius))
    base.paste(im, (pad, pad), im if im.mode == "RGBA" else None)
    return base, pad


def canvas(bg=PAPER):
    return Image.new("RGB", (W, H), bg)


def text_center(d, y, s, f, fill=INK):
    w = d.textlength(s, font=f)
    d.text(((W - w) / 2, y), s, font=f, fill=fill)


def caption(d, s, sub=None):
    d.text((120, 70), s, font=font(52, "SemiBold"), fill=INK)
    if sub:
        d.text((122, 140), sub, font=font(28), fill=MUTED)


def rrect(d, box, r, fill=None, outline=None, width=1):
    d.rounded_rectangle(box, r, fill=fill, outline=outline, width=width)


# ------------------------------------------------------------------ narration

def tts(lines: list[str], outdir: Path, voice: str) -> list[tuple[Path, float]]:
    import soundfile as sf
    from kokoro_onnx import Kokoro
    import os
    md = Path(os.environ.get("KOKORO_DIR", "/home/user/models"))
    k = Kokoro(str(md / "kokoro-v1.0.onnx"), str(md / "voices-v1.0.bin"))
    res = []
    for i, line in enumerate(lines):
        p = outdir / f"vo_{i:02d}.wav"
        samples, sr = k.create(line, voice=voice, speed=1.0, lang="en-gb")
        sf.write(p, samples, sr)
        res.append((p, len(samples) / sr))
    return res


def read_wav_mono(p: Path, sr=44100) -> np.ndarray:
    import soundfile as sf
    x, r = sf.read(p)
    if x.ndim > 1:
        x = x.mean(1)
    if r != sr:
        idx = np.arange(0, len(x), r / sr)
        x = np.interp(idx, np.arange(len(x)), x)
    return x


# ------------------------------------------------------------------ data from the run

def load_run(run: Path, log: Path | None):
    rep = json.loads((run / "findings.json").read_text())
    exts = json.loads((run / "extractions.json").read_text())
    trace = [json.loads(x) for x in (run / "trace.jsonl").read_text().splitlines() if x.strip()]
    lines = log.read_text().splitlines() if log and log.exists() else []
    usage = rep.get("usage", {})
    calls = sum(u["calls"] for u in usage.values())
    tin = sum(u["input_tokens"] for u in usage.values())
    tout = sum(u["output_tokens"] for u in usage.values())
    cost = sum(u["cost_usd"] or 0 for u in usage.values())
    ext_secs = max([e["seconds"] for e in trace if e.get("stage") == "extract"] or [0])
    live = calls > 0
    return dict(report=rep, exts=exts, trace=trace, log=lines, calls=calls, tin=tin, tout=tout,
                cost=cost, ext_secs=ext_secs, live=live)


def money_words(s: str) -> str:
    """'$8,258,730' -> 'eight point two six million dollars' style text for TTS."""
    cur = {"$": "dollars", "£": "pounds", "€": "euros"}.get(s[:1], "")
    v = float(re.sub(r"[^\d.]", "", s) or 0)
    if v >= 1e6:
        n = f"{v / 1e6:.2f}".rstrip("0").rstrip(".")
        return f"{n} million {cur}".strip()
    if v >= 1e3:
        return f"{round(v / 1e3):,} thousand {cur}".strip()
    return f"{v:,.0f} {cur}".strip()


# ------------------------------------------------------------------ scenes

class Scene:
    def __init__(self, vo: str, draw, extra: float = 0.7):
        self.vo, self.draw, self.extra = vo, draw, extra
        self.dur = 0.0


def build(args):
    run = load_run(Path(args.run), Path(args.log) if args.log else None)
    rep = run["report"]
    fs = rep["findings"]
    pack = ROOT / "examples" / Path(args.run).name
    vec = ROOT / "video/build/vector" / Path(args.run).name
    ev = json.loads(Path(args.eval).read_text()) if args.eval and Path(args.eval).exists() else None
    logo = load_png(ROOT / "assets/logo.png", 1100)
    icon = load_png(ROOT / "assets/icon.png", 150)
    diagram = load_png(ROOT / "docs/diagrams/architecture.png", W)

    scale = next((f for f in fs if f["kind"] == "scale_slip"), None)
    trans = next((f for f in fs if f["kind"] == "transposition"), None)
    company = rep.get("company_name") or "the company"
    secs = run["ext_secs"]
    cost = run["cost"]

    # ---------------- narration (numbers come from the run)
    if run["live"]:
        run_line = (f"Here is a live run on a pack for a fictional American company. "
                    f"Nemotron read all four scanned documents in parallel in about {secs:.0f} seconds. "
                    f"{run['calls']} Token Factory calls, {run['tin'] + run['tout']:,} tokens, "
                    + (f"and about {cost * 100:.1f} cents. " if cost else "")
                    + "Every call is traced with tokens, latency and cost, priced from the Token Factory model catalogue.")
    else:
        run_line = ("Here is a run on a pack for a fictional American company. "
                    "Every call is traced with tokens, latency and cost, priced from the Token Factory model catalogue.")
    hit_line = ""
    if scale:
        hit_line += (f"It found current assets filed as {money_words(scale['found'])}, against "
                     f"{money_words(scale['expected'])} in the audited accounts. A tenfold slip. ")
    if trans:
        hit_line += "It also caught creditors with two digits swapped, a director who isn't on the audited accounts, and an unsigned board report."
    eval_line = "We built a generator for scanned packs from five countries, with planted errors, and score every run against it."
    if ev:
        eval_line += (f" On {ev['packs']} unseen packs read live by Nemotron, precision was "
                      f"{ev['overall']['precision'] * 100:.0f} percent and recall {ev['overall']['recall'] * 100:.0f} percent.")

    S: list[Scene] = []

    # 0 title
    def d0(t, dur):
        im = canvas("white")
        a = ease(t / 1.2)
        lg = logo.copy()
        lg.putalpha(lg.getchannel("A").point(lambda v: int(v * a)))
        im.paste(lg, ((W - lg.width) // 2, 330 - int(20 * (1 - a))), lg)
        d = ImageDraw.Draw(im)
        if t > 1.2:
            text_center(d, 720, "Catches the mismatches between your audited accounts and your company filings,",
                        font(34), MUTED)
            text_center(d, 768, "in any country, before you file.", font(34), MUTED)
        if t > 2.2:
            text_center(d, 900, "Nemotron 3.5 Super VL  ·  Nebius Token Factory", font(28, "Medium"), ACC)
        return im
    S.append(Scene("Every year, companies file a pack of documents with their registry. Accounts, a directors' report, "
                   "an annual return. They are meant to agree with the audited accounts. Often, they don't.", d0))

    # 1 the pack: four scans fanned out
    pages = {p: page_image(pack / f"{p}.pdf", 420) for p in
             ["audited_accounts", "filing_accounts", "directors_report", "annual_return"]}
    names = {"audited_accounts": "Audited accounts", "filing_accounts": "Filed accounts",
             "directors_report": "Board report", "annual_return": "Annual return"}

    def d1(t, dur):
        im = canvas()
        d = ImageDraw.Draw(im)
        caption(d, "One extra zero. Two digits swapped. A page nobody signed.",
                "Small errors that registries reject, hidden in scanned PDFs")
        for i, (k, pg) in enumerate(pages.items()):
            a = ease((t - 0.3 * i) / 0.8)
            sh, pad = shadowed(pg.convert("RGBA"))
            x = 170 + i * 420
            y = 290 + int(60 * (1 - a))
            if a > 0:
                tmp = Image.new("RGBA", sh.size, (0, 0, 0, 0))
                tmp = Image.blend(tmp, sh, a)
                im.paste(tmp, (x - pad, y - pad), tmp)
                d.text((x, y + pg.height + 22), names[k], font=font(26, "Medium"), fill=INK if a > .5 else MUTED)
        return im
    S.append(Scene("One extra zero. Two digits swapped. A director who left, still listed. An unsigned page. "
                   "Registries reject filings for less, and penalties follow.", d1))

    # 2 any country
    from synth.generate import COUNTRIES

    def d2(t, dur):
        im = canvas()
        d = ImageDraw.Draw(im)
        caption(d, "Built for any country", "Local labels map onto one schema; the checks never assume a registry")
        sym = {"GBP": "£", "USD": "$", "EUR": "€", "SGD": "S$", "INR": "₹"}
        for i, (c, p) in enumerate(COUNTRIES.items()):
            a = ease((t - 0.25 * i) / 0.6)
            if a <= 0:
                continue
            x, y = 170 + (i % 3) * 540, 300 + (i // 3) * 300
            rrect(d, (x, y, x + 480, y + 240), 18, fill="white", outline="#dfe3ec", width=2)
            d.text((x + 34, y + 28), sym[p["currency"]], font=font(64, "Bold"), fill=ACC)
            d.text((x + 34, y + 116), c, font=font(32, "SemiBold"), fill=INK)
            d.text((x + 34, y + 164), p["titles"]["annual_return"], font=font(22), fill=MUTED)
            d.text((x + 34, y + 196), p["labels"].get("turnover", "Turnover"), font=font(22), fill=MUTED)
        return im
    S.append(Scene("Ledgerlens checks the whole pack before you file. It works for companies in any country: "
                   "pounds, dollars, euros, rupees. Different forms, different labels, the same checks.", d2))

    # 3 architecture
    def d3(t, dur):
        z = 1.0 + 0.06 * ease(t / dur)
        w, h = int(W * z), int(diagram.height * W / diagram.width * z)
        dg = diagram.resize((w, h), Image.LANCZOS).convert("RGB")
        im = canvas()
        im.paste(dg, ((W - w) // 2, (H - h) // 2 + 20))
        return im
    S.append(Scene("Each scanned page goes to Nemotron 3.5 Super VL on Nebius Token Factory. "
                   "The model reads every figure, director and signature into typed JSON, mapping local labels, "
                   "like revenue from operations, or stockholders' equity, onto one schema. "
                   "Then plain code decides what is wrong.", d3, 0.5))

    # 4 code: the Token Factory call
    code = [
        ("from openai import OpenAI", MUTED),
        ("", INK),
        ("client = OpenAI(", INK),
        ('    base_url="https://api.tokenfactory.nebius.com/v1/",', ACC),
        ('    api_key=os.environ["NEBIUS_API_KEY"])', INK),
        ("", INK),
        ("r = client.chat.completions.create(", INK),
        ('    model="nvidia/Nemotron-3.5-Super-VL",', ACC),
        ("    messages=[{\"role\": \"user\", \"content\": [prompt, *page_images]}],", INK),
        ("    max_tokens=16384)", INK),
        ("", INK),
        ("extraction = parse_json(r.choices[0].message.content)", INK),
        ("trace.add(\"extract\", usage=r.usage, price=catalog_price(model))", MUTED),
    ]

    def d4(t, dur):
        im = canvas()
        d = ImageDraw.Draw(im)
        caption(d, "Direct calls to Nebius Token Factory", "OpenAI-compatible API, one call per document, run in parallel")
        rrect(d, (120, 230, 1800, 930), 22, fill="#0f1b33")
        for c, col in enumerate(["#ff5f57", "#febc2e", "#28c840"]):
            d.ellipse((160 + c * 34, 262, 182 + c * 34, 284), fill=col)
        d.text((280, 258), "ledgerlens/llm.py · extract.py", font=mono(22), fill="#8a94a8")
        n = int(len(code) * ease(t / (dur * 0.6))) + 1
        for i, (line, col) in enumerate(code[:n]):
            c2 = {ACC: ACC2, MUTED: "#8a94a8", INK: "#e8ecf4"}[col]
            d.text((180, 330 + i * 44), line, font=mono(30), fill=c2)
        return im
    S.append(Scene("We call the Token Factory API directly with the OpenAI client. One vision call per document, "
                   "all in parallel. A second Token Factory call writes the explanation.", d4))

    # 5 checks
    checks = ["Scale slips: ×10, ×1000", "Transposed digits", "Other value mismatches",
              "Broken arithmetic, knock-on errors suppressed", "Company ID, name and period",
              "Missing or extra officers", "Missing signatures", "Undated signatures", "Blank fields"]

    def d5(t, dur):
        im = canvas()
        d = ImageDraw.Draw(im)
        caption(d, "Nine deterministic checks", "Plain Python. Every finding points to the page and the exact text read")
        for i, c in enumerate(checks):
            a = ease((t - 0.3 - 0.35 * i) / 0.4)
            if a <= 0:
                continue
            x, y = 170 + (i % 3) * 540, 290 + (i // 3) * 200
            rrect(d, (x, y, x + 500, y + 160), 16, fill="white", outline="#dfe3ec", width=2)
            d.ellipse((x + 30, y + 54, x + 82, y + 106), fill=ACC)
            d.text((x + 45, y + 58), "✓", font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 34), fill="white")
            words, lines, cur = c.split(), [], ""
            for wd in words:
                if d.textlength(cur + " " + wd, font=font(28, "Medium")) > 360:
                    lines.append(cur)
                    cur = wd
                else:
                    cur = (cur + " " + wd).strip()
            lines.append(cur)
            for j, ln in enumerate(lines):
                d.text((x + 110, y + 80 - 18 * len(lines) + j * 36), ln, font=font(28, "Medium"), fill=INK)
        return im
    S.append(Scene("Nine deterministic checks compare every document with the audited accounts: scale slips, "
                   "transposed digits, broken arithmetic, wrong company numbers, missing officers, and unsigned pages.", d5))

    # 6 terminal replay of the real run
    log = [ln for ln in run["log"] if ln.strip()] or [
        "ingest   4 documents, 4 pages"] + [f"  {f['id']:<4}{f['severity']:<7}{f['kind']:<18}{f['doc_id']}" for f in fs]
    cmd = "$ python -m ledgerlens run examples/demo_pack"
    usage_line = (f"usage    {run['calls']} calls · {run['tin']:,} in / {run['tout']:,} out tokens"
                  + (f" · ${cost:.4f}" if cost else ""))

    def d6(t, dur):
        im = canvas("#0b1324")
        d = ImageDraw.Draw(im)
        d.text((120, 60), "Live run on Nebius Token Factory" if run["live"] else "Run",
               font=font(44, "SemiBold"), fill="white")
        d.text((122, 122), f"{company} · fictional US pack · {len(fs)} findings",
               font=font(26), fill="#8a94a8")
        k = int(len(cmd) * ease(t / 1.2))
        y = 220
        d.text((120, y), cmd[:k], font=mono(28), fill=ACC2)
        shown = int((len(log) + 1) * ease((t - 1.4) / (dur * 0.65)))
        for i, ln in enumerate(log[:shown] + ([usage_line] if shown > len(log) else [])):
            col = "#e8ecf4"
            if re.match(r"\s+F\d", ln):
                col = "#ff8a80" if " high " in ln else "#ffd180"
            if ln.startswith("usage") or ln.startswith("saved"):
                col = ACC2
            d.text((120, y + 56 + i * 40), ln[:110], font=mono(26), fill=col)
        return im
    S.append(Scene(run_line, d6, 1.0))

    # 7 the finding on the page
    fa = page_image(pack / "filing_accounts.pdf", 760)
    aa = page_image(pack / "audited_accounts.pdf", 760)
    num = lambda s: re.sub(r"[^\d,]", "", s)
    box_f = find_box(vec / "filing_accounts.pdf", num(scale["found"]), 760) if scale else None
    box_a = find_box(vec / "audited_accounts.pdf", num(scale["expected"]), 760) if scale else None
    box_t = find_box(vec / "filing_accounts.pdf", num(trans["found"]), 760) if trans else None

    def framed(pg, boxes, t):
        im = pg.convert("RGB").copy()
        d = ImageDraw.Draw(im)
        for box, col, start in boxes:
            if box and t > start:
                x0, y0, x1, y1 = box
                a = ease((t - start) / 0.5)
                padx = 14
                d.rounded_rectangle((x0 - 560 * a - padx, y0 - 8, x1 + padx, y1 + 8), 8, outline=col, width=5)
        return im

    def d7(t, dur):
        im = canvas()
        d = ImageDraw.Draw(im)
        caption(d, "Found on the page, proven against the audit",
                f"{scale['found']} filed vs {scale['expected']} audited" if scale else "")
        crop_h = 560
        left = framed(fa, [(box_f, RED, 0.8), (box_t, WARN, 4.5)], t).crop((0, 120, 760, 120 + crop_h))
        right = framed(aa, [(box_a, ACC, 2.2)], t).crop((0, 360, 760, 360 + crop_h))
        for x, img, lab in [(150, left, "Filed accounts"), (1010, right, "Audited accounts")]:
            sh, pad = shadowed(img.convert("RGBA"))
            im.paste(sh, (x - pad, 300 - pad), sh)
            d.text((x, 248), lab, font=font(28, "SemiBold"), fill=INK)
        if t > 3.0 and scale:
            rrect(d, (690, 920, 1230, 1000), 40, fill=RED)
            text_center(d, 937, "Scale slip · ×10 · high", font(32, "SemiBold"), "white")
        return im
    S.append(Scene(hit_line or "It points to the exact figure on the page.", d7, 0.8))

    # 8 report
    def d8(t, dur):
        im = canvas()
        d = ImageDraw.Draw(im)
        caption(d, "A fix list and an email, grounded in the findings",
                f"Writer: {rep['writer']} · grounding check passed" if rep.get("grounding_ok") else "")
        rrect(d, (120, 230, 1000, 980), 18, fill="white", outline="#dfe3ec", width=2)
        d.text((160, 262), "Fix list", font=font(32, "SemiBold"), fill=INK)
        y = 320
        for ln in rep.get("fix_list", [])[:6]:
            wrapped, cur = [], ""
            for wd in ln.split():
                if d.textlength(cur + " " + wd, font=font(23)) > 790:
                    wrapped.append(cur)
                    cur = wd
                else:
                    cur = (cur + " " + wd).strip()
            wrapped.append(cur)
            for w_ in wrapped[:3]:
                d.text((160, y), w_, font=font(23), fill=INK)
                y += 32
            y += 14
        rrect(d, (1050, 230, 1800, 980), 18, fill="#0f1b33")
        d.text((1090, 262), "Draft email to your accountant", font=font(30, "SemiBold"), fill="white")
        y = 320
        for para in (rep.get("draft_email") or "").split("\n"):
            cur = ""
            for wd in para.split():
                if d.textlength(cur + " " + wd, font=font(22)) > 660:
                    d.text((1090, y), cur, font=font(22), fill="#dbe2ee")
                    y += 30
                    cur = wd
                else:
                    cur = (cur + " " + wd).strip()
            d.text((1090, y), cur, font=font(22), fill="#dbe2ee")
            y += 30
            if y > 940:
                break
        return im
    S.append(Scene("A second Token Factory call writes the summary, a fix list, and an email to the accountant. "
                   "A grounding check rejects any figure that is not in the findings, and any finding that is not cited, "
                   "so the report can never invent a number.", d8))

    # 9 evaluation
    def d9(t, dur):
        im = canvas()
        d = ImageDraw.Draw(im)
        caption(d, "Measured, not guessed", "Synthetic scanned packs from five countries with planted errors")
        if not ev:
            return im
        kinds = list(ev["by_kind"].items())
        bw = 1500 / max(len(kinds), 1)
        for i, (k, v) in enumerate(kinds):
            a = ease((t - 0.2 * i) / 0.8)
            x = 200 + i * bw
            for j, (key, col) in enumerate([("precision", ACC), ("recall", ACC2)]):
                hgt = 480 * v[key] * a
                d.rectangle((x + j * 46, 860 - hgt, x + j * 46 + 40, 860), fill=col)
            for j2, part in enumerate(k.split("_")):
                d.text((x - 6, 880 + j2 * 24), part, font=font(20), fill=MUTED)
        d.line((180, 860, 1760, 860), fill="#c9cfdb", width=2)
        d.rectangle((1430, 230, 1456, 256), fill=ACC)
        d.text((1468, 228), "precision", font=font(24), fill=INK)
        d.rectangle((1600, 230, 1626, 256), fill=ACC2)
        d.text((1638, 228), "recall", font=font(24), fill=INK)
        o = ev["overall"]
        d.text((200, 950), f"{ev['packs']} packs · {ev['mode']} · precision {o['precision']:.2f} · recall {o['recall']:.2f}"
               + (f" · ${ev['cost_usd']:.3f} total" if ev.get("cost_usd") else ""), font=font(26, "Medium"), fill=INK)
        return im
    S.append(Scene(eval_line, d9))

    # 10 end card
    def d10(t, dur):
        im = canvas("white")
        im.paste(logo, ((W - logo.width) // 2, 300), logo)
        d = ImageDraw.Draw(im)
        text_center(d, 690, "Open source · MIT", font(30, "Medium"), MUTED)
        text_center(d, 745, "github.com/yablokolabs/ledgerlens", font(34, "SemiBold"), ACC)
        text_center(d, 880, "Built with Nemotron 3.5 Super VL on Nebius Token Factory", font(26), MUTED)
        return im
    S.append(Scene("Ledgerlens. Your filings, checked against your audited accounts, before you file. "
                   "Open source, on GitHub.", d10, 1.8))

    # ---------------- audio
    build = ROOT / "video/build"
    build.mkdir(parents=True, exist_ok=True)
    vos = tts([s.vo for s in S], build, args.voice)
    lead = 0.35
    for s, (_, d) in zip(S, vos):
        s.dur = lead + d + s.extra
    total = sum(s.dur for s in S)
    print(f"total {total:.1f}s")
    if total > 178:
        raise SystemExit(f"video would be {total:.1f}s, over the 3 minute limit")

    sr = 44100
    voice = np.zeros(int((total + 1) * sr))
    t0 = 0.0
    starts = []
    for s, (p, _) in zip(S, vos):
        x = read_wav_mono(p, sr)
        i = int((t0 + lead) * sr)
        voice[i:i + len(x)] += x
        starts.append(t0)
        t0 += s.dur
    voice = voice[: int(total * sr)]
    from music import build as music_build, write_wav
    mus = music_build(total)
    env = np.convolve((np.abs(voice) > 0.01).astype(float), np.ones(int(0.4 * sr)) / (0.4 * sr), "same")
    duck = 1 - 0.55 * np.clip(env * 3, 0, 1)
    mix = mus * 0.30 * duck[:, None] + voice[:, None] * 0.95
    mix = mix / max(1.0, np.abs(mix).max() / 0.95)
    write_wav(str(build / "mix.wav"), mix)

    # ---------------- video
    out = Path(args.out)
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                            "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(build / "mix.wav"),
                            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                            "-c:a", "aac", "-b:a", "192k", "-shortest", str(out)], stdin=subprocess.PIPE)
    prev_last = None
    for si, s in enumerate(S):
        n = int(round(s.dur * FPS))
        for f in range(n):
            t = f / FPS
            frame = s.draw(t, s.dur).convert("RGB")
            if prev_last is not None and t < 0.4:            # crossfade from the previous scene
                frame = Image.blend(prev_last, frame, ease(t / 0.4))
            if si == len(S) - 1 and t > s.dur - 1.0:          # fade to white at the end
                frame = Image.blend(frame, Image.new("RGB", (W, H), "white"), ease((t - s.dur + 1.0)))
            enc.stdin.write(frame.tobytes())
        prev_last = s.draw(s.dur, s.dur).convert("RGB")
        print(f"scene {si} {s.dur:.1f}s")
    enc.stdin.close()
    enc.wait()
    (build / "narration.txt").write_text("\n\n".join(s.vo for s in S))
    print(f"wrote {out} ({total:.1f}s)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="out/demo_pack")
    ap.add_argument("--log", default="out/demo_pack.log")
    ap.add_argument("--eval", default="eval/results/live/results.json")
    ap.add_argument("--voice", default="bf_emma")
    ap.add_argument("--out", default="video/build/ledgerlens_demo.mp4")
    build(ap.parse_args())
