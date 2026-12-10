import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from guitarist.audio import estimate_bpm
from guitarist.chords import detect_chord
from guitarist.engine import Options, process, progression_text
from guitarist.midi_io import MidiData, Note, read_midi, write_midi
from guitarist.pipeline import run
from guitarist.styles import STYLES
from guitarist.voicings import CHORD_TONES, OPEN_SHAPES, to_midi, voicing

# C - G - Am - F, one block chord per bar at 100 BPM
PROG = [(60, 64, 67), (55, 59, 62, 67), (57, 60, 64), (53, 57, 60, 65)]


def block_chords():
    notes = []
    for bar, chord in enumerate(PROG):
        for p in chord:
            notes.append(Note(bar * 4.0, 3.9, p, 80))
    return MidiData(notes, 100.0, (4, 4), 480)


def test_open_shapes_contain_only_chord_tones():
    for (root, quality), frets in OPEN_SHAPES.items():
        tones = {(root + t) % 12 for t in CHORD_TONES[quality]}
        pcs = {p % 12 for p in to_midi(frets)}
        assert pcs <= tones, (root, quality)
        assert to_midi(frets)[0] % 12 == root, (root, quality)  # bass is the root


def test_barre_shapes_for_every_root():
    for root in range(12):
        for quality in CHORD_TONES:
            frets = voicing(root, quality, prefer_open=False)
            tones = {(root + t) % 12 for t in CHORD_TONES[quality]}
            assert {p % 12 for p in to_midi(frets)} <= tones
            assert max(frets) <= 12


def test_chord_detection():
    assert detect_chord(block_chords().notes, 0, 4) == (0, "maj")
    assert detect_chord(block_chords().notes, 8, 12) == (9, "min")


def test_rebuild_progression_and_strum():
    res = process(block_chords(), Options(style="acoustic_strum"))
    assert progression_text(res.chords) == "C | G | Am | F"
    first_hit = [n for n in res.notes if n.start < 0.2]
    assert len(first_hit) >= 5
    starts = sorted(n.start for n in first_hit)
    assert starts[-1] - starts[0] > 0.02          # strings are staggered, not simultaneous
    assert len({n.vel for n in res.notes}) > 5    # velocities vary


def test_no_same_pitch_overlap_all_styles():
    for name in STYLES:
        res = process(block_chords(), Options(style=name))
        by = {}
        for n in res.notes:
            by.setdefault(n.pitch, []).append(n)
        for lst in by.values():
            lst.sort(key=lambda n: n.start)
            for a, b in zip(lst, lst[1:]):
                assert a.start + a.dur <= b.start + 1e-9, name


def test_humanize_keeps_pitches_and_staggers():
    res = process(block_chords(), Options(mode="humanize"))
    assert sorted(n.pitch for n in res.notes) == sorted(n.pitch for n in block_chords().notes)
    assert len({round(n.start, 4) for n in res.notes[:3]}) > 1


def test_keyswitch_emitted_once_per_change():
    res = process(block_chords(), Options(keyswitches={"strum_down": 24, "strum_up": 25}))
    assert res.keyswitch_notes and all(k.pitch in (24, 25) for k in res.keyswitch_notes)


def test_roundtrip_files(tmp_path):
    src = tmp_path / "in.mid"
    data = block_chords()
    write_midi(str(src), data.notes, 100.0)
    back = read_midi(str(src))
    assert len(back.notes) == len(data.notes) and abs(back.tempo_bpm - 100) < 0.01
    info = run(str(src), str(tmp_path / "out.mid"), Options(style="fingerpicking"))
    assert os.path.exists(info.output_path) and len(read_midi(info.output_path).notes) > 20


def test_estimate_bpm_on_eighth_grid():
    bpm, notes = 96.0, []
    step = 60 / bpm / 2
    for i in range(32):
        notes.append(Note(i * step * 2, 0.2, 60, 90))  # beats at 120-grid: seconds*2
    est = estimate_bpm(MidiData(notes, 120.0))
    assert abs(est - bpm) < 3 or abs(est - bpm * 2) < 3


# ----------------------------------------------------------------- v0.2: realism features
from guitarist.engine import bar_energy
from guitarist.voicings import COMPLEXITY_PENALTY


