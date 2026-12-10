"""The 'virtual guitarist': rebuild or humanize a MIDI part so it plays like a real guitar."""
from __future__ import annotations

import math
import random
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .chords import ChordSpan, detect_progression
from .midi_io import MidiData, Note
from .styles import Style, get_style
from .voicings import TUNING, chord_name, voicing

LOW, HIGH = 40, 88  # E2 .. E6, playable guitar range


@dataclass
class Options:
    style: str = "acoustic_strum"
    mode: str = "rebuild"                 # "rebuild" (chords + pattern) or "humanize" (keep notes)
    chord_beats: float = 4.0              # chord detection window: 4 = one chord per bar
    strum_ms: Optional[float] = None      # None = use the style's default
    timing_ms: Optional[float] = None
    vel_var: Optional[float] = None
    swing: Optional[float] = None         # 0.0 .. 0.5
    prefer_open: bool = True
    bpm: Optional[float] = None           # output tempo (audio input: used to re-time the notes)
    seed: Optional[int] = 1
    follow_energy: bool = True            # rebuild: quieter/sparser where the source is, fuller in loud parts
    audio_nudge: int = 0                  # audio input: move the detected bar start forward by 0-3 beats
    genre_chords: bool = True             # rebuild: use the style's chord colours (jazz maj7, blues 7th ...)
    extended_chords: bool = False         # rebuild: allow sus2 / sus4 / add9 chords (off = plain chords only)
    variation: float = 0.5                # rebuild: 0..1 fills, anticipated chord changes, dropped ghost strums
    keyswitches: Dict[str, int] = field(default_factory=dict)


@dataclass
class Result:
    notes: List[Note]
    chords: List[ChordSpan]
    tempo_bpm: float
    time_sig: Tuple[int, int]
    keyswitch_notes: List[Note] = field(default_factory=list)

    def all_notes(self) -> List[Note]:
        return self.notes + self.keyswitch_notes


def ms_to_beats(ms: float, bpm: float) -> float:
    return ms / 1000.0 * bpm / 60.0


def fix_overlaps(notes: List[Note], gap: float = 0.01) -> None:
    """Same pitch must never overlap, or the second note-off cuts the next note short.

    Two hits of the same string at (almost) the same moment collapse into the louder one.
    """
    by_pitch: Dict[int, List[Note]] = {}
    for n in notes:
        by_pitch.setdefault(n.pitch, []).append(n)
    for lst in by_pitch.values():
        lst.sort(key=lambda n: n.start)
        keep = [lst[0]]
        for b in lst[1:]:
            a = keep[-1]
            if b.start - a.start < 0.03:
                if b.vel > a.vel:
                    keep[-1] = b
                    a.dur = 0.0
                else:
                    b.dur = 0.0
                continue
            if a.start + a.dur > b.start - gap:
                a.dur = max(b.start - gap - a.start, 0.02)
            keep.append(b)
    notes[:] = [n for n in notes if n.dur > 0]


def _fold(pitch: int) -> int:
    while pitch < LOW:
        pitch += 12
    while pitch > HIGH:
        pitch -= 12
    return pitch


def _clamp_vel(v: float) -> int:
    return max(1, min(127, int(round(v))))


def _params(opts: Options, style: Style):
    return (
        style.strum_ms if opts.strum_ms is None else opts.strum_ms,
        style.timing_ms if opts.timing_ms is None else opts.timing_ms,
        style.vel_var if opts.vel_var is None else opts.vel_var,
        style.swing if opts.swing is None else opts.swing,
    )


def _articulation(kind: str) -> str:
    return {"D": "strum_down", "Q": "strum_down", "U": "strum_up", "M": "mute"}.get(kind, "pick")


