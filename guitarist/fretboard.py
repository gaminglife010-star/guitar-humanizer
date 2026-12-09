"""Where do the notes sit on the neck? Used by the tab and fretboard views.

Notes made by the 'rebuild' mode already know their string and fret (real chord shapes).
Notes from 'humanize' mode only have a pitch, so assign_strings() picks playable positions.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from .midi_io import Note
from .voicings import NOTE_NAMES, TUNING

MAX_FRET = 22
STRING_NAMES = ["E", "A", "D", "G", "B", "e"]   # low to high


def positions(pitch: int) -> List[Tuple[int, int]]:
    """Every (string, fret) that can play this pitch."""
    return [(s, pitch - TUNING[s]) for s in range(6) if 0 <= pitch - TUNING[s] <= MAX_FRET]


def note_name(pitch: int) -> str:
    return NOTE_NAMES[pitch % 12]


def _group(notes: List[Note], window: float = 0.05) -> List[List[Note]]:
    groups: List[List[Note]] = []
    for n in sorted(notes, key=lambda n: (n.start, n.pitch)):
        if groups and n.start - groups[-1][0].start <= window:
            groups[-1].append(n)
        else:
            groups.append([n])
    return groups


def _best_for_group(group: List[Note], ref: float) -> Optional[List[Tuple[int, int]]]:
    """Choose distinct strings for the notes of one chord/onset with a compact hand shape."""
    opts = []
    for n in group:
        o = sorted(positions(n.pitch), key=lambda sf: abs(sf[1] - ref))[:3]
        if not o:
            return None
        opts.append(o)
    best, best_cost = None, 1e9

    def walk(i, used, chosen):
        nonlocal best, best_cost
        if i == len(opts):
            fr = [f for _, f in chosen if f > 0]
            span = (max(fr) - min(fr)) if fr else 0
            avg = sum(f for _, f in chosen) / len(chosen)
            cost = span * 2.0 + abs(avg - ref) * 0.3 + avg * 0.05
            if cost < best_cost:
                best, best_cost = list(chosen), cost
            return
        for s, f in opts[i]:
            if s in used:
                continue
            chosen.append((s, f))
            used.add(s)
            walk(i + 1, used, chosen)
            used.discard(s)
            chosen.pop()

    walk(0, set(), [])
    return best


def assign_strings(notes: List[Note]) -> None:
    """Fill in string/fret on notes that do not have them yet (in place)."""
    todo = [n for n in notes if n.string < 0]
    ref = 3.0
    for group in _group(todo):
        group = group[:6] if len(group) > 6 else group
        pick = _best_for_group(group, ref)
        if pick is None:      # out of range, or more notes than strings: fall back one by one
            for n in group:
                opts = positions(n.pitch)
                if opts:
                    n.string, n.fret = min(opts, key=lambda sf: abs(sf[1] - ref))
            continue
        for n, (s, f) in zip(group, pick):
            n.string, n.fret = s, f
        frets = [f for _, f in pick if f > 0]
        if frets:
            ref = 0.5 * ref + 0.5 * (sum(frets) / len(frets))
    # anything still unassigned (a 7th+ note in one group): nearest free-ish position
    for n in todo:
        if n.string < 0:
            opts = positions(n.pitch)
            if opts:
                n.string, n.fret = min(opts, key=lambda sf: abs(sf[1] - ref))
