"""Guitar Humanizer GUI (Tkinter). Run:  python gui.py

Open a MIDI (or audio) file, pick a style, press the big button, then Play to hear it as a plucked
guitar while the fretboard and tab light up. Save MIDI / Export WAV when you are happy.
"""
import bisect
import os
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from guitarist.engine import Options, progression_text
from guitarist.fretboard import STRING_NAMES, assign_strings, note_name
from guitarist.pipeline import default_output_path, run, save_midi as write_guitar_midi
from guitarist.player import Player
from guitarist.styles import STYLES

FILETYPES = [
    ("MIDI or audio", ("*.mid", "*.midi", "*.wav", "*.mp3", "*.flac", "*.ogg")),
    ("MIDI files", ("*.mid", "*.midi")),
    ("Audio files", ("*.wav", "*.mp3", "*.flac", "*.ogg")),
    ("All files", "*.*"),
]

# colours (dark neck like a guitar-lesson video)
BG = "#12152b"
WOOD = "#1d2140"
STRING_C = "#b9c0d8"
FRET_C = "#3a4270"
DOT_C = "#43d3ff"
ROOT_C = "#ff5fa8"
TAB_NOTE = "#5ef0b0"

# fretboard geometry
FB_W, FB_H = 1060, 215
FB_LEFT, FB_RIGHT = 70, 1030
FB_FRETS = 17
FB_TOP, FB_GAP = 34, 30
INLAYS = (3, 5, 7, 9, 15, 17)

# tab geometry
TAB_H = 215
TAB_X0 = 46
TAB_TOP, TAB_GAP = 54, 28
PX_PER_BEAT = 42


def fret_x(f):
    """x of fret wire f (0 = nut); spacing shrinks along the neck like a real guitar."""
    return FB_LEFT + (FB_RIGHT - FB_LEFT) * (1 - 2 ** (-f / 12)) / (1 - 2 ** (-FB_FRETS / 12))


def dot_x(f):
    return FB_LEFT - 28 if f <= 0 else (fret_x(f - 1) + fret_x(f)) / 2


def fb_y(string):          # low E at the bottom, high e at the top (like a tab)
    return FB_TOP + (5 - string) * FB_GAP