# --------------------------------------------------------------------------- rebuild
def bar_energy(notes: List[Note], total_beats: float, bpb: float) -> List[float]:
    """Per-bar loudness/density of the source, 0 (quietest bar) .. 1 (busiest bar).

    A song that is the same all the way through returns a flat 0.7, so nothing gets thinned out.
    """
    nbars = max(1, int(round(total_beats / bpb)))
    raw = [0.0] * nbars
    for n in notes:
        raw[min(int(n.start // bpb), nbars - 1)] += n.vel / 127.0
    smooth = []
    for i in range(nbars):
        win = raw[max(0, i - 1): i + 2]
        smooth.append(sum(win) / len(win))
    lo, hi = min(smooth), max(smooth)
    if hi <= 0 or (hi - lo) < 0.25 * hi:
        return [0.7] * nbars
    return [(v - lo) / (hi - lo) for v in smooth]


def _thin(pattern, energy: float):
    """Quiet bars keep only the strong hits of the pattern (always at least three)."""
    top = max(v for _, _, v in pattern)
    thr = top * (0.80 - 0.25 * min(energy / 0.6, 1.0)) if energy < 0.6 else 0.0
    kept = [h for h in pattern if h[2] >= thr]
    if len(kept) < 3 and len(pattern) >= 3:
        kept = sorted(sorted(pattern, key=lambda h: -h[2])[:3], key=lambda h: h[0])
    return kept


def rebuild(data: MidiData, opts: Options) -> Result:
    style = get_style(opts.style)
    rng = random.Random(opts.seed)
    strum_ms, timing_ms, vel_var, swing = _params(opts, style)
    bpm = opts.bpm or data.tempo_bpm
    bpb = data.beats_per_bar
    var = max(0.0, min(1.0, opts.variation))

    if not data.notes:
        return Result([], [], bpm, data.time_sig)

    end_beat = max(n.start + n.dur for n in data.notes)
    total = math.ceil(end_beat / bpb - 1e-6) * bpb
    chords = detect_progression(data.notes, total, opts.chord_beats, extended=opts.extended_chords)
    if opts.genre_chords and style.quality_map:      # genre colour: jazz/lofi maj7, blues dominant 7th ...
        for sp in chords:
            if sp.root is not None and sp.quality in style.quality_map:
                sp.quality = style.quality_map[sp.quality]

    key = int(round(bpb))
    if key not in style.patterns:
        key = 4
    pattern, steps = style.patterns[key], style.steps_per_bar[key]
    step_len = bpb / steps
    top_vel = max(v for _, _, v in pattern)
    has_strums = any(k in ("D", "U") for _, k, _ in pattern)
    if not opts.follow_energy:
        energy = None
    elif data.energy:          # measured from the audio itself
        nb = int(round(total / bpb))
        energy = (list(data.energy) + [data.energy[-1]] * nb)[:nb]
    else:
        energy = bar_energy(data.notes, total, bpb)

    # real loudness of each bar of the audio (dB): sets velocity directly, and keeps breaks silent
    bar_gain = None
    if opts.follow_energy and data.level_db:
        nb_ = int(round(total / bpb))
        lv = (list(data.level_db) + [data.level_db[-1]] * nb_)[:nb_]
        ref = sorted(lv)[int(0.9 * (len(lv) - 1))]      # 90th percentile = 'full' loudness
        bar_gain = [float(min(1.1, max(0.28, 10 ** ((v - ref) / 40.0)))) if v - ref > -30 else 0.0 for v in lv]

    def span_at(t: float) -> Optional[ChordSpan]:
        for s in chords:
            if s.start - 1e-6 <= t < s.end - 1e-6:
                return s
        return chords[-1] if chords else None

    # 1. build the event list (time, kind, velocity, swing_offset), bar by bar
    events: List[Tuple[float, str, int, float]] = []
    nbars = int(round(total / bpb))
    for bi in range(nbars):
        bar = bi * bpb
        bar_end = bar + bpb
        e = energy[bi] if energy else 0.7
        # strums get sparser in quiet bars; picked patterns keep every note and just play softer
        hits = _thin(pattern, e) if (energy and has_strums) else pattern
        vscale = (0.85 + 0.2 * e) if energy else 1.0
        if bar_gain is not None:
            if bar_gain[bi] == 0.0:
                continue                      # the audio is (almost) silent here: play nothing
            vscale = bar_gain[bi]
        jump = energy is not None and bi > 0 and e - energy[bi - 1] > 0.3   # section gets louder
        bar_events = []
        for step, kind, vel in hits:
            t = bar + step * step_len
            if t >= total - 1e-6:
                continue
            if step != 0 and vel < 0.8 * top_vel and rng.random() < 0.10 * var:
                continue                      # ghost strum: the hand moves, strings are missed
            v = vel * vscale
            if step == 0 and bi % 4 == 0:
                v *= 1.06                     # phrase starts a little harder
            if step == 0 and jump:
                v += 8
            sw = swing * step_len if step % 2 == 1 else 0.0
            bar_events.append((t, kind, v, sw))
        if has_strums and bpb >= 3 and bi % 4 == 3 and e >= 0.3 and rng.random() < 0.5 * var:
            bar_events = [ev for ev in bar_events if ev[0] + ev[3] < bar_end - 1.0 - 0.2]   # end-of-phrase fill
            bar_events += [(bar_end - 1.0, "D", 90 * vscale, 0.0),
                           (bar_end - 0.5, "D", 80 * vscale, 0.0),
                           (bar_end - 0.25, "U", 66 * vscale, 0.0)]
        events.extend(bar_events)
    # make sure every chord change is actually played
    prev = None
    for s in chords:
        cur = (s.root, s.quality)
        if prev is not None and cur != prev and s.root is not None:
            if not any(abs(e[0] - s.start) < 0.01 for e in events):
                gain = 1.0
                if bar_gain is not None:        # follow the audio's loudness here too (0 = silent bar)
                    gain = bar_gain[min(int(s.start // bpb), len(bar_gain) - 1)]
                elif energy:
                    gain = 0.85 + 0.2 * energy[min(int(s.start // bpb), len(energy) - 1)]
                if gain > 0.0:
                    events.append((s.start, "p0" if style.sustain_beats > 0 else "D", 90 * gain, 0.0))
        prev = cur
    events.sort(key=lambda e: e[0])

    # 2. turn events into notes
    notes: List[Note] = []
    ks_notes: List[Note] = []
    last_art = None
    strum_times = [e[0] for e in events if e[1] in ("D", "U", "M", "Q")]

    for i, (t, kind, vel, sw) in enumerate(events):
        span = span_at(t)
        if span is None or span.root is None:
            continue
        use = span
        if var > 0 and kind in ("D", "U") and span.end - t <= 0.76:
            # a real player often lands the next chord on the last upstroke before the change
            nxt_t = events[i + 1][0] if i + 1 < len(events) else span.end
            nxt = span_at(span.end + 1e-3)
            if (nxt_t >= span.end - 1e-6 and nxt is not span and nxt.root is not None
                    and (nxt.root, nxt.quality) != (span.root, span.quality)
                    and rng.random() < 0.6 * var):
                use = nxt
        # (string, fret, pitch) for each played string, bass to treble
        pitches = [(si, f, TUNING[si] + f)
                   for si, f in enumerate(voicing(use.root, use.quality, opts.prefer_open)) if f >= 0]
        jitter = ms_to_beats(rng.uniform(-timing_ms, timing_ms) + style.lay_back_ms, bpm)
        t0 = max(0.0, t + sw + jitter)
        # harder strums sweep across the strings a little faster
        spread = ms_to_beats(strum_ms * (1.3 - 0.6 * min(vel, 127) / 127.0), bpm)

        if kind == "D":
            order = [(p, i2 * spread, 1.04 - 0.035 * i2) for i2, p in enumerate(pitches)]
        elif kind == "U":
            top = pitches[-style.up_strings:][::-1]
            order = [(p, j * spread * 0.8, 1.0 - 0.03 * j) for j, p in enumerate(top)]
        elif kind == "Q":
            order = [(p, i2 * spread * 0.6, 1.0 - 0.02 * i2) for i2, p in enumerate(pitches[-4:])]
        elif kind == "M":
            order = [(p, i2 * spread * 0.5, 1.0) for i2, p in enumerate(pitches)]
        else:  # single string
            idx = int(kind[1:])
            idx = max(-len(pitches), min(len(pitches) - 1, idx))
            order = [(pitches[idx], 0.0, 1.0)]

        art = _articulation(kind)
        if art in opts.keyswitches and art != last_art:
            ks_notes.append(Note(max(0.0, t0 - 0.03), 0.02, opts.keyswitches[art], 100))
        last_art = art

        later = [s for s in strum_times if s > t + 1e-6]
        next_strum = later[0] if later else use.end
        for (string, fret, pitch), delay, vscale_s in order:
            ns = t0 + delay
            v = _clamp_vel((vel + rng.gauss(0, vel_var)) * vscale_s)
            if kind == "M":
                dur = 0.12
            elif kind[0] != "p" and style.short_beats > 0:
                dur = max(min(style.short_beats, use.end - ns), 0.06)       # chops
            elif style.sustain_beats > 0:
                dur = max(min(style.sustain_beats, use.end - ns), 0.1)
            elif style.ring_beats > 0:
                # strings keep ringing until the chord changes (fix_overlaps trims re-struck strings)
                dur = max(min(style.ring_beats, use.end - ns), 0.1)
            else:
                dur = max(min(next_strum, use.end) - ns + 0.02, 0.08)
            notes.append(Note(ns, dur, pitch, v, string, fret))

    fix_overlaps(notes)
    return Result(notes, chords, bpm, data.time_sig, ks_notes)


# --------------------------------------------------------------------------- humanize
def humanize(data: MidiData, opts: Options) -> Result:
    style = get_style(opts.style)
    rng = random.Random(opts.seed)
    strum_ms, timing_ms, vel_var, _ = _params(opts, style)
    strum_ms = strum_ms or 10.0
    bpm = opts.bpm or data.tempo_bpm
    bpb = data.beats_per_bar
    spread = ms_to_beats(strum_ms, bpm)

    src = sorted(deepcopy(data.notes), key=lambda n: (n.start, n.pitch))
    groups: List[List[Note]] = []
    for n in src:
        if groups and n.start - groups[-1][0].start <= 0.04:
            groups[-1].append(n)
        else:
            groups.append([n])

    out: List[Note] = []
    for gi, g in enumerate(groups):
        g.sort(key=lambda n: n.pitch)
        pos = g[0].start % 1.0
        on_beat = pos < 0.1 or pos > 0.9
        if len(g) > 1 and not on_beat:
            g = g[::-1]  # up-strum: high to low
        shift = ms_to_beats(rng.uniform(-timing_ms, timing_ms), bpm)
        bar_pos = g[0].start % bpb
        accent = 8 if bar_pos < 0.1 else (3 if on_beat else -4)
        for k, n in enumerate(g):
            n.start = max(0.0, n.start + shift + (k * spread if len(g) > 1 else 0.0))
            n.vel = _clamp_vel(n.vel + accent + rng.gauss(0, vel_var))
            n.pitch = _fold(n.pitch)
        if len(g) == 1 and gi + 1 < len(groups):  # legato for single-note lines
            gap = groups[gi + 1][0].start - (g[0].start + g[0].dur)
            if 0 <= gap < 0.15:
                g[0].dur += gap + 0.03
        out.extend(g)

    fix_overlaps(out)
    return Result(out, [], bpm, data.time_sig)


def process(data: MidiData, opts: Options) -> Result:
    if opts.mode == "humanize":
        return humanize(data, opts)
    if opts.mode == "rebuild":
        return rebuild(data, opts)
    raise ValueError("mode must be 'rebuild' or 'humanize'")


def progression_text(chords: List[ChordSpan]) -> str:
    names = [chord_name(c.root, c.quality) if c.root is not None else "-" for c in chords]
    return " | ".join(names)
