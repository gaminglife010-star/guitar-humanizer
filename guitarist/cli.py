"""Command line: python -m guitarist input.mid --style acoustic_strum"""
from __future__ import annotations

import argparse
import sys

from .engine import Options, progression_text
from .pipeline import run
from .styles import STYLES


def parse_keyswitches(items):
    ks = {}
    for item in items or []:
        name, _, num = item.partition("=")
        if not num.strip().isdigit():
            raise SystemExit(f"Bad keyswitch '{item}'. Use name=note, e.g. strum_down=24")
        ks[name.strip()] = int(num)
    return ks


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="guitarist", description="Make MIDI or audio play like a real guitarist.")
    p.add_argument("input", help="MIDI (.mid) or audio (.wav/.mp3/.flac) file")
    p.add_argument("-o", "--output", help="output .mid (default: <input>_guitar.mid)")
    p.add_argument("--style", default="acoustic_strum", choices=list(STYLES))
    p.add_argument("--mode", default="rebuild", choices=["rebuild", "humanize"])
    p.add_argument("--chord-beats", type=float, default=4.0, help="beats per detected chord (2 or 4)")
    p.add_argument("--bpm", type=float, help="tempo (audio input: set this for best results)")
    p.add_argument("--strum-ms", type=float)
    p.add_argument("--timing-ms", type=float)
    p.add_argument("--vel-var", type=float)
    p.add_argument("--swing", type=float, help="0.0 - 0.5")
    p.add_argument("--no-open-chords", action="store_true", help="always use barre shapes")
    p.add_argument("--variation", type=float, default=0.5,
                   help="0 - 1: fills, anticipated chord changes, dropped ghost strums (rebuild mode)")
    p.add_argument("--audio-nudge", type=int, default=0, choices=[0, 1, 2, 3],
                   help="audio input: move the detected bar start forward by this many beats")
    p.add_argument("--plain-chords", action="store_true",
                   help="ignore the style's chord colours (jazz maj7, blues 7th ...) and keep the detected chords")
    p.add_argument("--extended-chords", action="store_true", help="also detect sus2 / sus4 / add9 chords")
    p.add_argument("--no-follow-energy", action="store_true",
                   help="play every bar at the same intensity instead of following the song's loud/quiet parts")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--keyswitch", action="append", metavar="NAME=NOTE",
                   help="articulation keyswitch: strum_down, strum_up, mute, pick (repeatable)")
    a = p.parse_args(argv)

    opts = Options(style=a.style, mode=a.mode, chord_beats=a.chord_beats, strum_ms=a.strum_ms,
                   timing_ms=a.timing_ms, vel_var=a.vel_var, swing=a.swing,
                   prefer_open=not a.no_open_chords, bpm=a.bpm, seed=a.seed,
                   variation=a.variation, follow_energy=not a.no_follow_energy,
                   extended_chords=a.extended_chords, audio_nudge=a.audio_nudge, genre_chords=not a.plain_chords,
                   keyswitches=parse_keyswitches(a.keyswitch))
    try:
        info = run(a.input, a.output, opts)
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"Saved: {info.output_path}")
    print(f"Tempo: {info.result.tempo_bpm:.1f} BPM{' (estimated)' if info.bpm_estimated else ''}")
    if info.result.chords:
        print("Chords:", progression_text(info.result.chords))
    return 0


if __name__ == "__main__":
    sys.exit(main())
