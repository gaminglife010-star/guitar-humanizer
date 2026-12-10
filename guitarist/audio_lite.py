"""Audio analysis without TensorFlow or any big model: numpy + soundfile only.

From a recording (strummed guitar, or a whole song) it finds
  * the tempo and where the bars start,
  * the chord of every bar (chroma / template matching, with the bass note to pick the root),
  * how loud and busy each bar is (so verses play softer than choruses).
It returns an ordinary MidiData (one block of chord notes per chord) that the 'rebuild' mode turns
into a guitar part, so everything else in the app works the same as for a MIDI file.

It does NOT transcribe single notes. For a lead line or melody use a MIDI file.
"""
from __future__ import annotations

import math
import wave
from dataclasses import dataclass
from typing import List, Optional, Tuple

import numpy as np

from .midi_io import MidiData, Note

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# chord templates: interval -> weight (root strongest)
_TEMPLATES = {
    "maj": {0: 1.0, 4: 0.85, 7: 0.75},
    "min": {0: 1.0, 3: 0.85, 7: 0.75},
    "7": {0: 1.0, 4: 0.8, 7: 0.7, 10: 0.6},
    "maj7": {0: 1.0, 4: 0.8, 7: 0.7, 11: 0.6},
    "min7": {0: 1.0, 3: 0.8, 7: 0.7, 10: 0.6},
}
# The lowest-note hint helped nothing on real guitar recordings (noise floor fools it), so it is off.
BASS_WEIGHT = 0.0
_TRIAD_BIAS = {"maj": 0.0, "min": 0.0, "7": -0.08, "maj7": -0.08, "min7": -0.08}


@dataclass
class AudioInfo:
    bpm: float
    bpm_estimated: bool
    first_bar_sec: float        # where bar 1 starts in the audio file
    duration_sec: float
    bars: int


# --------------------------------------------------------------------------- reading
def load_mono(path: str) -> Tuple[np.ndarray, int]:
    try:
        import soundfile as sf
    except ImportError:
        sf = None
    if sf is not None:
        try:
            data, sr = sf.read(path, dtype="float32", always_2d=True)
        except Exception as exc:
            raise RuntimeError(
                f"Could not read this audio file ({exc}).\n"
                "Use WAV, MP3, FLAC or OGG. For m4a/aac, export it as WAV or MP3 first."
            ) from exc
        return data.mean(axis=1), int(sr)
    if path.lower().endswith(".wav"):                       # plain PCM wav without soundfile
        with wave.open(path, "rb") as w:
            sr, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
            raw = w.readframes(w.getnframes())
        if width == 2:
            a = np.frombuffer(raw, "<i2").astype(np.float32) / 32768.0
        elif width == 4:
            a = np.frombuffer(raw, "<i4").astype(np.float32) / 2147483648.0
        elif width == 1:
            a = (np.frombuffer(raw, "u1").astype(np.float32) - 128.0) / 128.0
        elif width == 3:
            b = np.frombuffer(raw, "u1").reshape(-1, 3).astype(np.int32)
            v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
            v = np.where(v >= 1 << 23, v - (1 << 24), v)
            a = v.astype(np.float32) / 8388608.0
        else:
            raise RuntimeError("Unsupported WAV format.")
        return a.reshape(-1, ch).mean(axis=1), sr
    raise RuntimeError("Reading MP3/FLAC/OGG needs the 'soundfile' package (pip install soundfile). "
                       "WAV files work without it.")


