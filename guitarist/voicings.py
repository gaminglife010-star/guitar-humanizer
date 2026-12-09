"""Real guitar chord shapes in standard tuning (low E to high e)."""
from __future__ import annotations

from typing import Dict, List, Tuple

TUNING = [40, 45, 50, 55, 59, 64]  # E2 A2 D3 G3 B3 E4
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
QUALITY_SUFFIX = {"maj": "", "min": "m", "7": "7", "maj7": "maj7", "min7": "m7",
                  "sus2": "sus2", "sus4": "sus4", "add9": "add9"}

# -1 = muted string
OPEN_SHAPES: Dict[Tuple[int, str], List[int]] = {
    (0, "maj"): [-1, 3, 2, 0, 1, 0],
    (2, "maj"): [-1, -1, 0, 2, 3, 2],
    (4, "maj"): [0, 2, 2, 1, 0, 0],
    (7, "maj"): [3, 2, 0, 0, 0, 3],
    (9, "maj"): [-1, 0, 2, 2, 2, 0],
    (9, "min"): [-1, 0, 2, 2, 1, 0],
    (4, "min"): [0, 2, 2, 0, 0, 0],
    (2, "min"): [-1, -1, 0, 2, 3, 1],
    (0, "maj7"): [-1, 3, 2, 0, 0, 0],
    (2, "maj7"): [-1, -1, 0, 2, 2, 2],
    (5, "maj7"): [-1, -1, 3, 2, 1, 0],
    (7, "maj7"): [3, 2, 0, 0, 0, 2],
    (9, "maj7"): [-1, 0, 2, 1, 2, 0],
    (4, "min7"): [0, 2, 0, 0, 0, 0],
    (9, "min7"): [-1, 0, 2, 0, 1, 0],
    (2, "min7"): [-1, -1, 0, 2, 1, 1],
    (4, "7"): [0, 2, 0, 1, 0, 0],
    (9, "7"): [-1, 0, 2, 0, 2, 0],
    (2, "7"): [-1, -1, 0, 2, 1, 2],
    (7, "7"): [3, 2, 0, 0, 0, 1],
    (0, "7"): [-1, 3, 2, 3, 1, 0],
    (11, "7"): [-1, 2, 1, 2, 0, 2],
    (2, "sus2"): [-1, -1, 0, 2, 3, 0],
    (2, "sus4"): [-1, -1, 0, 2, 3, 3],
    (4, "sus4"): [0, 2, 2, 2, 0, 0],
    (0, "add9"): [-1, 3, 2, 0, 3, 0],
}

# Movable barre shapes: root on string 6 (E-shape) or string 5 (A-shape)
E_SHAPES = {
    "maj": [0, 2, 2, 1, 0, 0], "min": [0, 2, 2, 0, 0, 0], "7": [0, 2, 0, 1, 0, 0],
    "maj7": [0, 2, 1, 1, 0, 0], "min7": [0, 2, 0, 0, 0, 0],
    "sus2": [0, 2, 4, 4, 0, 0], "sus4": [0, 2, 2, 2, 0, 0], "add9": [0, 2, 4, 1, 0, 0],
}
A_SHAPES = {
    "maj": [-1, 0, 2, 2, 2, 0], "min": [-1, 0, 2, 2, 1, 0], "7": [-1, 0, 2, 0, 2, 0],
    "maj7": [-1, 0, 2, 1, 2, 0], "min7": [-1, 0, 2, 0, 1, 0],
    "sus2": [-1, 0, 2, 2, 0, 0], "sus4": [-1, 0, 2, 2, 3, 0], "add9": [-1, 0, 2, 4, 2, 0],
}

CHORD_TONES = {
    "maj": (0, 4, 7), "min": (0, 3, 7), "7": (0, 4, 7, 10),
    "maj7": (0, 4, 7, 11), "min7": (0, 3, 7, 10),
    "sus2": (0, 2, 7), "sus4": (0, 5, 7), "add9": (0, 2, 4, 7),
}

BASIC_QUALITIES = ("maj", "min", "7", "maj7", "min7")

# Extra cost when picking a colourful chord, so a passing melody note
# does not turn every plain triad into a sus/add9 chord.
COMPLEXITY_PENALTY = {"sus2": 0.15, "sus4": 0.15, "add9": 0.20}


def chord_name(root_pc: int, quality: str) -> str:
    return NOTE_NAMES[root_pc % 12] + QUALITY_SUFFIX[quality]


def voicing(root_pc: int, quality: str, prefer_open: bool = True) -> List[int]:
    """Return 6 fret numbers (-1 = muted) for the chord."""
    root_pc %= 12
    if prefer_open and (root_pc, quality) in OPEN_SHAPES:
        return list(OPEN_SHAPES[(root_pc, quality)])

    e_fret = (root_pc - 4) % 12
    a_fret = (root_pc - 9) % 12
    # lowest fret wins; ties go to the E shape (fuller bass)
    if e_fret <= a_fret:
        base, fret = E_SHAPES[quality], e_fret
    else:
        base, fret = A_SHAPES[quality], a_fret
    return [f + fret if f >= 0 else -1 for f in base]


def to_midi(frets: List[int]) -> List[int]:
    """MIDI pitches of the played strings, bass to treble."""
    return [TUNING[i] + f for i, f in enumerate(frets) if f >= 0]