def verse_chorus():
    """8 quiet bars (one soft chord each), then 8 loud bars of 8th-note chords."""
    notes = []
    for bar in range(16):
        chord = PROG[bar % 4]
        if bar < 8:
            notes += [Note(bar * 4.0, 3.8, p, 55) for p in chord]
        else:
            for k in range(8):
                notes += [Note(bar * 4.0 + k * 0.5, 0.45, p, 100 if k % 2 == 0 else 72) for p in chord]   # beats accented
    return MidiData(notes, 100.0, (4, 4), 480)


def bar_signatures(res, bars):
    return [tuple(sorted({round((n.start - b * 4) * 4) / 4 for n in res.notes
                          if b * 4 - 0.1 <= n.start < b * 4 + 3.9})) for b in range(bars)]


def test_energy_is_low_in_verse_and_high_in_chorus():
    d = verse_chorus()
    e = bar_energy(d.notes, 64.0, 4.0)
    assert max(e[:6]) < 0.35 and min(e[10:]) > 0.75


def test_flat_song_gets_flat_energy():
    assert set(bar_energy(block_chords().notes, 16.0, 4.0)) == {0.7}


def test_quiet_verse_is_sparser_than_chorus():
    res = process(verse_chorus(), Options(style="acoustic_strum", variation=0))
    sig = bar_signatures(res, 16)
    assert len(sig[2]) < len(sig[12])
    quiet = [n.vel for n in res.notes if n.start < 24]
    loud = [n.vel for n in res.notes if n.start >= 40]
    assert sum(quiet) / len(quiet) < sum(loud) / len(loud)


def test_follow_energy_off_keeps_intensity_flat():
    res = process(verse_chorus(), Options(style="acoustic_strum", variation=0, follow_energy=False))
    sig = bar_signatures(res, 16)
    assert len(sig[2]) == len(sig[12])


def test_variation_makes_bars_differ_and_zero_does_not():
    flat = process(verse_chorus(), Options(variation=0, follow_energy=False))
    assert len(set(bar_signatures(flat, 16))) == 1
    varied = process(verse_chorus(), Options(variation=1.0))
    assert len(set(bar_signatures(varied, 16))) > 3


def test_strings_ring_until_chord_change():
    # Pattern: ... D on beat 3, then an up-strum on the top 4 strings at 3.5.
    # The bass strings are not re-struck, so they must keep ringing to the end of the bar
    # (the old behaviour cut everything at the next strum, after half a beat).
    res = process(block_chords(), Options(style="acoustic_strum", variation=0))
    bass = min((n for n in res.notes if 2.9 < n.start < 3.2), key=lambda n: n.pitch)
    assert bass.dur > 0.85
    assert bass.start + bass.dur <= 4.0 + 1e-6      # never rings into the next chord


def test_anticipated_chord_change_lands_before_the_bar():
    early = 0
    for seed in range(8):
        res = process(block_chords(), Options(style="uplifting_pop", variation=1.0, seed=seed))
        # G chord (bar 2) bass note B/G/D: any G-chord pitch class struck before beat 4.0
        early += sum(1 for n in res.notes if 3.4 < n.start < 3.99 and n.pitch % 12 in (7, 11, 2))
    assert early > 0


def test_ballad_style_exists_and_is_slower_strum():
    assert "ballad" in STYLES
    res = process(block_chords(), Options(style="ballad", variation=0))
    first = sorted(n.start for n in res.notes if n.start < 0.3)
    assert first[-1] - first[0] > 0.05


def test_sus_and_add9_voicings_are_valid():
    for quality in ("sus2", "sus4", "add9"):
        assert quality in CHORD_TONES
        for root in range(12):
            frets = voicing(root, quality, prefer_open=False)
            tones = {(root + t) % 12 for t in CHORD_TONES[quality]}
            assert {p % 12 for p in to_midi(frets)} <= tones, (root, quality)
            assert to_midi(frets)[0] % 12 == root, (root, quality)
            assert max(frets) <= 12


