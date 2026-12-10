# Guitar Humanizer

Turn raw MIDI (or guitar audio) into a MIDI part that **plays like a real guitarist**, so
sample libraries like Ample Guitar stop sounding like a beginner.

## Why audio-to-MIDI guitar sounds fake

| Raw MIDI problem | What this app does |
|---|---|
| All chord notes hit at the same instant | Staggers strings 5-60 ms, down and up strums |
| Same velocity everywhere | Accents beats, softer up-strums, random variation |
| Perfect grid timing | Small timing looseness and optional swing |
| Wrong voicings | Detects chords, plays real open and barre shapes |
| Notes cut off or overlapping | Rings like a real guitar until the chord changes; a re-struck string cuts its old note |
| Same pattern every bar (robotic) | Fills at the end of phrases, chord changes landed on the last upstroke, occasional missed ghost strums |
| Verse and chorus sound identical | Follows the loud/quiet parts of your source: sparse soft strums in quiet bars, full strums in loud ones |

## Install (Windows PowerShell)

```powershell
git clone https://github.com/YOUR_USERNAME/guitar-humanizer.git
cd guitar-humanizer
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
# optional, for audio input (.wav/.mp3/.flac):
pip install -r requirements-audio.txt
```

Tkinter ships with the python.org installer for Windows (tick "tcl/tk" when installing).

## Use

**GUI:**

```powershell
python gui.py
```

1. Browse to a `.mid` (or audio) file, or paste its path.
2. Pick a style and mode.
3. Click **Make it play like a guitarist**.
4. Click **Play** to hear it as a plucked guitar. The fretboard lights up note by note and the tab scrolls (click the tab to choose where Play starts).
5. **Save MIDI as...** to choose where the guitar MIDI goes (it is also saved next to your input as `<yourfile>_guitar.mid`), or **Export WAV...** to save the preview sound.
6. Drag the MIDI onto a track with your guitar instrument (Ample Guitar etc.).

The built-in sound is a simple plucked-string synth for previewing the playing. Your real guitar library will sound better.

**Command line (Phase 1):**

```powershell
python -m guitarist song.mid --style acoustic_strum
python -m guitarist song.wav --style fingerpicking --bpm 92
python -m guitarist song.mid --mode humanize --strum-ms 14
python -m guitarist song.mid --style ballad --variation 0.8
python -m guitarist song.mid --no-follow-energy --variation 0   # same intensity every bar, no fills
python -m guitarist song.mid --keyswitch strum_down=24 --keyswitch strum_up=25
```

## Styles and modes

| Style | Feel |
|---|---|
| `acoustic_strum` | Classic folk/pop strum, D - D U - U D U |
| `fingerpicking` | Gentle arpeggio, strings ring together |
| `uplifting_pop` | Bright, driving 16th-feel strum |
| `ballad` | Slow, soft strum that lets the chord ring |
| `arpeggio_roll` | Rolling arpeggio up and back down the strings, every note rings |
| `travis_pick` | Folk fingerstyle: thumb alternates bass strings, fingers pick the top |
| `blues_shuffle` | Swung shuffle strum, dominant 7th chords |
| `soul` | Soul / R&B: 16th chicken-scratch chops, soft 7th chords |
| `hiphop` | Boom-bap: sparse, laid-back minor-7th chords that ring |
| `lofi` | Lo-fi chill: soft swung arpeggio, jazzy 7ths, behind the beat |
| `jazz` | Short four-string chords on every beat (Freddie Green comping) |
| `classical` | Classic nylon-style arpeggio, all notes ringing |
| `bossa_nova` | Thumb bass with syncopated chord stabs |
| `reggae` | Short upstroke skank chops on the off-beats |
| `country` | Boom-chick: bass, strum, 5th, strum |
| `funk` | Tight 16th chops with muted scratches |
| `rock` | Driving, accented eighth-note down-strums |

Genre styles also colour the chords (jazz/lo-fi/soul/hip-hop get maj7 and m7, blues/funk get dominant 7ths). Untick *Use the genre's chord colours* (CLI `--plain-chords`) to keep the chords exactly as detected. The new genre patterns are written for 4/4; in 3/4 they are squeezed into the bar.

| Mode | Does |
|---|---|
| `rebuild` | Detects chords per bar and replays them with the style's pattern (best for strummed or AI-generated parts) |
| `humanize` | Keeps your exact notes; adds strum stagger, timing, velocity, legato, folds notes into guitar range |

## Notes

- **Audio input (works in the exe):** in Rebuild mode the app listens to the audio and finds the tempo, where each bar starts, the chords, and how loud/busy each bar is, then plays a new guitar part over that. It reads `.wav`, `.mp3`, `.flac`, `.ogg` (not `.m4a`). It does *not* transcribe a lead line note by note. 4/4 only. If the bar start is a beat or two off, change **Audio bar start** (+1/+2/+3 beats). The saved MIDI is offset so it lines up with the audio at 0:00. Humanize mode on audio still needs `basic-pitch` (run from source).
- **Keyswitches:** every Ample library maps articulations differently. See `profiles/ample_guitar_m.json`, fill in the note numbers from your plugin, and pass them with `--keyswitch` or in the GUI.
- **Chord types:** major, minor, 7, maj7, min7. Tick *Allow sus / add9 chords* (CLI `--extended-chords`) to also detect sus2, sus4, add9. Slash chords are not detected yet.
- **Windows exe:** GitHub Actions builds `GuitarHumanizer.exe` (see `.github/workflows/build.yml`). It handles MIDI files and audio files (Rebuild mode). Humanize mode on audio needs `basic-pitch`, so run from source for that.
- Time signatures: 4/4 and 3/4 patterns included.

## Roadmap

- [x] Phase 1: engine + CLI
- [x] Phase 2: GUI with fretboard + tab preview, Play, Save MIDI, Export WAV (built-in plucked-string synth)
- [ ] Better preview sound (soundfont / sample-based)
- [x] Ballad style, sus/add9 chords, dynamics that follow the song, phrase fills
- [ ] More styles: country, reggae chop, lead-line slides and hammer-ons
- [ ] Phase 3: VST3 plugin (JUCE) so it runs live in your DAW

## Develop

```powershell
pip install -r requirements-dev.txt
pytest -q
```

MIT licensed.
