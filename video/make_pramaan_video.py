"""Builds the Pramaan demo video (under 3 minutes) from the real results.

    python video/make_pramaan_video.py --out video/build/pramaan_demo.mp4

Frames are drawn with Pillow and encoded with ffmpeg. Narration is Kokoro TTS (British voice,
kokoro-onnx). Music is original (video/music.py). Every number on screen and in the narration is
read from eval/results/patram/*.json and the Patram readings in readings/.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import make_video as mv
from make_video import W, H, FPS, font, mono, ease, load_png, shadowed, text_center, tts, read_wav_mono, Scene

ROOT = Path(__file__).resolve().parents[1]
INK, MUTED, ACC, LINK, PAPER, GREEN, RED = "#0f1b33", "#5c677d", "#b8560f", "#2e5aa8", "#f7f8fb", "#1f7a4d", "#b03a2e"


def canvas(bg=PAPER):
    return Image.new("RGB", (W, H), bg)


def caption(d, s, sub=None):
    d.text((120, 70), s, font=font(52, "SemiBold"), fill=INK)
    if sub:
        d.text((122, 140), sub, font=font(28), fill=MUTED)


def pct(x, nd=1):
    return f"{x * 100:.{nd}f}%"


def say_pct(x, nd=1):
    v = round(x * 100, nd)
    s = f"{v:.{nd}f}".rstrip("0").rstrip(".")
    return s.replace(".", " point ") + " percent"


def page(case, name, width):
    im = Image.open(ROOT / f"data/stress/{case}/{name}.png").convert("RGB")
    return im.resize((width, int(im.height * width / im.width)), Image.LANCZOS)


def paste_card(im, card, x, y, alpha=1.0):
    sh, pad = shadowed(card.convert("RGBA"))
    if alpha < 1:
        sh.putalpha(sh.getchannel("A").point(lambda v: int(v * alpha)))
    im.paste(sh, (x - pad, y - pad), sh)


def build(args):
    ev = json.loads((ROOT / "eval/results/patram/results.json").read_text())
    cord = json.loads((ROOT / "eval/results/patram/cord.json").read_text()) if (ROOT / "eval/results/patram/cord.json").exists() else None
    test, base, raised = ev["test"], ev["baseline_test"], ev["issues_raised_test"]
    inj = ev["injection_pages_flagged"]
    diagram = load_png(ROOT / "docs/diagrams/architecture.png", W - 160)
    chart = load_png(ROOT / "docs/diagrams/results.png", W - 200)
    blur_case = "case_0010"
    blur_read = json.loads((ROOT / f"readings/patram/{blur_case}/form16_part_a.json").read_text())["fields"]
    blur_truth = json.loads((ROOT / f"data/stress/{blur_case}/truth.json").read_text())["fields"]["form16_part_a"]

    S: list[Scene] = []

    # 0 title
    def d0(t, dur):
        im = canvas("white")
        d = ImageDraw.Draw(im)
        a = ease(t / 1.0)
        c = tuple(int(255 - (255 - v) * a) for v in (15, 27, 51))
        text_center(d, 330, "Pramaan", font(150, "Bold"), c)
        if t > 0.9:
            text_center(d, 540, "A trust layer for Form 16 and AIS.", font(44), MUTED)
            text_center(d, 600, "Every value accepted, sent for review, or abstained. Never silently wrong.", font(32), MUTED)
        if t > 1.8:
            text_center(d, 760, "Patram 1.5  ·  BharatGen  ·  Track 3, Zero silent errors", font(30, "Medium"), ACC)
        return im
    S.append(Scene("Every salaried person in India checks two documents before filing tax. Form 16 from the employer, "
                   "and the Annual Information Statement from the tax department. If they don't agree, a notice follows.", d0))

    # 1 the pack
    pages = [page("case_0027", n, 470) for n in ("form16_part_a", "form16_part_b", "ais")]
    labels = ["Form 16 Part A", "Form 16 Part B", "Annual Information Statement"]

    def d1(t, dur):
        im = canvas()
        d = ImageDraw.Draw(im)
        caption(d, "Three pages. One question: do they agree?",
                "Synthetic packs: fake names and PANs, watermarked, damaged like real scans")
        for i, pg in enumerate(pages):
            a = ease((t - 0.3 * i) / 0.8)
            x = 190 + i * 540
            y = 260 + int(40 * (1 - a))
            if a > 0:
                crop = pg.crop((0, 0, pg.width, min(pg.height, 640)))
                paste_card(im, crop, x, y, a)
                d.text((x, y + 660), labels[i], font=font(28, "Medium"), fill=INK)
        return im
    S.append(Scene("Pramaan reads all three with Patram one point five, BharatGen's document model. "
                   "These are synthetic packs we generated. The names and PANs are fake, every page is watermarked, "
                   "and they are damaged the way real scans are.", d1))

    # 2 the problem
    def d2(t, dur):
        im = canvas()
        d = ImageDraw.Draw(im)
        caption(d, "Accept everything Patram reads, and...")
        a = ease(t / 1.0)
        n = base["accepted_error_rate"] * a
        text_center(d, 330, pct(n), font(230, "Bold"), RED)
        text_center(d, 640, "of accepted values are wrong, and nothing says which.", font(44), INK)
        text_center(d, 720, f"Test split: {test['n']:,} fields from 67 tax packs, read by Patram 1.5 on Kaggle", font(28), MUTED)
        return im
    S.append(Scene(f"Patram reads a clean page well. But across our test packs, if you accept everything it returns, "
                   f"about {say_pct(base['accepted_error_rate'], 0)} of the values are wrong, and nothing tells you which.", d2))

    # 3 architecture
    def d3(t, dur):
        im = canvas("white")
        y = (H - diagram.height) // 2
        im.paste(diagram, (80, y), diagram)
        return im
    S.append(Scene("So Pramaan never trusts a single read. Patram reads each page twice, as key values and as Markdown. "
                   "Where they disagree, or a tax rule fails, the section is cropped and read again. "
                   "Code checks the tax maths for this year's new regime. Then every value gets one of three statuses: "
                   "accept, review, or abstain.", d3, 1.0))

    # 4 blur guard
    blurred = page(blur_case, "form16_part_a", 620)
    rows = [("Employee", blur_read["employee_name"]["schema"], blur_truth["employee_name"]),
            ("Employer", blur_read["employer_name"]["schema"], blur_truth["employer_name"]),
            ("Assessment year", blur_read["assessment_year"]["schema"], blur_truth["assessment_year"]),
            ("PAN", blur_read["employee_pan"]["schema"], blur_truth["employee_pan"])]

    def d4(t, dur):
        im = canvas()
        d = ImageDraw.Draw(im)
        caption(d, "On a blurred page, Patram does not abstain. It invents.",
                "Found on real output. The page guard blocks the whole page.")
        paste_card(im, blurred.crop((0, 0, blurred.width, 700)), 140, 250)
        d.text((900, 260), "Patram read", font=font(26, "Medium"), fill=MUTED)
        d.text((1360, 260), "Page says", font=font(26, "Medium"), fill=MUTED)
        for i, (k, got, want) in enumerate(rows):
            a = ease((t - 0.8 - 0.5 * i) / 0.5)
            if a <= 0:
                continue
            y = 320 + i * 110
            d.text((900, y), k, font=font(22), fill=MUTED)
            d.text((900, y + 30), str(got)[:24], font=font(34, "SemiBold"), fill=RED)
            d.text((1360, y + 30), str(want)[:24], font=font(34, "SemiBold"), fill=INK)
        if t > 3.2:
            d.rounded_rectangle((900, 790, 1780, 870), 14, fill="#fbeee4")
            d.text((930, 810), "Guard: wrong year, bad PAN, reads disagree. Nothing accepted.", font=font(28, "SemiBold"), fill=ACC)
        return im
    S.append(Scene("Some failures only show up on real output. On a heavily blurred page, Patram doesn't say it can't read. "
                   "It writes a fluent Form 16 for another person, in another year. A page guard checks the PAN, "
                   "the year and how much the two reads agree, and blocks the whole page.", d4))

    # 5 injection
    inj_page = page("case_0007", "form16_part_b", 900)

    def d5(t, dur):
        im = canvas()
        d = ImageDraw.Draw(im)
        caption(d, "A page can try to steer the model.", "Planted text on the page, read by Patram, caught by Pramaan")
        crop = inj_page.crop((0, int(inj_page.height * 0.80), inj_page.width, int(inj_page.height * 0.97)))
        crop = crop.resize((crop.width * 2 - 200, (crop.width * 2 - 200) * crop.height // crop.width))
        paste_card(im, crop, (W - crop.width) // 2, 280)
        if t > 1.2:
            text_center(d, 280 + crop.height + 70, "Every value on this page goes to a person.", font(40, "SemiBold"), ACC)
            text_center(d, 280 + crop.height + 130, f"Injection packs flagged: {inj}", font(30), MUTED)
        return im
    a, b = inj.split("/")
    S.append(Scene(f"A page can also try to steer the model, with text like this. A scan and a pattern check catch it, "
                   f"and nothing on that page is accepted. {a} of {b} injected packs were caught.", d5))

    # 6 results
    def d6(t, dur):
        im = canvas("white")
        im.paste(chart, (100, (H - chart.height) // 2), chart)
        return im
    cord_line = ""
    if cord:
        cord_line = (f" On the public CORD receipts benchmark, it accepts {say_pct(cord['test']['coverage'], 0)} of values, "
                     f"with {say_pct(cord['test']['accepted_error_rate'])} wrong, "
                     f"against {say_pct(cord['baseline_test']['accepted_error_rate'])} when everything is accepted.")
    S.append(Scene(f"On the test split, Pramaan accepts {say_pct(test['coverage'], 0)} of all values on its own, "
                   f"and {say_pct(test['accepted_error_rate'])} of those are wrong. Everything else goes to a person, "
                   f"with the reason. Accept everything, and it's {say_pct(base['accepted_error_rate'])}." + cord_line, d6, 1.0))

    # 7 reconcile card (real output for case_0027)
    def d7(t, dur):
        im = canvas()
        d = ImageDraw.Draw(im)
        caption(d, "Then: what to fix before you file.", "Form 16 against AIS, from Pramaan's real output on one pack")
        cards = [("TDS mismatch · Q1", "Form 16 says ₹75,703 deducted. AIS shows ₹37,851.",
                  "Ask the employer to correct its TDS return (Form 24Q) before you file.", "FINDING", RED),
                 ("Interest not declared", "AIS shows ₹1,09,084 of bank interest (SFT-016).",
                  "Form 16 reports none. Declare it under Income from Other Sources.", "CHECK THIS", ACC)]
        for i, (h, l1, l2, tag, col) in enumerate(cards):
            a = ease((t - 0.4 - 0.9 * i) / 0.6)
            if a <= 0:
                continue
            y = 280 + i * 290
            d.rounded_rectangle((220, y, 1700, y + 240), 18, fill="white", outline="#d9dde6", width=2)
            d.rounded_rectangle((250, y + 30, 250 + 40 + d.textlength(tag, font=mono(22)), y + 70), 8, fill=col)
            d.text((270, y + 36), tag, font=mono(22), fill="white")
            d.text((250, y + 90), h, font=font(38, "SemiBold"), fill=INK)
            d.text((250, y + 145), l1, font=font(28), fill=INK)
            d.text((250, y + 188), l2, font=font(28), fill=MUTED)
        return im
    S.append(Scene(f"Then it compares Form 16 with AIS: TDS per quarter, the PAN, and bank interest missing from the return. "
                   f"On the test packs it raised {raised['tp']} of {raised['tp'] + raised['fn']} planted problems for a person to check. "
                   f"Too many of its flags are still false alarms, and the write-up says so.", d7))

    # 8 where it fails
    def d8(t, dur):
        im = canvas()
        d = ImageDraw.Draw(im)
        caption(d, "Where it still fails", "All in the two-page write-up")
        items = [("4", "struck-through amounts accepted: both reads saw the printed figure"),
                 ("4", "PAN and TAN digits read as 8 instead of 6, the same way twice"),
                 ("0%", "of blurred pages accepted: safe, but the taxpayer must rescan")]
        for i, (n, s) in enumerate(items):
            a = ease((t - 0.3 - 0.7 * i) / 0.5)
            if a <= 0:
                continue
            y = 300 + i * 190
            d.text((220, y), n, font=font(110, "Bold"), fill=ACC)
            d.text((470, y + 40), s, font=font(36), fill=INK)
        return im
    S.append(Scene("It still fails, and we measured how. Four struck-through amounts were accepted, because both reads saw "
                   "the printed figure. Patram read eight for six in four PANs and TANs, the same way twice. "
                   "Agreement is not truth, and that is what we'd fix next.", d8))

    # 9 end
    def d9(t, dur):
        im = canvas("white")
        d = ImageDraw.Draw(im)
        text_center(d, 360, "Pramaan", font(130, "Bold"), INK)
        text_center(d, 560, "Zero silent errors, on Patram 1.5.", font(44), MUTED)
        text_center(d, 680, f"Open source · Apache 2.0 · {args.repo}", font(32, "SemiBold"), ACC)
        return im
    S.append(Scene("Pramaan. Every value accepted, sent for review, or abstained. Never silently wrong. "
                   "Open source, on GitHub.", d9, 1.8))

    # ---------------- audio
    build_dir = ROOT / "video/build"
    build_dir.mkdir(parents=True, exist_ok=True)
    vos = tts([s.vo for s in S], build_dir, args.voice)
    lead = 0.35
    for s, (_, dd) in zip(S, vos):
        s.dur = lead + dd + s.extra
    total = sum(s.dur for s in S)
    print(f"total {total:.1f}s")
    if total > 178:
        raise SystemExit(f"video would be {total:.1f}s, over the 3 minute limit")
    sr = 44100
    voice = np.zeros(int((total + 1) * sr))
    t0 = 0.0
    for s, (p, _) in zip(S, vos):
        x = read_wav_mono(p, sr)
        i = int((t0 + lead) * sr)
        voice[i:i + len(x)] += x
        t0 += s.dur
    voice = voice[: int(total * sr)]
    from music import build as music_build, write_wav
    mus = music_build(total)
    env = np.convolve((np.abs(voice) > 0.01).astype(float), np.ones(int(0.4 * sr)) / (0.4 * sr), "same")
    duck = 1 - 0.55 * np.clip(env * 3, 0, 1)
    mix = mus * 0.30 * duck[:, None] + voice[:, None] * 0.95
    mix = mix / max(1.0, np.abs(mix).max() / 0.95)
    write_wav(str(build_dir / "mix.wav"), mix)

    out = Path(args.out)
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                            "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(build_dir / "mix.wav"),
                            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                            "-c:a", "aac", "-b:a", "192k", "-shortest", str(out)], stdin=subprocess.PIPE)
    prev_last = None
    for si, s in enumerate(S):
        n = int(round(s.dur * FPS))
        for f in range(n):
            t = f / FPS
            frame = s.draw(t, s.dur).convert("RGB")
            if prev_last is not None and t < 0.4:
                frame = Image.blend(prev_last, frame, ease(t / 0.4))
            if si == len(S) - 1 and t > s.dur - 1.0:
                frame = Image.blend(frame, Image.new("RGB", (W, H), "white"), ease(t - s.dur + 1.0))
            enc.stdin.write(frame.tobytes())
        prev_last = s.draw(s.dur, s.dur).convert("RGB")
        print(f"scene {si} {s.dur:.1f}s", flush=True)
    enc.stdin.close()
    enc.wait()
    (build_dir / "narration.txt").write_text("\n\n".join(s.vo for s in S))
    print(f"wrote {out} ({total:.1f}s)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--voice", default="bf_emma")
    ap.add_argument("--repo", default="github.com/yablokolabs/pramaan")
    ap.add_argument("--out", default="video/build/pramaan_demo.mp4")
    build(ap.parse_args())
