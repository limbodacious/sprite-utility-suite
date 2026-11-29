"""Live-preview dialog for re-timing an already-saved GIF.

Opened from a "Done" job's Adjust Speed button. Loads the GIF that was just
written, loops it in a small preview, and lets the user drag a slider to pick
a new uniform frame delay - the preview updates in real time as they drag.
Save re-writes the same GIF file with that delay.
"""
from __future__ import annotations

from pathlib import Path
from tkinter import Toplevel, Label, Misc
from tkinter import ttk
from typing import Callable

from PIL import Image, ImageTk

from . import core

_PREVIEW_MAX_SIDE = 320
_DELAY_MIN = core.MIN_DELAY_MS
_DELAY_MAX = 1000


class SpeedAdjustDialog(Toplevel):
    def __init__(self, parent: Misc, gif_path: Path, on_saved: Callable[[int], None] | None = None) -> None:
        super().__init__(parent)
        self.title(f"Adjust Speed - {gif_path.name}")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self._gif_path = gif_path
        self._on_saved = on_saved
        self._after_id: str | None = None
        self._frame_index = 0

        fs = core.load_gif(gif_path)
        self._frames = fs.frames
        self._loop = fs.loop
        durations = fs.durations_ms or [100]
        initial_delay = max(_DELAY_MIN, min(_DELAY_MAX, round(sum(durations) / len(durations))))
        self._delay_ms = initial_delay

        self._photo_frames = self._build_preview_frames(self._frames)

        container = ttk.Frame(self, padding=12)
        container.pack(fill="both", expand=True)

        self._preview_label = Label(container, background="#2b2b2b")
        self._preview_label.pack()

        self._readout = ttk.Label(container, text=self._delay_text())
        self._readout.pack(pady=(8, 0))

        self._scale = ttk.Scale(
            container,
            from_=_DELAY_MIN,
            to=_DELAY_MAX,
            orient="horizontal",
            length=280,
            command=self._on_slider_move,
        )
        self._scale.set(initial_delay)
        self._scale.pack(fill="x", pady=(4, 10))

        btns = ttk.Frame(container)
        btns.pack()
        ttk.Button(btns, text="Save", command=self._save).pack(side="left", padx=4)
        ttk.Button(btns, text="Cancel", command=self._close).pack(side="left", padx=4)

        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<Escape>", lambda e: self._close())

        self._animate()

    def _delay_text(self) -> str:
        return f"New frame delay: {self._delay_ms} ms"

    def _build_preview_frames(self, frames: list[Image.Image]) -> list[ImageTk.PhotoImage]:
        if not frames:
            return []
        w, h = frames[0].size
        factor = _PREVIEW_MAX_SIDE / max(w, h)
        new_size = (max(1, round(w * factor)), max(1, round(h * factor)))
        return [ImageTk.PhotoImage(f.resize(new_size, Image.NEAREST)) for f in frames]

    def _animate(self) -> None:
        if not self._photo_frames:
            return
        self._preview_label.configure(image=self._photo_frames[self._frame_index])
        self._frame_index = (self._frame_index + 1) % len(self._photo_frames)
        self._after_id = self.after(self._delay_ms, self._animate)

    def _on_slider_move(self, value: str) -> None:
        # GIF delays are stored in 1/100s units, so round to the nearest
        # 10ms - anything finer would silently get truncated on save anyway.
        rounded = round(float(value) / 10) * 10
        self._delay_ms = max(_DELAY_MIN, min(_DELAY_MAX, rounded))
        self._readout.configure(text=self._delay_text())

    def _save(self) -> None:
        durations = [self._delay_ms] * len(self._frames)
        core.save_gif(self._frames, durations, self._gif_path, loop=self._loop)
        if self._on_saved:
            self._on_saved(self._delay_ms)
        self._close()

    def _close(self) -> None:
        if self._after_id is not None:
            self.after_cancel(self._after_id)
            self._after_id = None
        self.destroy()
