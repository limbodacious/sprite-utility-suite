"""Live-preview dialog for re-timing an already-saved GIF.

The GIF loops in a preview while you drag a slider to pick one uniform
frame delay. Save rewrites the same GIF file with that delay.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from PIL import Image
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget

from . import core

_PREVIEW_MAX_SIDE = 320
_DELAY_MIN = core.MIN_DELAY_MS
_DELAY_MAX = 1000


def _to_pixmap(frame: Image.Image) -> QPixmap:
    rgba = frame.convert("RGBA")
    qimg = QImage(rgba.tobytes("raw", "RGBA"), rgba.width, rgba.height, QImage.Format_RGBA8888)
    return QPixmap.fromImage(qimg.copy())  # copy: the bytes buffer is temporary


class SpeedAdjustDialog(QDialog):
    def __init__(self, parent: QWidget | None, gif_path: Path, on_saved: Callable[[int], None] | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Adjust speed - {gif_path.name}")
        self.setModal(True)

        self._gif_path = gif_path
        self._on_saved = on_saved
        self._frame_index = 0

        fs = core.load_gif(gif_path)
        self._frames = fs.frames
        self._loop = fs.loop
        durations = fs.durations_ms or [100]
        self._delay_ms = max(_DELAY_MIN, min(_DELAY_MAX, round(sum(durations) / len(durations))))

        self._pixmaps = self._build_preview_frames(self._frames)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 16)
        lay.setSpacing(8)

        self._preview = QLabel()
        self._preview.setObjectName("preview")
        self._preview.setAlignment(Qt.AlignCenter)
        self._preview.setMinimumSize(_PREVIEW_MAX_SIDE + 16, _PREVIEW_MAX_SIDE + 16)
        lay.addWidget(self._preview)

        self._readout = QLabel(self._delay_text())
        self._readout.setObjectName("big")
        self._readout.setAlignment(Qt.AlignCenter)
        lay.addWidget(self._readout)

        self._slider = QSlider(Qt.Horizontal)
        self._slider.setRange(_DELAY_MIN, _DELAY_MAX)
        self._slider.setSingleStep(10)
        self._slider.setPageStep(50)
        self._slider.setValue(self._delay_ms)
        self._slider.valueChanged.connect(lambda v: self._on_slider_move(str(v)))
        lay.addWidget(self._slider)

        hint = QLabel("Left is faster, right is slower. Every frame gets the same delay.")
        hint.setObjectName("subtitle")
        hint.setAlignment(Qt.AlignCenter)
        lay.addWidget(hint)
        lay.addSpacing(8)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Save")
        save.setObjectName("primary")
        save.setDefault(True)
        save.clicked.connect(self._save)
        btns.addWidget(cancel)
        btns.addWidget(save)
        lay.addLayout(btns)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._animate)
        self.finished.connect(lambda _: self._timer.stop())
        self._animate()

    def _delay_text(self) -> str:
        return f"{self._delay_ms} ms per frame"

    def _build_preview_frames(self, frames: list[Image.Image]) -> list[QPixmap]:
        if not frames:
            return []
        w, h = frames[0].size
        factor = _PREVIEW_MAX_SIDE / max(w, h)
        new_size = (max(1, round(w * factor)), max(1, round(h * factor)))
        return [_to_pixmap(f.resize(new_size, Image.NEAREST)) for f in frames]

    def _animate(self) -> None:
        if not self._pixmaps:
            return
        self._preview.setPixmap(self._pixmaps[self._frame_index])
        self._frame_index = (self._frame_index + 1) % len(self._pixmaps)
        self._timer.start(self._delay_ms)

    def _on_slider_move(self, value: str) -> None:
        # GIF delays are stored in 1/100s units, so round to the nearest
        # 10ms - anything finer would silently get truncated on save anyway.
        rounded = round(float(value) / 10) * 10
        self._delay_ms = max(_DELAY_MIN, min(_DELAY_MAX, rounded))
        self._readout.setText(self._delay_text())

    def _save(self) -> None:
        durations = [self._delay_ms] * len(self._frames)
        core.save_gif(self._frames, durations, self._gif_path, loop=self._loop)
        if self._on_saved:
            self._on_saved(self._delay_ms)
        self.accept()

    def _close(self) -> None:
        self.reject()
