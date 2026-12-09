"""Guitar Humanizer GUI (Tkinter). Run:  python gui.py"""
import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from guitarist.engine import Options, progression_text
from guitarist.midi_io import read_midi
from guitarist.pipeline import default_output_path, run
from guitarist.styles import STYLES

FILETYPES = [
    ("MIDI or audio", ("*.mid", "*.midi", "*.wav", "*.mp3", "*.flac", "*.ogg", "*.m4a")),
    ("MIDI files", ("*.mid", "*.midi")),
    ("Audio files", ("*.wav", "*.mp3", "*.flac", "*.ogg", "*.m4a")),
    ("All files", "*.*"),
]
PX_PER_BEAT = 36
ROLL_H = 230
LOW, HIGH = 36, 92


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Guitar Humanizer")
        self.geometry("980x640")
        self.out_path = None
        self._build()

    def report_callback_exception(self, exc, val, tb):
        """The windowed .exe has no console, so show any hidden error in a message box."""
        import traceback
        text = "".join(traceback.format_exception(exc, val, tb))
        messagebox.showerror("Guitar Humanizer - error", text[-1500:])

    # ---------------------------------------------------------------- layout
    def _build(self):
        pad = {"padx": 8, "pady": 4}
        top = ttk.Frame(self)
        top.pack(fill="x", **pad)
        self.in_var = tk.StringVar()
        ttk.Label(top, text="Input (MIDI or audio):").pack(side="left")
        ttk.Entry(top, textvariable=self.in_var, width=60).pack(side="left", padx=6)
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
        ttk.Combobox(row, textvariable=self.style_var, values=list(STYLES), state="readonly",
                     width=18).grid(row=0, column=1, padx=6)
        ttk.Label(row, text="Mode").grid(row=0, column=2, sticky="w")
        ttk.Combobox(row, textvariable=self.mode_var, values=["rebuild", "humanize"], state="readonly",
                     width=10).grid(row=0, column=3, padx=6)
        ttk.Label(row, text="Beats per chord").grid(row=0, column=4, sticky="w")
        ttk.Combobox(row, textvariable=self.chord_var, values=["2", "4"], state="readonly",
                     width=4).grid(row=0, column=5, padx=6)
        ttk.Label(row, text="BPM (blank = auto)").grid(row=0, column=6, sticky="w")
        ttk.Entry(row, textvariable=self.bpm_var, width=7).grid(row=0, column=7, padx=6)
        ttk.Checkbutton(row, text="Prefer open chords", variable=self.open_var).grid(row=0, column=8, padx=6)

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

        ks = ttk.Frame(opt)
        ks.pack(fill="x", **pad)
        ttk.Label(ks, text="Keyswitches (optional), e.g. strum_down=24, strum_up=25, mute=26:").pack(side="left")
        ttk.Entry(ks, textvariable=self.ks_var, width=40).pack(side="left", padx=6)

        btns = ttk.Frame(self)
        btns.pack(fill="x", **pad)
        self.go_btn = ttk.Button(btns, text="Make it play like a guitarist", command=self.convert)
        self.go_btn.pack(side="left")
        ttk.Button(btns, text="Open output folder", command=self.open_folder).pack(side="left", padx=8)
        self.status = tk.StringVar(value="Pick a file to start.")
        ttk.Label(btns, textvariable=self.status).pack(side="left", padx=12)

        self.chord_label = tk.StringVar()
        ttk.Label(self, textvariable=self.chord_label, font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=10)

        prev = ttk.LabelFrame(self, text="Preview (gray = original, color = guitar version)")
        prev.pack(fill="both", expand=True, **pad)
        self.canvas = tk.Canvas(prev, height=ROLL_H, bg="#15181d", highlightthickness=0)
        sb = ttk.Scrollbar(prev, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(xscrollcommand=sb.set)
        self.canvas.pack(fill="both", expand=True)
        sb.pack(fill="x")

    def _slider(self, parent, label, lo, hi, col, default=None):
        ttk.Label(parent, text=label).grid(row=0, column=col * 2, sticky="w", padx=(0, 4))
        var = tk.DoubleVar(value=(lo + hi) / 4 if default is None else default)
        ttk.Scale(parent, from_=lo, to=hi, variable=var, length=150).grid(row=1, column=col * 2, padx=(0, 14))
        return var

    # ---------------------------------------------------------------- actions
    def browse(self):
        self.update_idletasks()
        start = os.path.dirname(self.in_var.get().strip().strip('"')) or os.path.expanduser("~")
        try:
            path = filedialog.askopenfilename(parent=self, title="Choose a MIDI or audio file",
                                              initialdir=start, filetypes=FILETYPES)
        except Exception as exc:  # fall back to a plain dialog if the typed list is rejected
            try:
                path = filedialog.askopenfilename(parent=self, title="Choose a MIDI or audio file")
            except Exception as exc2:
                messagebox.showerror("Guitar Humanizer", f"Could not open the file dialog:\n{exc}\n{exc2}\n\n"
                                     "You can paste the file path into the Input box instead.")
                return
        if path:
            self.in_var.set(path)
            self.status.set("Ready.")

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
                       follow_energy=self.energy_var.get(), variation=self.variation.get() / 100.0)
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
        self.go_btn.state(["disabled"])
        self.status.set("Working... (audio files can take a minute)")
        threading.Thread(target=self._work, args=(path, opts), daemon=True).start()

    def _work(self, path, opts):
        try:
            info = run(path, default_output_path(path), opts)
            self.after(0, self._done, info)
        except Exception as exc:  # show any error in the window
            self.after(0, self._fail, str(exc))

    def _fail(self, msg):
        self.go_btn.state(["!disabled"])
        self.status.set("Failed.")
        messagebox.showerror("Guitar Humanizer", msg)

    def _done(self, info):
        self.go_btn.state(["!disabled"])
        self.out_path = info.output_path
        est = " (tempo estimated)" if info.bpm_estimated else ""
        self.status.set(f"Saved: {info.output_path}  |  {info.result.tempo_bpm:.0f} BPM{est}")
        self.chord_label.set("Chords: " + progression_text(info.result.chords) if info.result.chords else "")
        self.draw(info)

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

    # ---------------------------------------------------------------- preview
    def draw(self, info):
        c = self.canvas
        c.delete("all")
        orig, new = info.source.notes, info.result.all_notes()
        end = max([n.start + n.dur for n in orig + new] + [4.0])
        width = int(end * PX_PER_BEAT) + 40
        c.configure(scrollregion=(0, 0, width, ROLL_H))
        bpb = info.source.beats_per_bar
        b = 0.0
        while b <= end:
            x = b * PX_PER_BEAT
            c.create_line(x, 0, x, ROLL_H, fill="#3a4250" if b % bpb == 0 else "#242a33")
            if b % bpb == 0:
                c.create_text(x + 3, 8, text=str(int(b / bpb) + 1), fill="#6b7686", anchor="w")
            b += 1
        row_h = (ROLL_H - 20) / (HIGH - LOW)

        def y(p):
            return 16 + (HIGH - max(LOW, min(HIGH, p))) * row_h

        for n in orig:
            c.create_rectangle(n.start * PX_PER_BEAT, y(n.pitch), (n.start + n.dur) * PX_PER_BEAT,
                               y(n.pitch) + row_h, fill="#59616e", outline="")
        for n in new:
            shade = 120 + int(n.vel * 1.0)
            c.create_rectangle(n.start * PX_PER_BEAT, y(n.pitch), (n.start + n.dur) * PX_PER_BEAT,
                               y(n.pitch) + row_h, fill=f"#{60:02x}{min(shade, 255):02x}{140:02x}", outline="")


if __name__ == "__main__":
    App().mainloop()
