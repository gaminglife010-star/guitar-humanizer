"""Reading and writing MIDI with mido. All times are in beats."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import mido


@dataclass
class Note:
    start: float      # beats
    dur: float        # beats
    pitch: int        # MIDI note number
    vel: int = 90
    string: int = -1  # 0 = low E ... 5 = high e; -1 = not assigned (see fretboard.assign_strings)
    fret: int = -1


@dataclass
class MidiData:
    notes: List[Note] = field(default_factory=list)
    tempo_bpm: float = 120.0
    time_sig: Tuple[int, int] = (4, 4)
    ticks_per_beat: int = 480
    energy: Optional[List[float]] = None   # per-bar loudness 0..1, set when the source is audio
    level_db: Optional[List[float]] = None  # per-bar loudness in dB (audio input), drives velocity and silence

    @property
    def beats_per_bar(self) -> float:
        num, den = self.time_sig
        return num * 4.0 / den

    def retime(self, new_bpm: float) -> None:
        """Reinterpret the notes as if played at new_bpm.

        Audio-to-MIDI tools write times in seconds against a fixed 120 BPM
        grid. If you know the real tempo, this converts seconds -> beats.
        """
        scale = new_bpm / self.tempo_bpm
        for n in self.notes:
            n.start *= scale
            n.dur *= scale
        self.tempo_bpm = new_bpm


def read_midi(path: str) -> MidiData:
    mid = mido.MidiFile(path)
    tpb = mid.ticks_per_beat or 480
    tempo = 500000  # 120 BPM default
    tempo_found = False
    time_sig = (4, 4)
    sig_found = False
    notes: List[Note] = []

    for track in mid.tracks:
        tick = 0
        active = {}
        for msg in track:
            tick += msg.time
            if msg.type == "set_tempo" and not tempo_found:
                tempo, tempo_found = msg.tempo, True
            elif msg.type == "time_signature" and not sig_found:
                time_sig, sig_found = (msg.numerator, msg.denominator), True
            elif msg.type == "note_on" and msg.velocity > 0:
                if getattr(msg, "channel", 0) == 9:  # skip drums
                    continue
                active.setdefault((msg.channel, msg.note), []).append((tick, msg.velocity))
            elif msg.type in ("note_off", "note_on"):
                key = (getattr(msg, "channel", 0), getattr(msg, "note", -1))
                if key in active and active[key]:
                    t0, vel = active[key].pop(0)
                    dur = max(tick - t0, 1) / tpb
                    notes.append(Note(t0 / tpb, dur, msg.note, vel))

    notes.sort(key=lambda n: (n.start, n.pitch))
    return MidiData(notes, mido.tempo2bpm(tempo), time_sig, tpb)


def write_midi(path: str, notes: List[Note], tempo_bpm: float,
               time_sig: Tuple[int, int] = (4, 4), tpb: int = 480,
               track_name: str = "Guitar") -> None:
    events = []  # (tick, order, message)
    for n in notes:
        on = max(int(round(n.start * tpb)), 0)
        off = max(on + 1, int(round((n.start + n.dur) * tpb)))
        vel = max(1, min(127, int(round(n.vel))))
        events.append((on, 1, mido.Message("note_on", note=n.pitch, velocity=vel, channel=0)))
        events.append((off, 0, mido.Message("note_off", note=n.pitch, velocity=0, channel=0)))
    events.sort(key=lambda e: (e[0], e[1]))

    mid = mido.MidiFile(ticks_per_beat=tpb)
    track = mido.MidiTrack()
    mid.tracks.append(track)
    track.append(mido.MetaMessage("track_name", name=track_name, time=0))
    track.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(tempo_bpm), time=0))
    track.append(mido.MetaMessage("time_signature", numerator=time_sig[0],
                                  denominator=time_sig[1], time=0))
    last = 0
    for tick, _, msg in events:
        msg.time = tick - last
        last = tick
        track.append(msg)
    track.append(mido.MetaMessage("end_of_track", time=0))
    mid.save(path)
