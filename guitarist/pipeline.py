"""One call that does everything: audio/MIDI in, guitar MIDI out."""
from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from typing import Optional

from .audio import audio_to_midi, estimate_bpm, is_audio
from .engine import Options, Result, process
from .midi_io import MidiData, read_midi, write_midi


@dataclass
class RunInfo:
    result: Result
    source: MidiData
    output_path: str
    bpm_estimated: bool = False


def default_output_path(input_path: str) -> str:
    base, _ = os.path.splitext(input_path)
    return base + "_guitar.mid"


def run(input_path: str, output_path: Optional[str], opts: Options) -> RunInfo:
    output_path = output_path or default_output_path(input_path)
    estimated = False

    if is_audio(input_path):
        tmp = os.path.join(tempfile.gettempdir(), "guitarist_audio_tmp.mid")
        audio_to_midi(input_path, tmp)
        source = read_midi(tmp)              # times are seconds against a 120 BPM grid
        bpm = opts.bpm
        if not bpm:
            bpm, estimated = estimate_bpm(source), True
        source.retime(bpm)
        opts = Options(**{**opts.__dict__, "bpm": bpm})
    else:
        source = read_midi(input_path)

    result = process(source, opts)
    write_midi(output_path, result.all_notes(), result.tempo_bpm, result.time_sig, source.ticks_per_beat)
    return RunInfo(result, source, output_path, estimated)
