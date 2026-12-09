"""Play a WAV file without extra dependencies: winsound on Windows, afplay / paplay / aplay elsewhere."""
from __future__ import annotations

import shutil
import subprocess
import sys


class Player:
    def __init__(self):
        self.proc = None

    def available(self) -> bool:
        if sys.platform.startswith("win") or sys.platform == "darwin":
            return True
        return any(shutil.which(c) for c in ("paplay", "aplay", "ffplay"))

    def start(self, wav_path: str) -> None:
        self.stop()
        if sys.platform.startswith("win"):
            import winsound
            winsound.PlaySound(wav_path, winsound.SND_FILENAME | winsound.SND_ASYNC)
            return
        if sys.platform == "darwin":
            cmd = ["afplay", wav_path]
        elif shutil.which("paplay"):
            cmd = ["paplay", wav_path]
        elif shutil.which("aplay"):
            cmd = ["aplay", "-q", wav_path]
        elif shutil.which("ffplay"):
            cmd = ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", wav_path]
        else:
            raise RuntimeError("No audio player found on this system.")
        self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def stop(self) -> None:
        if sys.platform.startswith("win"):
            try:
                import winsound
                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass
        if self.proc is not None:
            try:
                self.proc.terminate()
            except Exception:
                pass
            self.proc = None
