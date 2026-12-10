"""One call that does everything: audio/MIDI in, guitar MIDI out."""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, replace
from typing import List, Optional

from .audio import audio_to_midi, estimate_bpm, is_audio
from .audio_lite import AudioInfo, analyze_audio
from .engine import Options, Result, process
from .midi_io import MidiData, Note, read_midi, write_midi


@dataclass
class RunInfo:
    result: Result
    source: MidiData
    output_path: str
    bpm_estimated: bool = False
    audio_info: Optional[AudioInfo] = None
    lead_beats: float = 0.0        # audio input: the first bar starts this many beats into the audio


def default_output_path(input_path: str) -> str:
    base, _ = os.path.splitext(input_path)
    return base + "_guitar.mid"


def notes_for_file(info: RunInfo) -> List[Note]:
    """The notes as written to the MIDI file. For audio input they are moved later by the length of the
    lead-in, so the clip lines up with the audio when both start at 0:00 in your DAW."""
    notes = info.result.all_notes()
    if info.lead_beats > 0.005:
        notes = [replace(n, start=n.start + info.lead_beats) for n in notes]
    return notes


def save_midi(path: str, info: RunInfo) -> None:
    res = info.result
    write_midi(path, notes_for_file(info), res.tempo_bpm, res.time_sig, info.source.ticks_per_beat)


def run(input_path: str, output_path: Optional[str], opts: Options) -> RunInfo:
    output_path = output_path or default_output_path(input_path)
    estimated = False
    audio_info = None
    lead = 0.0

    if is_audio(input_path) and opts.mode == "humanize":
        # note-by-note transcription (needs the optional Basic Pitch package, source install only)
        tmp = os.path.join(tempfile.gettempdir(), "guitarist_audio_tmp.mid")
        audio_to_midi(input_path, tmp)
        source = read_midi(tmp)              # times are seconds against a 120 BPM grid
        bpm = opts.bpm
        if not bpm:
            bpm, estimated = estimate_bpm(source), True
        source.retime(bpm)
        opts = Options(**{**opts.__dict__, "bpm": bpm})
    elif is_audio(input_path):
        source, audio_info = analyze_audio(input_path, bpm=opts.bpm, chord_beats=opts.chord_beats,
                                           nudge=opts.audio_nudge)
        estimated = audio_info.bpm_estimated
        opts = Options(**{**opts.__dict__, "bpm": audio_info.bpm})
        lead = max(0.0, audio_info.first_bar_sec) * audio_info.bpm / 60.0
    else:
        source = read_midi(input_path)

    result = process(source, opts)
    info = RunInfo(result, source, output_path, estimated, audio_info, lead)
    save_midi(output_path, info)
    return info
