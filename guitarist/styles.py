"""Playing styles. A pattern is a list of (step, kind, velocity) per bar.

kinds:  D = down strum, U = up strum (top strings), M = muted chop,
        Q = short down-strum on the four highest strings (jazz / bossa stab),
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
    short_beats: float = 0.0            # chops: strum notes last this long (reggae, funk, jazz comping)
    lay_back_ms: float = 0.0            # play behind the beat by this much (hip-hop, lo-fi, soul)
    quality_map: Dict[str, str] = field(default_factory=dict)   # genre chord colours, e.g. maj -> maj7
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

    # ------------------------------------------------------------------ genres
    "blues_shuffle": Style(
        "blues_shuffle", "Blues: swung shuffle strum, dominant 7th chords",
        steps_per_bar={4: 8},
        patterns={4: [(0, "D", 98), (1, "U", 56), (2, "D", 84), (3, "U", 56),
                      (4, "D", 92), (5, "U", 56), (6, "D", 84), (7, "U", 58)]},
        strum_ms=8, up_strings=3, timing_ms=6, vel_var=7, swing=0.33, lay_back_ms=5,
        quality_map={"maj": "7", "min": "min7"},
    ),
    "soul": Style(
        "soul", "Soul / R&B: 16th chicken-scratch chops with soft 7th chords",
        steps_per_bar={4: 16},
        patterns={4: [(0, "D", 96), (3, "U", 58), (4, "M", 66), (6, "U", 62), (8, "D", 90),
                      (10, "M", 52), (11, "U", 60), (12, "M", 68), (14, "U", 64)]},
        strum_ms=8, up_strings=3, timing_ms=7, vel_var=7, swing=0.12, lay_back_ms=8,
        short_beats=0.3, quality_map={"maj": "maj7", "min": "min7"},
    ),
    "hiphop": Style(
        "hiphop", "Hip-hop / boom-bap: sparse, laid-back minor-7th chords that ring",
        steps_per_bar={4: 8},
        patterns={4: [(0, "D", 92), (3, "U", 52), (5, "D", 74), (7, "U", 48)]},
        strum_ms=20, up_strings=3, timing_ms=12, vel_var=8, swing=0.18, lay_back_ms=18,
        ring_beats=4.0, quality_map={"maj": "maj7", "min": "min7"},
    ),
    "lofi": Style(
        "lofi", "Lo-fi chill: soft swung arpeggio, jazzy 7th chords, a little behind the beat",
        steps_per_bar={4: 8},
        patterns={4: [(0, "p0", 86), (1, "p2", 52), (2, "p-2", 58), (3, "p-1", 64),
                      (4, "p1", 74), (5, "p-2", 52), (6, "p-1", 60), (7, "p3", 50)]},
        strum_ms=0, sustain_beats=4.0, timing_ms=12, vel_var=9, swing=0.2, lay_back_ms=14,
        quality_map={"maj": "maj7", "min": "min7"},
    ),
    "jazz": Style(
        "jazz", "Jazz comping: short four-string chords on every beat (Freddie Green)",
        steps_per_bar={4: 8},
        patterns={4: [(0, "Q", 80), (2, "Q", 62), (4, "Q", 72), (6, "Q", 62)]},
        strum_ms=7, timing_ms=6, vel_var=6, swing=0.3, lay_back_ms=6, short_beats=0.55,
        quality_map={"maj": "maj7", "min": "min7"},
    ),
    "classical": Style(
        "classical", "Classic nylon-style arpeggio: bass, then three treble strings, all ringing",
        steps_per_bar={4: 8, 3: 6},
        patterns={
            4: [(0, "p0", 88), (1, "p-3", 56), (2, "p-2", 60), (3, "p-1", 66),
                (4, "p1", 76), (5, "p-3", 56), (6, "p-2", 60), (7, "p-1", 64)],
            3: [(0, "p0", 88), (1, "p-3", 56), (2, "p-2", 60), (3, "p-1", 66), (4, "p-2", 58), (5, "p-3", 54)],
        },
        strum_ms=0, sustain_beats=4.0, timing_ms=8, vel_var=6,
    ),
    "bossa_nova": Style(
        "bossa_nova", "Bossa nova: thumb bass with syncopated four-string chord stabs",
        steps_per_bar={4: 16},
        patterns={4: [(0, "p0", 84), (3, "Q", 62), (6, "Q", 58), (8, "p1", 78),
                      (11, "Q", 62), (14, "Q", 58)]},
        strum_ms=8, timing_ms=7, vel_var=6, swing=0.0, lay_back_ms=4, short_beats=0.4,
        sustain_beats=3.0, quality_map={"maj": "maj7", "min": "min7"},
    ),
    "reggae": Style(
        "reggae", "Reggae skank: short upstroke chops on the off-beats",
        steps_per_bar={4: 8},
        patterns={4: [(1, "U", 78), (3, "U", 78), (5, "U", 78), (7, "U", 78)]},
        strum_ms=5, up_strings=3, timing_ms=6, vel_var=6, lay_back_ms=10, short_beats=0.2,
    ),
    "country": Style(
        "country", "Country boom-chick: bass note, chord strum, 5th, chord strum",
        steps_per_bar={4: 8},
        patterns={4: [(0, "p0", 94), (2, "D", 74), (4, "p1", 88), (6, "D", 74)]},
        strum_ms=9, timing_ms=7, vel_var=6, short_beats=0.7, sustain_beats=3.0,
    ),
    "funk": Style(
        "funk", "Funk: tight 16th chops with muted scratches",
        steps_per_bar={4: 16},
        patterns={4: [(0, "D", 100), (2, "M", 60), (3, "U", 70), (4, "M", 58), (6, "D", 92),
                      (7, "M", 56), (10, "U", 74), (11, "M", 58), (12, "D", 90), (14, "M", 56),
                      (15, "U", 66)]},
        strum_ms=5, up_strings=3, timing_ms=4, vel_var=6, swing=0.1, short_beats=0.22,
        quality_map={"maj": "7", "min": "min7"},
    ),
    "rock": Style(
        "rock", "Rock: driving, accented eighth-note down-strums",
        steps_per_bar={4: 8},
        patterns={4: [(0, "D", 104), (1, "D", 76), (2, "D", 92), (3, "D", 76),
                      (4, "D", 100), (5, "D", 76), (6, "D", 92), (7, "U", 70)]},
        strum_ms=5, up_strings=4, timing_ms=5, vel_var=6, short_beats=0.5,
    ),
}


def get_style(name: str) -> Style:
    if name not in STYLES:
        raise ValueError(f"Unknown style '{name}'. Choose from: {', '.join(STYLES)}")
    return STYLES[name]
