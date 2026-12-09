"""Playing styles. A pattern is a list of (step, kind, velocity) per bar.

kinds:  D = down strum, U = up strum (top strings), M = muted chop,
        p<n> = single string: p0 bass, p1 next up, p-1 top string, p-2 next down.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple

Pattern = List[Tuple[int, str, int]]


@dataclass
class Style:
    name: str
    description: str
    steps_per_bar: Dict[int, int]       # beats-per-bar -> grid steps
    patterns: Dict[int, Pattern]        # beats-per-bar -> pattern
    strum_ms: float = 12.0              # string-to-string delay, down strum
    up_strings: int = 4                 # strings hit on an up strum
    sustain_beats: float = 0.0          # 0 = ring until next strum; >0 = let ring this long
    timing_ms: float = 8.0
    vel_var: float = 7.0
    swing: float = 0.0
    ring_beats: float = 0.0             # strums: let strings ring up to this long (until the chord
                                        # changes or the same string is hit again). 0 = cut at next strum


STYLES: Dict[str, Style] = {
    "acoustic_strum": Style(
        "acoustic_strum", "Classic folk/pop strum: D - D U - U D U",
        steps_per_bar={4: 8, 3: 6},
        patterns={
            4: [(0, "D", 100), (2, "D", 84), (3, "U", 64), (5, "U", 68), (6, "D", 88), (7, "U", 62)],
            3: [(0, "D", 100), (2, "D", 80), (3, "U", 62), (4, "D", 84), (5, "U", 60)],
        },
        strum_ms=12, timing_ms=8, vel_var=7, ring_beats=4.0,
    ),
    "fingerpicking": Style(
        "fingerpicking", "Gentle picked arpeggio, strings ring together",
        steps_per_bar={4: 8, 3: 6},
        patterns={
            4: [(0, "p0", 92), (1, "p-1", 62), (2, "p-2", 70), (3, "p-1", 60),
                (4, "p1", 80), (5, "p-1", 60), (6, "p-2", 68), (7, "p-1", 58)],
            3: [(0, "p0", 92), (1, "p-1", 62), (2, "p-2", 68),
                (3, "p1", 78), (4, "p-2", 66), (5, "p-1", 60)],
        },
        strum_ms=0, sustain_beats=3.0, timing_ms=10, vel_var=8,
    ),
    "uplifting_pop": Style(
        "uplifting_pop", "Bright, driving 16th-feel strum for uplifting pop",
        steps_per_bar={4: 16},
        patterns={
            4: [(0, "D", 104), (3, "U", 60), (4, "D", 86), (6, "U", 70), (8, "D", 98),
                (10, "D", 80), (11, "U", 62), (14, "U", 72), (15, "D", 66)],
        },
        strum_ms=9, up_strings=4, timing_ms=6, vel_var=6, ring_beats=1.5,
    ),
    "arpeggio_roll": Style(
        "arpeggio_roll", "Rolling arpeggio up and back down the strings, every note rings",
        steps_per_bar={4: 8, 3: 6},
        patterns={
            4: [(0, "p0", 92), (1, "p1", 60), (2, "p2", 64), (3, "p3", 68),
                (4, "p-1", 78), (5, "p3", 66), (6, "p2", 62), (7, "p1", 58)],
            3: [(0, "p0", 92), (1, "p2", 62), (2, "p3", 66), (3, "p-1", 76), (4, "p3", 64), (5, "p2", 60)],
        },
        strum_ms=0, sustain_beats=4.0, timing_ms=9, vel_var=7,
    ),
    "travis_pick": Style(
        "travis_pick", "Thumb alternates bass strings while fingers pick the top: folk fingerstyle",
        steps_per_bar={4: 8, 3: 6},
        patterns={
            4: [(0, "p0", 94), (1, "p-2", 62), (2, "p1", 78), (3, "p-1", 66),
                (4, "p0", 88), (5, "p-2", 60), (6, "p1", 76), (7, "p-1", 64)],
            3: [(0, "p0", 94), (1, "p-2", 62), (2, "p-1", 66), (3, "p1", 80), (4, "p-2", 62), (5, "p-1", 64)],
        },
        strum_ms=0, sustain_beats=3.0, timing_ms=9, vel_var=7,
    ),
    "ballad": Style(
        "ballad", "Slow, soft strum that lets the chord ring: D - D - - U",
        steps_per_bar={4: 8, 3: 6},
        patterns={
            4: [(0, "D", 92), (3, "U", 56), (4, "D", 78), (7, "U", 58)],
            3: [(0, "D", 92), (3, "U", 56), (4, "D", 74)],
        },
        strum_ms=22, up_strings=3, timing_ms=10, vel_var=6, ring_beats=4.0,
    ),
}


def get_style(name: str) -> Style:
    if name not in STYLES:
        raise ValueError(f"Unknown style '{name}'. Choose from: {', '.join(STYLES)}")
    return STYLES[name]