def tab_y(string):
    return TAB_TOP + (5 - string) * TAB_GAP


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Guitar Humanizer")
        self.geometry("1100x860")
        self.out_path = None
        self.run_info = None
        self.player = Player()
        self.playing = False
        self.play_t0 = 0.0
        self.play_from = 0.0
        self.cursor_beat = 0.0
        self.audio = None          # rendered preview (numpy array) for the current result
        self.notes_sorted = []
        self.note_starts = []
        self._build_ui()
        self._draw_fretboard_base()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def report_callback_exception(self, exc, val, tb):
        """The windowed .exe has no console, so show any hidden error in a message box."""
        import traceback
        text = "".join(traceback.format_exception(exc, val, tb))
        messagebox.showerror("Guitar Humanizer - error", text[-1500:])

    def _on_close(self):
        self.player.stop()
        self.destroy()

    # ---------------------------------------------------------------- layout
    def _build_ui(self):
        pad = {"padx": 8, "pady": 4}
        top = ttk.Frame(self)
        top.pack(fill="x", **pad)
        self.in_var = tk.StringVar()
        ttk.Label(top, text="Input (MIDI or audio):").pack(side="left")
        ttk.Entry(top, textvariable=self.in_var, width=70).pack(side="left", padx=6)
        ttk.Button(top, text="Browse...", command=self.browse).pack(side="left")

        opt = ttk.LabelFrame(self, text="Style")
        opt.pack(fill="x", **pad)
        self.style_var = tk.StringVar(value="acoustic_strum")
        self.mode_var = tk.StringVar(value="rebuild")
        self.chord_var = tk.StringVar(value="4")
        self.bpm_var = tk.StringVar()
        self.open_var = tk.BooleanVar(value=True)
        self.ks_var = tk.StringVar()

        row = ttk.Frame(opt)
        row.pack(fill="x", **pad)
        ttk.Label(row, text="Style").grid(row=0, column=0, sticky="w")
        style_box = ttk.Combobox(row, textvariable=self.style_var, values=list(STYLES), state="readonly",
                                 width=20)
        style_box.grid(row=0, column=1, padx=6)
        self.style_hint = tk.StringVar(value=STYLES[self.style_var.get()].description)
        self.style_var.trace_add("write", self._style_changed)
        ttk.Label(row, textvariable=self.style_hint, foreground="#4a5170").grid(
            row=1, column=0, columnspan=6, sticky="w", pady=(2, 0))
        ttk.Label(row, text="Mode").grid(row=0, column=2, sticky="w")
        ttk.Combobox(row, textvariable=self.mode_var, values=["rebuild", "humanize"], state="readonly",
                     width=10).grid(row=0, column=3, padx=6)
        ttk.Label(row, text="Beats per chord").grid(row=0, column=4, sticky="w")
        ttk.Combobox(row, textvariable=self.chord_var, values=["2", "4"], state="readonly",
                     width=4).grid(row=0, column=5, padx=6)
        ttk.Label(row, text="BPM (blank = auto)").grid(row=0, column=6, sticky="w")
        ttk.Entry(row, textvariable=self.bpm_var, width=7).grid(row=0, column=7, padx=6)
        ttk.Checkbutton(row, text="Prefer open chords", variable=self.open_var).grid(row=0, column=8, padx=6)
        self.nudge_var = tk.StringVar(value="auto")
        ttk.Label(row, text="Audio bar start").grid(row=1, column=6, sticky="e", pady=(2, 0))
        ttk.Combobox(row, textvariable=self.nudge_var, values=["auto", "+1 beat", "+2 beats", "+3 beats"],
                     state="readonly", width=9).grid(row=1, column=7, columnspan=2, sticky="w", padx=6, pady=(2, 0))

        sl = ttk.Frame(opt)
        sl.pack(fill="x", **pad)
        self.strum = self._slider(sl, "Strum spread (ms)", 0, 60, 0)
        self.timing = self._slider(sl, "Timing looseness (ms)", 0, 30, 1)
        self.velvar = self._slider(sl, "Velocity variation", 0, 25, 2)
        self.swing = self._slider(sl, "Swing (%)", 0, 50, 3)
        self.variation = self._slider(sl, "Variation (fills, drops)", 0, 100, 4, default=50)
        self.use_style_defaults = tk.BooleanVar(value=True)
        ttk.Checkbutton(sl, text="Use the style's default feel (ignore the four feel sliders)",
                        variable=self.use_style_defaults).grid(row=4, column=0, columnspan=4, sticky="w")
        self.energy_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(sl, text="Follow the song's loud and quiet parts",
                        variable=self.energy_var).grid(row=4, column=4, columnspan=3, sticky="w")
        self.genre_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(sl, text="Use the genre's chord colours (jazz maj7, blues 7th, lo-fi 7ths...)",
                        variable=self.genre_var).grid(row=5, column=0, columnspan=5, sticky="w")
        self.ext_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(sl, text="Allow sus / add9 chords",
                        variable=self.ext_var).grid(row=4, column=7, columnspan=3, sticky="w")

        ks = ttk.Frame(opt)
        ks.pack(fill="x", **pad)
        ttk.Label(ks, text="Keyswitches (optional), e.g. strum_down=24, strum_up=25, mute=26:").pack(side="left")
        ttk.Entry(ks, textvariable=self.ks_var, width=40).pack(side="left", padx=6)

        btns = ttk.Frame(self)
        btns.pack(fill="x", **pad)
        self.go_btn = ttk.Button(btns, text="Make it play like a guitarist", command=self.convert)
        self.go_btn.pack(side="left")
        self.play_btn = ttk.Button(btns, text="▶ Play", command=self.play, state="disabled")
        self.play_btn.pack(side="left", padx=(14, 2))
        self.stop_btn = ttk.Button(btns, text="■ Stop", command=self.stop, state="disabled")
        self.stop_btn.pack(side="left", padx=2)
        self.save_btn = ttk.Button(btns, text="Save MIDI as...", command=self.save_midi, state="disabled")
        self.save_btn.pack(side="left", padx=(14, 2))
        self.wav_btn = ttk.Button(btns, text="Export WAV...", command=self.export_wav, state="disabled")
        self.wav_btn.pack(side="left", padx=2)
        ttk.Button(btns, text="Open output folder", command=self.open_folder).pack(side="left", padx=(14, 2))

        self.status = tk.StringVar(value="Pick a file to start.")
        ttk.Label(self, textvariable=self.status).pack(anchor="w", padx=10)
        self.chord_label = tk.StringVar()
        ttk.Label(self, textvariable=self.chord_label, font=("Segoe UI", 10, "bold"),
                  wraplength=1060, justify="left").pack(anchor="w", padx=10, pady=(2, 0))

        fbf = ttk.LabelFrame(self, text="Fretboard (lights up as the guitar plays; pink = chord root)")
        fbf.pack(fill="x", **pad)
        self.fb = tk.Canvas(fbf, width=FB_W, height=FB_H, bg=BG, highlightthickness=0)
        self.fb.pack(fill="x")

        tabf = ttk.LabelFrame(self, text="Tab (click to choose where Play starts)")
        tabf.pack(fill="both", expand=True, **pad)
        self.tab = tk.Canvas(tabf, height=TAB_H, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(tabf, orient="horizontal", command=self.tab.xview)
        self.tab.configure(xscrollcommand=sb.set)
        self.tab.pack(fill="both", expand=True)
        sb.pack(fill="x")
        self.tab.bind("<Button-1>", self._tab_click)

    def _style_changed(self, *_args):
        self.style_hint.set(STYLES[self.style_var.get()].description)

    def _slider(self, parent, label, lo, hi, col, default=None):
        ttk.Label(parent, text=label).grid(row=0, column=col * 2, sticky="w", padx=(0, 4))
        var = tk.DoubleVar(value=(lo + hi) / 4 if default is None else default)
        ttk.Scale(parent, from_=lo, to=hi, variable=var, length=150).grid(row=1, column=col * 2, padx=(0, 14))
        return var

    # ---------------------------------------------------------------- file actions
    def browse(self):
        self.update_idletasks()
        start = os.path.dirname(self.in_var.get().strip().strip('"')) or os.path.expanduser("~")
        try:
            path = filedialog.askopenfilename(parent=self, title="Choose a MIDI or audio file",
                                              initialdir=start, filetypes=FILETYPES)
        except Exception as exc:
            try:
                path = filedialog.askopenfilename(parent=self, title="Choose a MIDI or audio file")
            except Exception as exc2:
                messagebox.showerror("Guitar Humanizer", f"Could not open the file dialog:\n{exc}\n{exc2}\n\n"
                                     "You can paste the file path into the Input box instead.")
                return
        if path:
            self.in_var.set(path)
            self.status.set("Ready. Press 'Make it play like a guitarist'.")

    def _make_options(self):
        ks = {}
        for part in self.ks_var.get().replace(";", ",").split(","):
            part = part.strip()
            if not part:
                continue
            name, _, num = part.partition("=")
            if not num.strip().isdigit():
                raise ValueError(f"Bad keyswitch '{part}'. Use name=note, e.g. strum_down=24")
            ks[name.strip()] = int(num)
        bpm = float(self.bpm_var.get()) if self.bpm_var.get().strip() else None
        opts = Options(style=self.style_var.get(), mode=self.mode_var.get(),
                       chord_beats=float(self.chord_var.get()), bpm=bpm,
                       prefer_open=self.open_var.get(), keyswitches=ks,
                       follow_energy=self.energy_var.get(), variation=self.variation.get() / 100.0,
                       extended_chords=self.ext_var.get(), genre_chords=self.genre_var.get(),
                       audio_nudge=0 if self.nudge_var.get() == "auto" else int(self.nudge_var.get()[1]))
        if not self.use_style_defaults.get():
            opts.strum_ms = self.strum.get()
            opts.timing_ms = self.timing.get()
            opts.vel_var = self.velvar.get()
            opts.swing = self.swing.get() / 100.0
        return opts

    def convert(self):
        path = self.in_var.get().strip().strip('"').strip("'")   # "Copy as path" adds quotes
        self.in_var.set(path)
        if not path or not os.path.exists(path):
            messagebox.showwarning("Guitar Humanizer", "Choose an input file first (Browse, or paste its path).")
            return
        try:
            opts = self._make_options()
        except ValueError as exc:
            messagebox.showerror("Guitar Humanizer", str(exc))
            return
        self.stop()
        self.go_btn.state(["disabled"])
        self.status.set("Working... (audio files take a few seconds to analyse)")
        threading.Thread(target=self._work, args=(path, opts), daemon=True).start()

    def _work(self, path, opts):
        try:
            info = run(path, default_output_path(path), opts)
            assign_strings(info.result.notes)      # string/fret for every note (tab + fretboard)
            self.after(0, self._done, info)
        except Exception as exc:  # show any error in the window
            self.after(0, self._fail, str(exc))

    def _fail(self, msg):
        self.go_btn.state(["!disabled"])
        self.status.set("Failed.")
        messagebox.showerror("Guitar Humanizer", msg)

    def _done(self, info):
        self.go_btn.state(["!disabled"])
        self.run_info = info
        self.out_path = info.output_path
        self.audio = None                           # re-render sound for the new result
        self.cursor_beat = 0.0
        est = " (tempo estimated)" if info.bpm_estimated else ""
        extra = ""
        if info.audio_info:
            extra = (f"  |  audio: bar 1 starts at {max(0.0, info.audio_info.first_bar_sec):.2f} s, "
                     f"{info.audio_info.bars} bars (wrong? try 'Audio bar start')")
        self.status.set(f"Saved: {info.output_path}  |  {info.result.tempo_bpm:.0f} BPM{est}{extra}")
        self.chord_label.set("Chords: " + progression_text(info.result.chords) if info.result.chords else "")
        for b in (self.play_btn, self.save_btn, self.wav_btn):
            b.state(["!disabled"])
        self.notes_sorted = sorted((n for n in info.result.notes if n.string >= 0), key=lambda n: n.start)
        self.note_starts = [n.start for n in self.notes_sorted]
        self._draw_tab()
        self._set_playhead(0.0)
        self._light(0.0, idle=True)

    def open_folder(self):
        if not self.out_path:
            return
        folder = os.path.dirname(self.out_path)
        if sys.platform.startswith("win"):
            os.startfile(folder)
        elif sys.platform == "darwin":
            subprocess.run(["open", folder])
        else:
            subprocess.run(["xdg-open", folder])

    def save_midi(self):
        if not self.run_info:
            return
        base = os.path.splitext(os.path.basename(self.out_path or "guitar"))[0]
        path = filedialog.asksaveasfilename(parent=self, title="Save guitar MIDI", defaultextension=".mid",
                                            initialfile=base + ".mid", filetypes=[("MIDI file", "*.mid")])
        if not path:
            return
        write_guitar_midi(path, self.run_info)
        self.out_path = path
        self.status.set(f"Saved MIDI: {path}")

    # ---------------------------------------------------------------- sound
    def _ensure_audio(self):
        """Render the plucked-string preview once per result (runs in a worker thread)."""
        if self.audio is None:
            from guitarist import synth
            res = self.run_info.result
            self.audio = synth.render(res.notes, res.tempo_bpm)

    def play(self):
        if not self.run_info:
            return
        if not self.player.available():
            messagebox.showinfo("Guitar Humanizer", "No audio player found on this computer. Use Export WAV instead.")
            return
        self.stop()
        self.status.set("Rendering the guitar sound...")
        self.play_btn.state(["disabled"])
        threading.Thread(target=self._render_then_play, args=(self.cursor_beat,), daemon=True).start()

    def _render_then_play(self, start_beat):
        try:
            self._ensure_audio()
            from guitarist import synth
            bpm = self.run_info.result.tempo_bpm
            first = int(start_beat * 60.0 / bpm * synth.SR)
            clip = self.audio[first:]
            wav = os.path.join(tempfile.gettempdir(), "guitar_humanizer_preview.wav")
            synth.write_wav(wav, clip)
            self.after(0, self._start_play, wav, start_beat)
        except Exception as exc:
            self.after(0, self._play_failed, str(exc))

    def _play_failed(self, msg):
        self.play_btn.state(["!disabled"])
        self.status.set("Could not play.")
        messagebox.showerror("Guitar Humanizer", "Playing needs numpy and an audio output.\n\n" + msg)

    def _start_play(self, wav, start_beat):
        self.play_btn.state(["!disabled"])
        self.stop_btn.state(["!disabled"])
        try:
            self.player.start(wav)
        except Exception as exc:
            self._play_failed(str(exc))
            return
        self.play_from = start_beat
        self.play_t0 = time.time()
        self.playing = True
        self.status.set("Playing...  (click the tab to move, Stop to end)")
        self._tick()

    def _song_end_beat(self):
        notes = self.run_info.result.notes
        return max((n.start + n.dur for n in notes), default=0.0) + 1.0

    def _tick(self):
        if not self.playing:
            return
        bpm = self.run_info.result.tempo_bpm
        t = self.play_from + (time.time() - self.play_t0) * bpm / 60.0
        if t > self._song_end_beat() + 2.0:
            self.stop()
            self.status.set("Finished.")
            return
        self._set_playhead(t, follow=True)
        self._light(t)
        self.after(40, self._tick)

    def stop(self):
        was = self.playing
        self.playing = False
        self.player.stop()
        self.stop_btn.state(["disabled"])
        if self.run_info:
            self.play_btn.state(["!disabled"])
        if was:
            self.status.set("Stopped.")

    def export_wav(self):
        if not self.run_info:
            return
        base = os.path.splitext(os.path.basename(self.out_path or "guitar"))[0]
        path = filedialog.asksaveasfilename(parent=self, title="Export guitar preview as WAV",
                                            defaultextension=".wav", initialfile=base + ".wav",
                                            filetypes=[("WAV audio", "*.wav")])
        if not path:
            return
        self.status.set("Rendering WAV...")
        threading.Thread(target=self._export_work, args=(path,), daemon=True).start()

    def _export_work(self, path):
        try:
            self._ensure_audio()
            from guitarist import synth
            synth.write_wav(path, self.audio)
            self.after(0, self.status.set, f"Exported WAV: {path}")
        except Exception as exc:
            self.after(0, self._play_failed, str(exc))

    # ---------------------------------------------------------------- fretboard
    def _draw_fretboard_base(self):
        c = self.fb
        c.delete("all")
        c.create_rectangle(FB_LEFT, FB_TOP - 14, FB_RIGHT, FB_TOP + 5 * FB_GAP + 14, fill=WOOD, outline="")
        for f in range(FB_FRETS + 1):
            x = fret_x(f)
            c.create_line(x, FB_TOP - 14, x, FB_TOP + 5 * FB_GAP + 14,
                          fill="#d8dcf0" if f == 0 else FRET_C, width=5 if f == 0 else 2)
            if f and f <= FB_FRETS:
                c.create_text((fret_x(f - 1) + x) / 2, FB_TOP + 5 * FB_GAP + 28, text=str(f), fill="#6b7399",
                              font=("Segoe UI", 8))
        for f in INLAYS:
            c.create_oval(dot_x(f) - 4, fb_y(2.5) - 4, dot_x(f) + 4, fb_y(2.5) + 4, fill="#2c3260", outline="")
        c.create_oval(dot_x(12) - 4, fb_y(1.5) - 4, dot_x(12) + 4, fb_y(1.5) + 4, fill="#2c3260", outline="")
        c.create_oval(dot_x(12) - 4, fb_y(3.5) - 4, dot_x(12) + 4, fb_y(3.5) + 4, fill="#2c3260", outline="")
        for s in range(6):
            c.create_line(FB_LEFT - 50, fb_y(s), FB_RIGHT, fb_y(s), fill=STRING_C, width=1 + (5 - s) * 0.35)
            c.create_text(18, fb_y(s), text=STRING_NAMES[s], fill="#8b93b8", font=("Segoe UI", 10, "bold"))

    def _chord_root_at(self, beat):
        if not self.run_info:
            return None
        for sp in self.run_info.result.chords:
            if sp.start - 1e-6 <= beat < sp.end - 1e-6:
                return sp.root
        return None

    def _light(self, beat, idle=False):
        """Show the notes that are ringing at `beat` as dots on the neck."""
        c = self.fb
        c.delete("dot")
        if not self.notes_sorted:
            return
        if idle:   # before playing: show the first chord / note
            first = self.notes_sorted[0].start
            active = [n for n in self.notes_sorted[:12] if n.start - first < 0.3]
            beat = first
        else:
            lo = bisect.bisect_left(self.note_starts, beat - 2.0)
            hi = bisect.bisect_right(self.note_starts, beat)
            active = [n for n in self.notes_sorted[lo:hi] if beat < n.start + min(n.dur, 2.0)]
        by_string = {}
        for n in active:
            by_string[n.string] = n          # newest note on a string replaces the older one
        root = self._chord_root_at(beat)
        for s, n in by_string.items():
            if n.fret > FB_FRETS:
                continue
            x, y = dot_x(n.fret), fb_y(s)
            fresh = (beat - n.start) < 0.3 and not idle
            col = ROOT_C if root is not None and n.pitch % 12 == root else DOT_C
            c.create_oval(x - 13, y - 13, x + 13, y + 13, fill=col, outline="#ffffff" if fresh else "",
                          width=3 if fresh else 0, tags="dot")
            c.create_text(x, y, text=note_name(n.pitch), fill="#0b0e1f", font=("Segoe UI", 8, "bold"), tags="dot")

    # ---------------------------------------------------------------- tab
    def _draw_tab(self):
        c = self.tab
        c.delete("all")
        res = self.run_info.result
        bpb = self.run_info.source.beats_per_bar
        end = max([n.start + n.dur for n in res.notes] + [4.0]) + 2.0
        width = int(end * PX_PER_BEAT) + TAB_X0 + 60
        c.configure(scrollregion=(0, 0, width, TAB_H))
        # chord names above their bars
        for sp in res.chords:
            if sp.root is not None:
                from guitarist.voicings import chord_name
                c.create_text(TAB_X0 + sp.start * PX_PER_BEAT + 3, 12, text=chord_name(sp.root, sp.quality),
                              fill="#ffd166", anchor="w", font=("Segoe UI", 9, "bold"))
        b = 0.0
        while b <= end:
            x = TAB_X0 + b * PX_PER_BEAT
            on_bar = abs((b / bpb) - round(b / bpb)) < 1e-6
            c.create_line(x, tab_y(5) - 6 if on_bar else tab_y(5), x, tab_y(0) + 6 if on_bar else tab_y(0),
                          fill="#4a5385" if on_bar else "#242a4d")
            if on_bar:
                c.create_text(x + 3, 30, text=str(int(round(b / bpb)) + 1), fill="#6b7399", anchor="w",
                              font=("Segoe UI", 8))
            b += 1.0
        for s in range(6):
            c.create_line(TAB_X0 - 8, tab_y(s), width, tab_y(s), fill="#6e7699")
            c.create_text(14, tab_y(s), text=STRING_NAMES[s], fill="#8b93b8", font=("Segoe UI", 9, "bold"))
        for n in self.notes_sorted:
            x, y = TAB_X0 + n.start * PX_PER_BEAT, tab_y(n.string)
            txt = str(n.fret)
            w = 6 + 4 * len(txt)
            c.create_rectangle(x - w / 2, y - 8, x + w / 2, y + 8, fill=BG, outline="")
            c.create_text(x, y, text=txt, fill=TAB_NOTE, font=("Consolas", 9, "bold"))
        c.create_line(TAB_X0, 8, TAB_X0, TAB_H - 10, fill="#ff5fa8", width=2, tags="playhead")

    def _set_playhead(self, beat, follow=False):
        x = TAB_X0 + beat * PX_PER_BEAT
        self.tab.coords("playhead", x, 8, x, TAB_H - 10)
        if follow:
            region = self.tab.cget("scrollregion").split()
            total = float(region[2]) if len(region) == 4 else 1.0
            left, right = self.tab.xview()
            if x > right * total - 80 or x < left * total:
                self.tab.xview_moveto(max(0.0, (x - 140) / total))

    def _tab_click(self, event):
        if not self.run_info:
            return
        x = self.tab.canvasx(event.x)
        self.cursor_beat = max(0.0, (x - TAB_X0) / PX_PER_BEAT)
        self._set_playhead(self.cursor_beat)
        self._light(self.cursor_beat)
        if self.playing:
            self.play()


if __name__ == "__main__":
    App().mainloop()