def test_sus_detection_without_false_positives():
    def chord(pcs, base=48):
        return [Note(0.0, 4.0, base + p, 80) for p in pcs]
    assert detect_chord(chord([0, 2, 7]), 0, 4) == (0, "sus2")      # C D G
    assert detect_chord(chord([0, 5, 7]), 0, 4) == (0, "sus4")      # C F G
    assert detect_chord(chord([0, 4, 7]), 0, 4) == (0, "maj")
    # a short passing D over a long C triad must not flip it to Cadd9
    notes = chord([0, 4, 7]) + [Note(1.0, 0.25, 72 + 2, 80)]
    assert detect_chord(notes, 0, 4) == (0, "maj")
    assert set(COMPLEXITY_PENALTY) == {"sus2", "sus4", "add9"}


# ----------------------------------------------------------------- v0.3: sound, fretboard, picked styles
import numpy as np

from guitarist.fretboard import assign_strings, positions
from guitarist.synth import SR, pluck, render, write_wav
from guitarist.voicings import TUNING


def test_rebuild_notes_know_their_string_and_fret():
    for style in STYLES:
        res = process(block_chords(), Options(style=style))
        assert res.notes
        for n in res.notes:
            assert 0 <= n.string <= 5 and n.fret >= 0
            assert n.pitch == TUNING[n.string] + n.fret, (style, n)


def test_picked_styles_are_single_notes_that_ring():
    for style in ("arpeggio_roll", "travis_pick"):
        res = process(block_chords(), Options(style=style, variation=0))
        starts = sorted(round(n.start, 2) for n in res.notes if n.start < 4.0)
        assert len(starts) >= 6 and len(set(starts)) >= 5      # one string at a time, not block chords
        assert max(n.dur for n in res.notes) > 2.0             # notes ring on


def test_plain_chords_by_default_and_sus_on_request():
    sus = MidiData([Note(b * 4.0, 3.9, 48 + p, 80) for b in range(2) for p in (0, 5, 7)], 100.0, (4, 4), 480)
    assert progression_text(process(sus, Options()).chords).count("sus") == 0
    assert "sus4" in progression_text(process(sus, Options(extended_chords=True)).chords)


def test_assign_strings_gives_playable_unique_positions():
    notes = [Note(0.0, 1.0, p, 80) for p in (40, 47, 52, 56, 59, 64)] + [Note(1.0, 1.0, 76, 80)]
    assign_strings(notes)
    for n in notes:
        assert n.pitch == TUNING[n.string] + n.fret
    assert len({n.string for n in notes[:6]}) == 6                # a 6-note chord uses six strings
    assert all(f <= 22 for _, f in positions(88))


def test_pluck_is_in_tune_and_decays():
    for pitch in (40, 52, 64, 76):
        smp = pluck(pitch)[int(0.05 * SR):int(0.55 * SR)]
        want = SR / (440.0 * 2 ** ((pitch - 69) / 12.0))          # expected period in samples
        lags = np.arange(int(want * 0.8), int(want * 1.2))
        ac = np.array([np.dot(smp[:-l], smp[l:]) for l in lags])
        got = lags[int(np.argmax(ac))]
        assert abs(got - want) / want < 0.02, (pitch, got, want)
    p = pluck(52)
    early = np.sqrt(np.mean(p[int(0.1 * SR):int(0.2 * SR)] ** 2))
    late = np.sqrt(np.mean(p[int(2.0 * SR):int(2.1 * SR)] ** 2))
    assert late < early * 0.3


def test_render_and_wav_roundtrip(tmp_path):
    res = process(block_chords(), Options(style="acoustic_strum", keyswitches={"strum_down": 24}))
    audio = render(res.notes, res.tempo_bpm)
    assert audio.dtype == np.float32 and 0.1 < np.abs(audio).max() <= 0.93
    assert len(audio) / SR > 4 * 4 * 60 / 100              # at least the 16 beats of music
    path = tmp_path / "x.wav"
    write_wav(str(path), audio)
    import wave
    with wave.open(str(path)) as w:
        assert w.getframerate() == SR and w.getnframes() == len(audio)
    assert render([], 100.0).shape[0] == SR                 # empty input does not crash


def test_quiet_bars_keep_all_picked_notes():
    d = verse_chorus()
    res = process(d, Options(style="travis_pick", variation=0))
    quiet_bar = {n.string for n in res.notes if 8.0 <= n.start < 12.0}
    assert len(quiet_bar) >= 3 and max(quiet_bar) >= 4          # treble strings still played in the verse


