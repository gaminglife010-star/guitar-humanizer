"""Optional audio -> MIDI step using Spotify's Basic Pitch (pip install basic-pitch)."""
from __future__ import annotations

import math
import os
import sys
from typing import List

from .midi_io import MidiData

AUDIO_EXTS = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac"}


def is_audio(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in AUDIO_EXTS


def audio_to_midi(audio_path: str, out_midi_path: str) -> str:
    try:
        from basic_pitch.inference import predict
    except ImportError as exc:
        if getattr(sys, "frozen", False):  # running as the Windows .exe
            raise RuntimeError(
                "The .exe version works with MIDI files only.\n"
                "Convert your audio to MIDI first (for example in your DAW), then open the .mid here.\n"
                "Audio import is available when you run the app from source with basic-pitch installed."
            ) from exc
        raise RuntimeError(
            "Audio import needs Basic Pitch. Install it with:\n"
            "    pip install basic-pitch\n"
            "Or convert your audio to MIDI in another tool and import the .mid file."
        ) from exc
    _, midi, _ = predict(audio_path, minimum_frequency=70.0, maximum_frequency=1400.0)
    midi.write(out_midi_path)
    return out_midi_path


def estimate_bpm(data: MidiData, lo: float = 70.0, hi: float = 160.0) -> float:
    """Rough tempo guess from note onsets (data times are seconds at its own tempo)."""
    if len(data.notes) < 4:
        return 100.0
    secs = [n.start * 60.0 / data.tempo_bpm for n in data.notes]
    weights = [n.vel for n in data.notes]
    best_bpm, best = 100.0, -1e9
    bpm = lo
    while bpm <= hi:
        grid = 60.0 / bpm / 2.0  # eighth-note grid
        score = sum(w * math.cos(2 * math.pi * t / grid) for t, w in zip(secs, weights)) / sum(weights)
        score -= 0.0005 * abs(bpm - 100.0)  # gentle bias away from half/double-time guesses
        if score > best:
            best_bpm, best = bpm, score
        bpm += 0.5
    return best_bpm
