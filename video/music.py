"""Original background music, synthesised with numpy (no samples, no third-party audio).

    python video/music.py 165 video/build/music.wav

Calm piano over soft pads in F major at 92 bpm, with a light pulse in the middle
section. Written for this video, so it is free to use.
"""
from __future__ import annotations

import sys
import wave

import numpy as np

SR = 44100
rng = np.random.default_rng(11)


def hz(m):
    return 440 * 2 ** ((m - 69) / 12)


def piano(m, dur=2.5, vel=0.5):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = hz(m)
    s = np.zeros(n)
    for k, a in enumerate([1, .45, .25, .14, .08], 1):
        s += a * np.sin(2 * np.pi * f * k * t * (1 + 0.0004 * k * k)) * np.exp(-t * (1.2 + 0.9 * k) * (f / 440) ** 0.3)
    env = np.minimum(1, t / 0.004) * np.clip((dur - t) / 0.06, 0, 1)
    return s * env * vel * 0.22


def pad(ms, dur, vel=0.2, att=1.2, rel=1.4):
    n = int(dur * SR)
    t = np.arange(n) / SR
    s = np.zeros(n)
    for m in ms:
        for d in (-0.07, 0, 0.07):
            f = hz(m) * 2 ** (d / 12)
            ph = rng.random() * 6
            s += np.sin(2 * np.pi * f * t + ph) + 0.25 * np.sin(4 * np.pi * f * t + ph)
    env = np.minimum(1, t / att) * np.clip((dur - t) / rel, 0, 1)
    return s * env * vel / len(ms) / 3 * 0.5


def tick(vel=0.1):
    n = int(0.05 * SR)
    t = np.arange(n) / SR
    return np.convolve(rng.standard_normal(n), np.ones(5) / 5, "same") * np.exp(-t * 90) * vel


def kick(vel=0.35):
    n = int(0.3 * SR)
    t = np.arange(n) / SR
    f = 50 + 60 * np.exp(-t * 30)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 10) * vel


def build(total: float) -> np.ndarray:
    N = int((total + 1) * SR)
    L, R = np.zeros(N), np.zeros(N)

    def add(sig, t, pan=0.0, g=1.0):
        i = int(t * SR)
        if i >= N:
            return
        s = sig[:N - i] * g
        L[i:i + len(s)] += s * np.sqrt(0.5 * (1 - pan))
        R[i:i + len(s)] += s * np.sqrt(0.5 * (1 + pan))

    beat = 60 / 92
    bar = 4 * beat
    chords = [[53, 57, 60], [50, 53, 57], [46, 50, 53], [48, 52, 55]]   # F Dm Bb C
    bass = [41, 38, 34, 36]
    melody = [[72, 69, 67, 69], [65, 67, 69, 72], [74, 72, 70, 69], [67, 65, 64, 67]]
    t, i = 0.0, 0
    pulse_from, pulse_to = total * 0.3, total * 0.8
    while t < total - bar * 0.5:
        c = chords[i % 4]
        add(pad(c + [c[0] + 12], bar + 1.4, 0.2), t)
        add(piano(bass[i % 4] - 12, bar + 0.8, 0.5), t, -0.1)
        for j, b in enumerate([0, 1.5, 2, 3]):
            add(piano(c[j % 3] + 12, 1.4, 0.26), t + b * beat, 0.3 * (-1) ** j)
        if i >= 2:
            for j, m in enumerate(melody[i % 4]):
                add(piano(m, 2.0, 0.34 if j == 0 else 0.24), t + j * beat, 0.15)
        if pulse_from <= t <= pulse_to:
            for b in range(4):
                add(kick(0.28), t + b * beat)
                add(tick(0.08), t + (b + 0.5) * beat, 0.4)
        t += bar
        i += 1
    add(pad([41, 53, 57, 60, 65], 6, 0.25, att=0.4, rel=4), max(t - bar * 0.5, 0))
    mix = np.stack([L, R], 1)[: int(total * SR)]
    fade = int(3 * SR)
    mix[-fade:] *= np.linspace(1, 0, fade)[:, None]
    mix[: int(SR)] *= np.linspace(0, 1, int(SR))[:, None]
    return mix / (np.abs(mix).max() + 1e-9) * 0.8


def write_wav(path: str, mix: np.ndarray) -> None:
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((mix * 32767).astype(np.int16).tobytes())


if __name__ == "__main__":
    write_wav(sys.argv[2], build(float(sys.argv[1])))