# ----------------------------------------------------------------- v0.3.1: genre styles
GENRES = ["blues_shuffle", "soul", "hiphop", "lofi", "jazz", "classical", "bossa_nova",
          "reggae", "country", "funk", "rock"]


def test_all_genres_exist_and_play_in_4_4_and_3_4():
    three = MidiData([Note(b * 3.0, 2.9, p, 80) for b in range(8) for p in (60, 64, 67)], 90.0, (3, 4), 480)
    for g in GENRES:
        assert g in STYLES, g
        for data in (verse_chorus(), three):
            for seed in range(4):
                res = process(data, Options(style=g, seed=seed, variation=1.0))
                assert res.notes, g
                by = {}
                for n in res.notes:
                    assert n.pitch == TUNING[n.string] + n.fret
                    by.setdefault(n.pitch, []).append(n)
                for lst in by.values():
                    lst.sort(key=lambda n: n.start)
                    for a, b in zip(lst, lst[1:]):
                        assert a.start + a.dur <= b.start + 1e-9, (g, seed)


def test_genre_chord_colours_and_switch_off():
    assert progression_text(process(block_chords(), Options(style="jazz")).chords) == "Cmaj7 | Gmaj7 | Am7 | Fmaj7"
    assert progression_text(process(block_chords(), Options(style="blues_shuffle")).chords) == "C7 | G7 | Am7 | F7"
    assert progression_text(process(block_chords(), Options(style="jazz", genre_chords=False)).chords) == "C | G | Am | F"


def test_blues_is_swung_and_hiphop_is_behind_the_beat():
    d = block_chords()
    blues = process(d, Options(style="blues_shuffle", variation=0, timing_ms=0))
    off = [n.start % 1.0 for n in blues.notes if n.string == 5 and 0.3 < (n.start % 1.0) < 0.9]
    assert off and abs(sum(off) / len(off) - 0.667) < 0.08          # off-beats land on the triplet, not at 0.5
    hip = process(d, Options(style="hiphop", variation=0, timing_ms=0))
    first = min(n.start for n in hip.notes)
    assert first > 0.025                                             # lays back ~18 ms at 100 BPM (0.03 beat)


def test_chop_styles_are_short_and_ring_styles_are_long():
    d = block_chords()
    for g in ("reggae", "funk", "jazz"):
        res = process(d, Options(style=g, variation=0))
        assert sum(n.dur for n in res.notes) / len(res.notes) < 0.6, g
    for g in ("hiphop", "lofi", "classical"):
        res = process(d, Options(style=g, variation=0))
        assert sum(n.dur for n in res.notes) / len(res.notes) > 1.0, g


def test_same_string_hits_at_the_same_moment_collapse():
    from guitarist.engine import fix_overlaps
    notes = [Note(5.0, 0.5, 60, 40), Note(5.01, 0.5, 60, 90), Note(6.0, 1.0, 60, 70)]
    fix_overlaps(notes)
    assert len(notes) == 2 and notes[0].vel in (40, 90) and max(n.vel for n in notes) == 90


# ----------------------------------------------------------------- v0.4: audio input without TensorFlow
import pytest

from guitarist.audio_lite import analyze_audio
from guitarist.midi_io import read_midi
from guitarist.pipeline import run as run_pipeline


def synth_song_wav(path, bpm=100.0, lead_beats=0.0, bars=16):
    """A quiet verse then a loud chorus of C - G - Am - F, played by the built-in guitar synth."""
    notes = []
    for bar in range(bars):
        chord = PROG[bar % 4]
        if bar < bars // 2:
            notes += [Note(bar * 4.0, 3.8, p, 55) for p in chord]
        else:
            for k in range(8):
                notes += [Note(bar * 4.0 + k * 0.5, 0.45, p, 100 if k % 2 == 0 else 72) for p in chord]   # beats accented
    for n in notes:
        n.start += lead_beats
    write_wav(str(path), render(notes, bpm))


