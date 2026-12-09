"""A small plucked-string synthesiser (Karplus-Strong) so the app can play and export a preview
without any sample library. It is a preview, not a replacement for Ample Guitar.

Needs numpy.
"""
from __future__ import annotations

import wave
from typing import Dict, List

import numpy as np

from .midi_io import Note

SR = 44100
RING_CAP = 3.5      # seconds a plucked note is rendered for


def _t60(pitch: int) -> float:
    """Low strings ring for seconds, high strings die faster (matches a real acoustic)."""
    return float(np.clip(7.0 * (2.5 / 7.0) ** ((pitch - 40) / 36.0), 1.5, 8.0))


def pluck(pitch: int, sr: int = SR, seconds: float = RING_CAP) -> np.ndarray:
    freq = 440.0 * 2.0 ** ((pitch - 69) / 12.0)
    period = sr / freq
    n = max(2, int(round(period)))
    total = int(seconds * sr)
    rng = np.random.default_rng(pitch)

    exc = rng.uniform(-1.0, 1.0, n).astype(np.float32)
    # pick position: a comb notch near 1/6 of the string, plus a soft one-pole low-pass for the pick
    k = max(1, int(round(0.17 * n)))
    exc = exc - np.roll(exc, k)
    a = 0.62
    for i in range(1, n):
        exc[i] = a * exc[i] + (1 - a) * exc[i - 1]
    exc /= (np.sqrt(np.mean(exc ** 2)) + 1e-9)

    g = 10.0 ** (-3.0 * n / (sr * _t60(pitch)))        # loop gain per period => T60
    blocks = total // n + 2
    buf = np.empty(blocks * n, dtype=np.float32)
    prev = exc
    buf[:n] = prev
    last_pp = np.float32(0.0)                           # last sample of the block before prev
    e = np.empty(n + 1, dtype=np.float32)
    for kb in range(1, blocks):
        e[0] = last_pp
        e[1:] = prev
        cur = (e[1:] + e[:-1]) * (0.5 * g)
        buf[kb * n:(kb + 1) * n] = cur
        last_pp = prev[-1]
        prev = cur

    # integer delay line is slightly out of tune: stretch to the exact pitch
    # (the two-point average adds half a sample of delay, so the real loop length is n + 0.5)
    pos = np.arange(total, dtype=np.float64) * ((n + 0.5) / period)
    pos = np.minimum(pos, len(buf) - 1)
    out = np.interp(pos, np.arange(len(buf)), buf).astype(np.float32)

    # little woody thump + soft attack click
    t = np.arange(total, dtype=np.float32) / sr
    out += 0.35 * np.sin(2 * np.pi * 115.0 * t) * np.exp(-t * 45.0)
    out /= (np.abs(out).max() + 1e-9)
    return out


def render(notes: List[Note], bpm: float, sr: int = SR, tail: float = 1.5) -> np.ndarray:
    """Mix the notes (times in beats) into a mono float32 array in -1..1."""
    notes = [n for n in notes if 28 <= n.pitch <= 100]   # skip keyswitch notes
    if not notes:
        return np.zeros(sr, dtype=np.float32)
    spb = 60.0 / bpm
    end = max(n.start + n.dur for n in notes) * spb + tail + RING_CAP
    out = np.zeros(int(end * sr) + sr, dtype=np.float32)
    cache: Dict[int, np.ndarray] = {}
    release = int(0.10 * sr)
    for n in notes:
        smp = cache.get(n.pitch)
        if smp is None:
            smp = cache[n.pitch] = pluck(n.pitch, sr)
        length = min(len(smp), int((n.dur * spb + 0.10) * sr))
        if length < 32:
            continue
        seg = smp[:length] * (0.30 * (max(1, n.vel) / 127.0) ** 1.3)
        if length < len(smp):                  # note-off: short release instead of a hard cut
            r = min(release, length)
            seg[-r:] *= np.linspace(1.0, 0.0, r, dtype=np.float32)
        s0 = int(n.start * spb * sr)
        out[s0:s0 + length] += seg
    peak = float(np.abs(out).max())
    if peak > 0.92:
        out *= 0.92 / peak
    # trim trailing silence
    nz = np.nonzero(np.abs(out) > 1e-4)[0]
    if len(nz):
        out = out[: min(len(out), nz[-1] + sr // 4)]
    return out


def write_wav(path: str, audio: np.ndarray, sr: int = SR) -> None:
    pcm = (np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
