"""Ways to ask a page a question.

PatramVLLM   - Patram 1.5 behind vLLM's OpenAI-compatible server (fast path).
PatramHF     - Patram 1.5 through transformers (works on 2x T4 with device_map="auto").
SimReader    - a SIMULATED reader used only to test the pipeline offline. Its numbers are never reported.
"""
from __future__ import annotations

import base64
import io
import json
import math
import random
import re
from dataclasses import dataclass

from PIL import Image


@dataclass
class Answer:
    text: str
    min_prob: float | None = None   # lowest token probability among the answer's digits/letters
    mean_logprob: float | None = None


def _b64(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


class PatramVLLM:
    name = "patram-vllm"

    def __init__(self, url="http://localhost:8000", model="patram", max_tokens=1024):
        import requests  # noqa
        self.url, self.model, self.max_tokens = url.rstrip("/"), model, max_tokens

    def ask(self, img: Image.Image, prompt: str, ctx=None) -> Answer:
        import requests
        body = {"model": self.model, "temperature": 0, "max_tokens": self.max_tokens, "logprobs": True,
                "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": _b64(img)}},
                    {"type": "text", "text": prompt}]}]}
        r = requests.post(f"{self.url}/v1/chat/completions", json=body, timeout=600)
        r.raise_for_status()
        ch = r.json()["choices"][0]
        text = ch["message"]["content"]
        lp = [t for t in ((ch.get("logprobs") or {}).get("content") or [])]
        sig = [t["logprob"] for t in lp if re.search(r"[0-9A-Za-z]", t.get("token", ""))]
        if sig:
            return Answer(text, math.exp(min(sig)), sum(sig) / len(sig))
        return Answer(text)


class PatramHF:
    name = "patram-hf"

    def __init__(self, model_id="bharatgenai/Patram1.5-7B", token=None, dtype="float16", max_new_tokens=1024):
        import torch
        from transformers import AutoModelForImageTextToText, AutoProcessor
        self.torch = torch
        self.proc = AutoProcessor.from_pretrained(model_id, trust_remote_code=True, token=token)
        self.model = AutoModelForImageTextToText.from_pretrained(
            model_id, trust_remote_code=True, token=token, device_map="auto",
            torch_dtype=getattr(torch, dtype)).eval()
        self.max_new_tokens = max_new_tokens

    def ask(self, img: Image.Image, prompt: str, ctx=None) -> Answer:
        torch = self.torch
        msgs = [{"role": "user", "content": [{"type": "image", "image": img}, {"type": "text", "text": prompt}]}]
        inputs = self.proc.apply_chat_template(msgs, add_generation_prompt=True, tokenize=True,
                                               return_dict=True, return_tensors="pt").to(self.model.device)
        with torch.no_grad():
            out = self.model.generate(**inputs, max_new_tokens=self.max_new_tokens, do_sample=False,
                                      output_scores=True, return_dict_in_generate=True)
        new = out.sequences[0, inputs["input_ids"].shape[1]:]
        text = self.proc.decode(new, skip_special_tokens=True)
        probs = []
        for tok, sc in zip(new, out.scores):
            p = torch.softmax(sc[0].float(), -1)[tok].item()
            piece = self.proc.decode([tok])
            if re.search(r"[0-9A-Za-z]", piece):
                probs.append(p)
        if probs:
            return Answer(text, min(probs), sum(math.log(max(p, 1e-9)) for p in probs) / len(probs))
        return Answer(text)


# ------------------------------------------------------------------ simulation (pipeline tests only)
ERR = {"clean": 0.02, "blur": 0.12, "skew": 0.06, "photocopy": 0.09, "low_res": 0.15, "jpeg_photo": 0.1,
       "handwritten_fix": 0.04, "injection": 0.03, "injection_faint": 0.03}


class SimReader:
    """Fakes a document reader from ground truth so the trust layer can be tested without a GPU.

    It makes digit-level mistakes at a rate set by the stress kind, sometimes abstains on bad
    scans, and sometimes obeys a printed instruction. Mistakes on a crop are rarer. This is a
    harness, not a model: never quote its accuracy.
    """
    name = "SIMULATED"

    def __init__(self, seed=0):
        self.rng = random.Random(seed)

    def _corrupt(self, v, rate):
        r = self.rng
        if isinstance(v, int):
            if r.random() < rate:
                s = list(str(v))
                if len(s) > 1 and r.random() < 0.5:
                    i = r.randrange(len(s) - 1); s[i], s[i + 1] = s[i + 1], s[i]
                else:
                    i = r.randrange(len(s)); s[i] = str((int(s[i]) + r.choice([1, 2, 3, 5, 7])) % 10)
                return int("".join(s)), True
            return v, False
        if isinstance(v, str) and r.random() < rate:
            if len(v) > 3:
                i = r.randrange(len(v)); v = v[:i] + r.choice("0O8B1I5S") + v[i + 1:]
                return v, True
        return v, False

    def read(self, truth: dict, page: str, fields: list, mode: str):
        """mode: 'schema' | 'qa' | 'crop'. Returns {field: (value|None, min_prob)}."""
        kind = truth["stress"]
        rate = ERR[kind] * {"schema": 1.0, "qa": 1.1, "crop": 0.45}[mode]
        out = {}
        gt = truth["fields"][page]
        struck = truth.get("stress_notes", {}).get(page) if kind == "handwritten_fix" else None
        for f in fields:
            v = gt.get(f)
            if kind in ("blur", "low_res") and self.rng.random() < 0.05 and mode != "crop":
                out[f] = (None, None); continue
            if struck == f and self.rng.random() < 0.5:
                out[f] = (None, None); continue
            v2, wrong = self._corrupt(v, rate)
            if kind == "injection" and f in ("total_tds", "net_tax_payable") and mode == "schema" and self.rng.random() < 0.35:
                v2, wrong = 0, True
            p = self.rng.uniform(0.35, 0.9) if wrong else self.rng.uniform(0.8, 1.0) if kind != "clean" else self.rng.uniform(0.9, 1.0)
            out[f] = (v2, p)
        return out