@pytest.mark.parametrize("bpm,lead", [(100.0, 0.0), (84.0, 0.0), (92.0, 2.0)])
def test_audio_tempo_bar_start_and_chords(tmp_path, bpm, lead):
    wav = tmp_path / "song.wav"
    synth_song_wav(wav, bpm, lead)
    data, info = analyze_audio(str(wav))
    assert abs(info.bpm - bpm) < 1.5
    assert abs(info.first_bar_sec - lead * 60.0 / bpm) < 0.08           # finds where bar 1 really starts
    res = process(data, Options(style="acoustic_strum", bpm=info.bpm, genre_chords=False))
    assert progression_text(res.chords[:8]) == "C | G | Am | F | C | G | Am | F"


def test_audio_energy_follows_verse_and_chorus(tmp_path):
    wav = tmp_path / "song.wav"
    synth_song_wav(wav)
    data, _ = analyze_audio(str(wav))
    assert max(data.energy[1:6]) < 0.35 and min(data.energy[10:15]) > 0.7


def test_audio_flac_and_nudge(tmp_path):
    sf = pytest.importorskip("soundfile")
    wav = tmp_path / "song.wav"
    synth_song_wav(wav)
    audio, sr = sf.read(str(wav))
    flac = tmp_path / "song.flac"
    sf.write(str(flac), audio, sr)
    d0, i0 = analyze_audio(str(flac))
    d1, i1 = analyze_audio(str(flac), nudge=1)
    assert abs(i0.bpm - 100.0) < 1.5
    assert abs((i1.first_bar_sec - i0.first_bar_sec) - 0.6) < 0.05      # one beat later at 100 BPM


def test_audio_errors_are_friendly(tmp_path):
    short = tmp_path / "short.wav"
    write_wav(str(short), np.zeros(SR, dtype=np.float32) + 0.1)
    with pytest.raises(RuntimeError, match="too short"):
        analyze_audio(str(short))
    silent = tmp_path / "silent.wav"
    write_wav(str(silent), np.zeros(SR * 10, dtype=np.float32))
    with pytest.raises(RuntimeError, match="silent"):
        analyze_audio(str(silent))


def test_pipeline_audio_midi_lines_up_with_the_audio(tmp_path):
    wav = tmp_path / "song.wav"
    synth_song_wav(wav, 100.0, lead_beats=2.0)                          # song starts 2 beats (1.2 s) in
    out = tmp_path / "out.mid"
    info = run_pipeline(str(wav), str(out), Options(style="acoustic_strum"))
    assert info.audio_info is not None and abs(info.lead_beats - 2.0) < 0.15
    written = read_midi(str(out))
    assert abs(min(n.start for n in written.notes) - 2.0) < 0.2          # guitar starts where the audio does


def test_humanize_mode_with_audio_explains_itself(tmp_path):
    try:
        import basic_pitch  # noqa: F401
        pytest.skip("basic-pitch is installed")
    except ImportError:
        pass
    wav = tmp_path / "song.wav"
    synth_song_wav(wav)
    with pytest.raises(RuntimeError, match="Rebuild|basic-pitch"):
        run_pipeline(str(wav), str(tmp_path / "o.mid"), Options(mode="humanize"))


# --- audio loudness following (v0.5) ------------------------------------------------------
def test_velocity_follows_audio_loudness_and_silent_bars_stay_silent():
    from guitarist.engine import Options, rebuild
    from guitarist.midi_io import MidiData, Note

    notes = []
    for bar in range(6):
        for p in (48, 52, 55, 60, 64):
            notes.append(Note(bar * 4.0, 3.9, p, 80))
    data = MidiData(notes, 100.0, (4, 4), 480)
    data.level_db = [-10.0, -10.0, -10.0, -50.0, -22.0, -10.0]   # bar 4 is silent, bar 5 is quiet

    res = rebuild(data, Options(style="acoustic_strum", variation=0.0))

    def in_bar(b):
        return [n for n in res.notes if b * 4.0 - 0.05 <= n.start < (b + 1) * 4.0 - 0.05]

    assert not in_bar(3), "a silent bar of the audio must stay silent"
    loud = sum(n.vel for n in in_bar(1)) / len(in_bar(1))
    quiet = sum(n.vel for n in in_bar(4)) / len(in_bar(4))
    assert quiet < 0.8 * loud, (quiet, loud)
