"""Simple chord detection: pitch-class template matching per window."""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from .midi_io import Note
from .voicings import BASIC_QUALITIES, CHORD_TONES, COMPLEXITY_PENALTY


@dataclass
class ChordSpan:
    start: float          # beats
    end: float            # beats
    root: Optional[int]   # pitch class, None = no chord (rest)
    quality: Optional[str]


def _score(weights: List[float], root: int, quality: str, bass_pc: Optional[int]) -> float:
    tones = {(root + t) % 12 for t in CHORD_TONES[quality]}
    total = sum(weights) or 1.0
    inside = sum(weights[pc] for pc in tones)
    outside = total - inside
    missing = sum(1 for pc in tones if weights[pc] == 0)
    score = (inside - 0.7 * outside) / total
    score += 0.3 * weights[root] / total
    score -= 0.15 * missing
    score -= COMPLEXITY_PENALTY.get(quality, 0.0)
    if bass_pc is not None and bass_pc == root:
        score += 0.15
    return score


def detect_chord(notes: List[Note], start: float, end: float, qualities=None):
    """Best (root, quality) for notes sounding in [start, end), or None.

    qualities: which chord types may be chosen (default: all, including sus2/sus4/add9)."""
    weights = [0.0] * 12
    lowest = None
    for n in notes:
        overlap = min(n.start + n.dur, end) - max(n.start, start)
        if overlap <= 0:
            continue
        w = overlap * (n.vel / 127.0)
        if n.pitch < 52:
            w *= 1.5  # bass notes define the chord
        weights[n.pitch % 12] += w
        if lowest is None or n.pitch < lowest:
            lowest = n.pitch
    if sum(weights) == 0:
        return None
    bass_pc = lowest % 12 if lowest is not None else None
    best, best_score = None, -1e9
    for root in range(12):
        for quality in (qualities or CHORD_TONES):
            s = _score(weights, root, quality, bass_pc)
            if s > best_score:
                best, best_score = (root, quality), s
    return best


def detect_progression(notes: List[Note], total_beats: float, window: float = 4.0,
                       extended: bool = True) -> List[ChordSpan]:
    spans: List[ChordSpan] = []
    t = 0.0
    prev = None
    while t < total_beats - 1e-6:
        end = min(t + window, total_beats)
        found = detect_chord(notes, t, end, None if extended else BASIC_QUALITIES) or prev  # silence -> hold previous chord
        spans.append(ChordSpan(t, end, found[0] if found else None, found[1] if found else None))
        prev = found
        t = end
    return spans