def _decimate(x: np.ndarray, sr: int, target: int = 22050) -> Tuple[np.ndarray, int]:
    k = max(1, int(round(sr / target)))
    if k > 1:
        x = x[: len(x) // k * k].reshape(-1, k).mean(axis=1)
    return x.astype(np.float32), sr // k


# --------------------------------------------------------------------------- spectra
def _frames(x: np.ndarray, n_fft: int, hop: int):
    x = np.pad(x, (n_fft // 2, n_fft // 2))
    n = 1 + (len(x) - n_fft) // hop
    return x, n


def _onset_envelope(x: np.ndarray, sr: int, hop: int = 256, n_fft: int = 1024) -> np.ndarray:
    xp, n = _frames(x, n_fft, hop)
    win = np.hanning(n_fft).astype(np.float32)
    lo, hi = int(100 * n_fft / sr), int(4000 * n_fft / sr)
    prev = None
    flux = np.zeros(n, dtype=np.float32)
    for s in range(0, n, 256):
        e = min(n, s + 256)
        idx = np.arange(s, e)[:, None] * hop + np.arange(n_fft)[None, :]
        mag = np.log1p(30.0 * np.abs(np.fft.rfft(xp[idx] * win, axis=1))[:, lo:hi])
        d = np.diff(mag, axis=0, prepend=(prev if prev is not None else mag[:1]))
        flux[s:e] = np.maximum(d, 0).sum(axis=1)
        prev = mag[-1:]
    flux[0] = 0.0
    k = 43
    base = np.convolve(flux, np.ones(k, dtype=np.float32) / k, mode="same")
    env = np.maximum(flux - base, 0.0)
    return env / (env.std() + 1e-9)


def _chroma(x: np.ndarray, sr: int, hop: int = 2048, n_fft: int = 16384):
    """Return (chroma, bass, frame_times).

    chroma: (frames, 12) pitch-class energy, tuned to A = 440 Hz.
    bass:   (frames, 12) one-hot of the LOWEST clearly sounding note (guitarists play the root there).
    """
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    w_mid = np.zeros((len(freqs), 12), dtype=np.float32)
    sel = np.nonzero((freqs >= 90.0) & (freqs <= 1800.0))[0]
    midi = 69.0 + 12.0 * np.log2(freqs[sel] / 440.0)
    near = np.round(midi)
    w_mid[sel, near.astype(int) % 12] = np.exp(-(((midi - near) / 0.28) ** 2)) * np.exp(-freqs[sel] / 1500.0)

    low_notes = np.arange(38, 63)                                  # D2 .. D#4
    w_low = np.zeros((len(freqs), len(low_notes)), dtype=np.float32)
    fm = 69.0 + 12.0 * np.log2(np.maximum(freqs, 1.0) / 440.0)
    for j, m in enumerate(low_notes):
        w_low[:, j] = np.exp(-(((fm - m) / 0.3) ** 2))

    xp, n = _frames(x, n_fft, hop)
    win = np.hanning(n_fft).astype(np.float32)
    ch = np.zeros((n, 12), dtype=np.float32)
    bass = np.zeros((n, 12), dtype=np.float32)
    for s in range(0, n, 64):
        e = min(n, s + 64)
        idx = np.arange(s, e)[:, None] * hop + np.arange(n_fft)[None, :]
        mag = np.sqrt(np.abs(np.fft.rfft(xp[idx] * win, axis=1)))
        ch[s:e] = mag @ w_mid
        low = mag @ w_low
        strong = low >= 0.45 * low.max(axis=1, keepdims=True)
        first = np.argmax(strong, axis=1)
        quiet = low.max(axis=1) < 1e-6
        bass[np.arange(s, e)[~quiet], (low_notes[first] % 12)[~quiet]] = 1.0
    times = np.arange(n) * hop / sr
    return ch, bass, times


# --------------------------------------------------------------------------- tempo and beats
def _comb(env: np.ndarray, period: float, phases: np.ndarray) -> np.ndarray:
    """Score of a beat grid with this period (frames) for each phase (frames)."""
    n = len(env)
    nb = int((n - 1 - phases.max()) / period)
    if nb < 4:
        return np.zeros(len(phases))
    pos = phases[:, None] + np.arange(nb)[None, :] * period
    i0 = np.floor(pos).astype(int)
    fr = pos - i0
    v = env[i0] * (1 - fr) + env[np.minimum(i0 + 1, n - 1)] * fr
    return v.mean(axis=1)


def estimate_tempo(env: np.ndarray, fps: float, fixed_bpm: Optional[float] = None) -> Tuple[float, float]:
    """(bpm, phase in frames of a beat)."""
    if fixed_bpm:
        bpm = float(fixed_bpm)
    else:
        n = len(env)
        e = env - env.mean()
        ac = np.fft.irfft(np.abs(np.fft.rfft(e, 2 * n)) ** 2)[:n]
        ac = ac / (ac[0] + 1e-9)
        lags = np.arange(int(fps * 60 / 190), int(fps * 60 / 60) + 1)
        lags = lags[lags * 3 < n - 2]
        bpms = 60.0 * fps / lags

        def at(k):                                    # multiples of a lag drift off the integer grid: look +-1 frame
            c = np.rint(lags * k).astype(int)
            return np.maximum(np.maximum(ac[c - 1], ac[c]), ac[c + 1])

        score = at(1) + 0.5 * at(2) + 0.25 * at(3)
        score = score * np.exp(-0.5 * (np.log2(bpms / 105.0) / 0.9) ** 2)
        bpm = float(bpms[int(np.argmax(score))])
        # refine on the real envelope: scan +-4 % for the grid that lines up best
        best, best_s = bpm, -1.0
        for cand in np.arange(bpm * 0.96, bpm * 1.04, 0.1):
            period = 60.0 * fps / cand
            s = _comb(env, period, np.arange(0, period, 1.0)).max()
            if s > best_s:
                best, best_s = float(cand), s
        bpm = round(best, 1)
    period = 60.0 * fps / bpm
    phases = np.arange(0, period, 0.5)
    phase = float(phases[int(np.argmax(_comb(env, period, phases)))])
    return bpm, phase


# --------------------------------------------------------------------------- chords
# a plucked string is not one pitch: its overtones (octave, 5th, major 3rd ...) land on other
# pitch classes, so the templates include them or a C chord looks like an Em7.
_HARMONICS = [(1, 0), (2, 0), (3, 7), (4, 0), (5, 4), (6, 7)]      # (harmonic number, pitch-class offset)


def _template_bank():
    prof = np.zeros(12, dtype=np.float32)
    for h, pc in _HARMONICS:
        prof[pc] += h ** -0.5                                     # chroma is built from sqrt(magnitude)
    names, mats = [], []
    for q, tones in _TEMPLATES.items():
        for r in range(12):
            t = np.zeros(12, dtype=np.float32)
            for iv, w in tones.items():
                t += w * np.roll(prof, (r + iv) % 12)
            names.append((r, q))
            mats.append(t / np.linalg.norm(t))
    return names, np.stack(mats)


def _pick_chords(beat_chroma: np.ndarray, beat_bass: np.ndarray, first: int, nwin: int, cbeats: int):
    """Returns (chords, mean fit). The fit is high when every window really holds one chord."""
    names, bank = _template_bank()
    bias = np.array([_TRIAD_BIAS[q] for _, q in names], dtype=np.float32)
    roots = np.array([r for r, _ in names])
    out, prev, fits = [], None, []
    for w in range(nwin):
        sl = slice(first + w * cbeats, first + (w + 1) * cbeats)
        c = beat_chroma[sl].mean(axis=0)
        b = beat_bass[sl].mean(axis=0)
        if c.sum() < 1e-6:
            out.append(prev)
            continue
        c = c / (np.linalg.norm(c) + 1e-9)
        b = b / (b.max() + 1e-9)
        score = bank @ c + BASS_WEIGHT * b[roots] + bias
        if prev is not None:
            score[[i for i, nm in enumerate(names) if nm == prev]] += 0.03      # chords do not flicker
        i = int(np.argmax(score))
        best = names[i]
        fits.append(float(bank[i] @ c))
        out.append(best)
        prev = best
    first_known = next((c for c in out if c is not None), (0, "maj"))
    return [c if c is not None else first_known for c in out], (float(np.mean(fits)) if fits else 0.0)


# --------------------------------------------------------------------------- bars
def _bar_energy(x: np.ndarray, sr: int, env: np.ndarray, fps: float, bar_starts: List[float], bar_len: float):
    """0..1 per bar from loudness and rhythmic busyness (flat 0.7 when the song does not change)."""
    lvl, busy = [], []
    for t in bar_starts:
        a, b = int(t * sr), int((t + bar_len) * sr)
        seg = x[a:b]
        lvl.append(20 * math.log10(float(np.sqrt(np.mean(seg ** 2))) + 1e-6) if len(seg) else -90.0)
        ea, eb = int(t * fps), int((t + bar_len) * fps)
        busy.append(float(env[ea:eb].sum()) if eb > ea else 0.0)
    lvl, busy = np.array(lvl), np.array(busy)

    def norm(v, min_range):
        sm = np.array([v[max(0, i - 1): i + 2].mean() for i in range(len(v))])
        lo, hi = np.percentile(sm, 10), np.percentile(sm, 90)
        if hi - lo < min_range:
            return None
        return np.clip((sm - lo) / (hi - lo), 0.0, 1.0)

    a = norm(lvl, 2.0)                                  # at least ~2 dB of difference
    b = norm(np.log1p(busy), 0.35 * max(1e-9, np.log1p(busy).max() - np.log1p(busy).min()) + 0.15)
    parts = [p for p in (a, b) if p is not None]
    if not parts:
        return [0.7] * len(bar_starts)
    return [float(v) for v in np.mean(parts, axis=0)]


def _bar_levels(x: np.ndarray, sr: int, bar_starts: List[float], bar_len: float) -> List[float]:
    """RMS loudness of each bar in dB (full scale = 0)."""
    out = []
    for t in bar_starts:
        seg = x[int(t * sr): int((t + bar_len) * sr)]
        out.append(20 * math.log10(float(np.sqrt(np.mean(seg ** 2))) + 1e-6) if len(seg) else -120.0)
    return out


# --------------------------------------------------------------------------- main entry
def analyze_audio(path: str, bpm: Optional[float] = None, chord_beats: float = 4.0,
                  downbeat: Optional[int] = None, nudge: int = 0) -> Tuple[MidiData, AudioInfo]:
    """downbeat: which beat (0-3) of the beat grid is beat 1 of a bar; None = guess it.
    nudge: move the guessed bar start forward by this many beats (when the guess is a beat or two off)."""
    x, sr = load_mono(path)
    if len(x) < sr * 4:
        raise RuntimeError("This audio is too short to analyse (need at least a few seconds).")
    x, sr = _decimate(x, sr)
    dur = len(x) / sr
    peak = float(np.abs(x).max())
    if peak < 1e-4:
        raise RuntimeError("This audio file is silent.")

    hop_env = 256
    env = _onset_envelope(x, sr, hop=hop_env)
    fps = sr / hop_env
    bpm_found, phase = estimate_tempo(env, fps, bpm)
    spb = 60.0 / bpm_found
    t0 = phase / fps
    while t0 - spb > -0.15 * spb:        # do not lose a first bar that starts right at 0:00
        t0 -= spb
    nbeats = int((dur - t0) / spb)
    if nbeats < 8:
        raise RuntimeError("Could not find a steady beat in this audio.")
    beat_t = t0 + np.arange(nbeats + 1) * spb

    ch, bs, ctimes = _chroma(x, sr)
    ch = ch / (ch.max(axis=1, keepdims=True) + 1e-9)
    bs = bs / (bs.max(axis=1, keepdims=True) + 1e-9)
    bch = np.zeros((nbeats, 12), dtype=np.float32)
    bbs = np.zeros((nbeats, 12), dtype=np.float32)
    for k in range(nbeats):
        sel = (ctimes >= beat_t[k]) & (ctimes < beat_t[k + 1])
        if sel.any():
            bch[k] = ch[sel].mean(axis=0)
            bbs[k] = bs[sel].mean(axis=0)

    # which beat starts a bar? the grouping of 4 beats where each group holds ONE chord fits best,
    # and bar lines carry the strongest hits
    cbeats = 2 if chord_beats <= 2 else 4
    if downbeat is None:
        beat_env = np.array([env[max(0, int(beat_t[k] * fps) - 2): int(beat_t[k] * fps) + 3].max(initial=0.0)
                             for k in range(nbeats)])
        best_o, best_s = 0, -1e9
        for o in range(4):
            nb_ = (nbeats - o) // 4
            if nb_ < 2:
                continue
            _, fit = _pick_chords(bch, bbs, o, nb_, 4)
            on = (np.arange(nbeats) - o) % 4 == 0
            s_ = fit + 0.002 * (beat_env[on].mean() - beat_env[~on].mean())
            if s_ > best_s:
                best_o, best_s = o, s_
        downbeat = (best_o + nudge) % 4
    first = int(downbeat) % 4
    nbars = (nbeats - first) // 4
    if nbars < 2:
        raise RuntimeError("Could not find two full bars in this audio.")
    nwin = nbars * 4 // cbeats
    chords, _ = _pick_chords(bch, bbs, first, nwin, cbeats)

    notes: List[Note] = []
    for w, (root, q) in enumerate(chords):
        start = float(w * cbeats)
        tones = sorted(_TEMPLATES[q])
        bass = 40 + (root - 4) % 12                              # E2 .. D#3
        notes.append(Note(start, float(cbeats), bass, 80))
        for iv in tones:
            pitch = 52 + ((root + iv) - 52) % 12                 # chord tones in one octave above
            notes.append(Note(start, float(cbeats), pitch, 80))

    bar_starts = [beat_t[first] + b * 4 * spb for b in range(nbars)]
    energy = _bar_energy(x, sr, env, fps, bar_starts, 4 * spb)

    data = MidiData(notes, bpm_found, (4, 4), 480)
    data.energy = energy
    data.level_db = _bar_levels(x, sr, bar_starts, 4 * spb)
    info = AudioInfo(bpm_found, bpm is None, float(beat_t[first]), dur, nbars)
    return data, info
