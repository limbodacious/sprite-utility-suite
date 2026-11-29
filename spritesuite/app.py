"""Qt (PySide6) GUI for Sprite Utility Suite.

Look and helpers follow the vgmtrans-to-fl app: Fusion style that follows the
Windows light/dark setting, page title + gray subtitle, rounded cards, link
buttons, and one primary button bottom-right. See DESIGN.md.
"""
from __future__ import annotations

import html
import os
import queue
import shlex
import subprocess
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QFont, QFontMetrics, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QDoubleSpinBox,
                               QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton, QRadioButton, QScrollArea, QSizePolicy,
                               QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from . import core, fileoptimizer
from .config import Settings
from .disposal import DisposalMode
from .jobs import Job, JobStatus, JobType, build_jobs
from .pipeline import run_job
from .speed_dialog import SpeedAdjustDialog

APP_NAME = "Sprite Utility Suite"
FILEOPTIMIZER_URL = "https://nikkhokkho.sourceforge.io/?page=FileOptimizer"
GREEN, ORANGE, RED, GREY = "#2e7d32", "#b26a00", "#c62828", "#8a8f98"

STYLE = """
QWidget { font-size: 10pt; }
QListWidget#steps { border: none; padding: 14px 0; outline: 0; }
QListWidget#steps::item { padding: 10px 14px; border-radius: 6px; margin: 2px 8px; }
QListWidget#steps::item:selected { background: palette(highlight); color: palette(highlighted-text); }
QListWidget#queue { outline: 0; }
QListWidget#queue::item { border-bottom: 1px solid palette(mid); }
QListWidget#queue::item:selected { background: transparent; }
QLabel#title { font-size: 18pt; font-weight: 600; }
QLabel#subtitle, QLabel#muted { color: palette(placeholder-text); }
QLabel#big { font-size: 12.5pt; }
QLabel#preview { background: palette(base); border: 1px solid palette(mid); border-radius: 8px; }
QFrame#card { border: 1px solid palette(mid); border-radius: 8px; }
QPushButton { padding: 6px 14px; }
QPushButton#primary { font-weight: 600; padding: 9px 22px; }
QPushButton#link { border: none; background: transparent; color: palette(link); padding: 2px 0;
                   text-align: left; }
QPushButton#link:hover { text-decoration: underline; }
QLineEdit { padding: 6px 8px; }
QSpinBox, QDoubleSpinBox { padding: 4px 6px; }
"""


# ---------------------------------------------------------------- helpers

def _icon_path() -> Path:
    """Resolve the app icon, whether run from source or a PyInstaller exe."""
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "spritesuite" / "assets" / "icon.ico"
    return Path(__file__).parent / "assets" / "icon.ico"


def open_path(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


def show_in_folder(path: Path) -> None:
    if sys.platform == "win32" and path.is_file():
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    else:
        open_path(path if path.is_dir() else path.parent)


def label(text: str = "", obj: str | None = None, wrap: bool = True) -> QLabel:
    lbl = QLabel(text)
    lbl.setWordWrap(wrap)
    lbl.setTextFormat(Qt.RichText)
    lbl.setOpenExternalLinks(True)
    lbl.setTextInteractionFlags(Qt.TextBrowserInteraction)
    if obj:
        lbl.setObjectName(obj)
    return lbl


def button(text: str, on_click=None, primary: bool = False, link: bool = False, tip: str | None = None) -> QPushButton:
    b = QPushButton(text)
    if primary:
        b.setObjectName("primary")
    if link:
        b.setObjectName("link")
        b.setCursor(Qt.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    if on_click:
        b.clicked.connect(on_click)
    return b


def card(*items, obj: str = "card") -> QFrame:
    frame = QFrame()
    frame.setObjectName(obj)
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setSpacing(8)
    for w in items:
        if isinstance(w, QWidget):
            lay.addWidget(w)
        elif w is not None:
            lay.addLayout(w)
    return frame


def hrow(*widgets, stretch: bool = True) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setSpacing(8)
    for w in widgets:
        if w == "stretch":
            lay.addStretch(1)
        elif isinstance(w, QWidget):
            lay.addWidget(w)
        elif w is not None:
            lay.addLayout(w)
    if stretch:
        lay.addStretch(1)
    return lay


def status_icon(status: JobStatus) -> str:
    text, color, word = {
        JobStatus.QUEUED: ("○", GREY, "Waiting"),
        JobStatus.RUNNING: ("○", ORANGE, "Working..."),
        JobStatus.DONE: ("✓", GREEN, "Done"),
        JobStatus.ERROR: ("!", RED, "Failed"),
        JobStatus.SKIPPED: ("○", GREY, "Skipped"),
    }[status]
    return (f"<span style='color:{color}; font-weight:700'>{text}</span>"
            f"&nbsp;&nbsp;<span style='color:{color}'>{word}</span>")


def kind_text(job: Job) -> str:
    if job.job_type is JobType.SINGLE_PNG:
        return "Sprite"
    if job.job_type is JobType.GIF:
        return "GIF"
    try:
        n = sum(1 for p in job.source.iterdir() if p.is_file() and p.suffix.lower() == ".png")
    except OSError:
        n = 0
    return f"{n} frame{'' if n == 1 else 's'}"


def result_text(job: Job) -> str:
    """What the user got, e.g. 'walk_processed.gif  ·  64×64, 4 frames, 12 KB'."""
    try:
        from PIL import Image

        with Image.open(job.output_path) as im:
            w, h = im.size
            frames = getattr(im, "n_frames", 1)
        kb = max(1, round(job.output_path.stat().st_size / 1024))
    except (OSError, ValueError):
        return job.output_path.name if job.output_path else ""
    parts = [f"{w}×{h}"]
    if frames > 1:
        parts.append(f"{frames} frames")
    parts.append(f"{kb} KB")
    return f"{job.output_path.name}  ·  " + ", ".join(parts)


class ElideLabel(QLabel):
    """One-line gray label that ends in "..." instead of cutting a word in half."""

    def __init__(self, text: str = "", color: str | None = None) -> None:
        super().__init__()
        self.setObjectName("muted")
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._full = text
        self._color = color

    def set(self, text: str, color: str | None = None) -> None:
        self._full, self._color = text, color
        self.setToolTip(text)
        self._update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update()

    def _update(self) -> None:
        shown = QFontMetrics(self.font()).elidedText(self._full, Qt.ElideRight, max(0, self.width()))
        self.setStyleSheet(f"color: {self._color};" if self._color else "")
        self.setText(shown)


class Page(QWidget):
    def __init__(self, title: str, subtitle: str = "", scroll: bool = False) -> None:
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(30, 26, 30, 20)
        outer.setSpacing(6)
        self.title = label(title, "title")
        self.subtitle = label(subtitle, "subtitle")
        outer.addWidget(self.title)
        outer.addWidget(self.subtitle)
        outer.addSpacing(12)
        self.body = QVBoxLayout()
        self.body.setSpacing(12)
        if scroll:  # tall pages scroll instead of squashing their widgets
            inner = QWidget()
            self.body.setContentsMargins(0, 0, 8, 0)
            inner.setLayout(self.body)
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setFrameShape(QFrame.NoFrame)
            area.setWidget(inner)
            outer.addWidget(area, 1)
        else:
            outer.addLayout(self.body, 1)
        self.footer = QHBoxLayout()
        self.footer.setSpacing(8)
        outer.addLayout(self.footer)


# ---------------------------------------------------------------- queue rows

class JobRow(QWidget):
    """One sprite in the queue: name, a gray detail line, kind, status and actions."""

    def __init__(self, job: Job, on_remove, on_adjust) -> None:
        super().__init__()
        self.job = job
        lay = QGridLayout(self)
        lay.setContentsMargins(4, 8, 4, 8)
        lay.setHorizontalSpacing(16)
        lay.setVerticalSpacing(2)
        self.name = QLabel(job.source.name)
        self.detail = ElideLabel()
        self.detail.set(str(job.source.parent))
        self.kind = label(kind_text(job), "muted")
        self.kind.setFixedWidth(70)
        self.kind.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.status = label(status_icon(job.status))
        self.status.setFixedWidth(110)
        self.show_btn = button("Show", lambda: show_in_folder(self.job.output_path), link=True)
        self.adjust = button("Adjust speed", lambda: on_adjust(self.job), link=True)
        self.remove = button("Remove", lambda: on_remove(self.job), link=True)
        # Fixed widths keep every row's columns lined up, shown or hidden.
        for b in (self.show_btn, self.adjust):
            b.setFixedWidth(b.sizeHint().width())
            policy = b.sizePolicy()
            policy.setRetainSizeWhenHidden(True)
            b.setSizePolicy(policy)
            b.hide()

        lay.addWidget(self.name, 0, 0)
        lay.addWidget(self.detail, 1, 0)
        lay.addWidget(self.kind, 0, 1, 2, 1)
        lay.addWidget(self.status, 0, 2, 2, 1)
        lay.addWidget(self.show_btn, 0, 3, 2, 1)
        lay.addWidget(self.adjust, 0, 4, 2, 1)
        lay.addWidget(self.remove, 0, 5, 2, 1)
        lay.setColumnStretch(0, 1)

    def refresh(self) -> None:
        job = self.job
        self.status.setText(status_icon(job.status))
        done = job.status is JobStatus.DONE and job.output_path is not None
        if done:
            self.detail.set(result_text(job))
        elif job.status is JobStatus.ERROR:
            self.detail.set(job.message, RED)
        self.show_btn.setVisible(done)
        self.adjust.setVisible(done and job.output_path.suffix.lower() == ".gif")
        self.remove.setEnabled(job.status is not JobStatus.RUNNING)


# ---------------------------------------------------------------- pages

class SpritesPage(Page):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__("Clean up sprites",
                         "Drop PNGs, GIFs or folders of PNG frames. Each one is cropped, scaled and saved.")
        self.win = win
        s = win.settings

        # queue card
        self.count = label("<b>Your sprites</b>")
        self.clear_btn = button("Clear list", self.win.clear_jobs, link=True)
        head = hrow(self.count, self.clear_btn, "stretch", button("Add files...", self.win.add_files),
                    button("Add folder...", self.win.add_folder), stretch=False)
        self.list = QListWidget()
        self.list.setObjectName("queue")
        self.list.setSelectionMode(QListWidget.NoSelection)
        self.list.setFocusPolicy(Qt.NoFocus)
        self.empty = label(
            "<p style='font-size:12.5pt'>Drop sprites here</p>"
            "<p>A <b>.png</b> file is one sprite. A <b>.gif</b> is an animation.<br>"
            "A <b>folder</b> of .png files becomes one animation, in filename order.</p>", "muted")
        self.empty.setAlignment(Qt.AlignCenter)
        self.list_stack = QStackedWidget()
        self.list_stack.addWidget(self.empty)
        self.list_stack.addWidget(self.list)
        self.list_stack.setMinimumHeight(170)
        self.body.addWidget(card(head, self.list_stack), 1)

        # options card
        self.crop = QCheckBox("Crop empty space")
        self.crop.setChecked(s.crop_enabled)
        self.scale = QSpinBox()
        self.scale.setRange(1, 10000)
        self.scale.setSuffix(" %")
        self.scale.setValue(round(s.scale_percent))
        self.delay = QDoubleSpinBox()
        self.delay.setRange(core.MIN_DELAY_MS, 10000)
        self.delay.setDecimals(1)
        self.delay.setSingleStep(33.3)
        self.delay.setSuffix(" ms")
        self.delay.setValue(max(core.MIN_DELAY_MS, float(s.frame_delay_ms)))
        self.speed = QDoubleSpinBox()
        self.speed.setRange(0.05, 20)
        self.speed.setSingleStep(0.25)
        self.speed.setDecimals(2)
        self.speed.setSuffix(" ×")
        self.speed.setValue(s.speed_multiplier)
        options = hrow(self.crop, QLabel("   Scale"), self.scale, QLabel("   Frame delay"), self.delay,
                       QLabel("   GIF delay"), self.speed)
        self.body.addWidget(card(
            options,
            label("Frame delay is used when a folder of PNGs becomes a GIF; 33.3 ms = 30 fps "
                  "(66.7 ms = 15 fps). "
                  "GIF delay changes an existing GIF: 0.5 × plays twice as fast.", "muted")))

        # details (log), closed by default
        self.log_toggle = button("", self.toggle_log, link=True)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFont(QFont("Consolas", 9))
        self.log.setFixedHeight(110)
        self.log.hide()
        self.log_lines = 0
        log_card = card(hrow(self.log_toggle), self.log)
        log_card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.body.addWidget(log_card)
        self._update_log_toggle()

        # footer
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        self.progress.hide()
        self.summary = label("", "muted")
        self.run_btn = button("Run", self.win.start_run, primary=True)
        self.run_btn.setDefault(True)
        self.footer.addWidget(self.summary, 1)
        self.footer.addWidget(button("Settings", lambda: self.win.go(1)))
        self.footer.addWidget(self.run_btn)
        self.body.addWidget(self.progress)

    def toggle_log(self) -> None:
        self.log.setVisible(not self.log.isVisible())
        self._update_log_toggle()

    def _update_log_toggle(self) -> None:
        arrow = "▾" if self.log.isVisible() else "▸"
        verb = "Hide" if self.log.isVisible() else "Show"
        n = f" ({self.log_lines} lines)" if self.log_lines else ""
        self.log_toggle.setText(f"{arrow} {verb} details{n}")

    def append_log(self, message: str) -> None:
        self.log.appendPlainText(message)
        self.log_lines += 1
        self._update_log_toggle()


class SettingsPage(Page):
    """Things you set once. Every change is saved right away."""

    def __init__(self, win: "MainWindow") -> None:
        super().__init__("Settings", "Changes are saved right away.", scroll=True)
        self.win = win
        s = win.settings

        # where results go
        self.next_to = QRadioButton("Next to the original")
        self.in_folder = QRadioButton("In this folder:")
        (self.in_folder if s.output_mode == "folder" else self.next_to).setChecked(True)
        self.folder = QLineEdit(s.output_folder)
        self.folder.setPlaceholderText("Pick a folder")
        self.suffix = QLineEdit(s.output_suffix)
        self.suffix.setFixedWidth(160)
        out_grid = QGridLayout()
        out_grid.setHorizontalSpacing(8)
        out_grid.addWidget(self.next_to, 0, 0, 1, 3)
        out_grid.addWidget(self.in_folder, 1, 0)
        out_grid.addWidget(self.folder, 1, 1)
        out_grid.addWidget(button("Browse...", self.browse_folder), 1, 2)
        out_grid.addWidget(QLabel("Add to file name:"), 2, 0)
        out_grid.addLayout(hrow(self.suffix, label("Leave empty to replace the original.", "muted", wrap=False)), 2, 1, 1, 2)
        out_grid.setColumnStretch(1, 1)
        self.body.addWidget(card(label("<b>Save results</b>"), out_grid))

        # originals
        self.disposal = QButtonGroup(self)
        orig = QVBoxLayout()
        orig.setSpacing(4)
        for mode in DisposalMode:
            rb = QRadioButton(mode.value)
            rb.setProperty("mode", mode.value)
            rb.setChecked(mode.value == s.disposal_mode)
            self.disposal.addButton(rb)
            orig.addWidget(rb)
        self.body.addWidget(card(label("<b>Original files after processing</b>"), orig))

        # scaling + FileOptimizer
        self.resample = QComboBox()
        self.resample.addItems(list(core.RESAMPLE_METHODS))
        self.resample.setCurrentText(s.resample_method)
        self.run_fo = QCheckBox("Run FileOptimizer after each batch")
        self.run_fo.setChecked(s.run_fileoptimizer)
        self.fo_path = QLineEdit(s.fileoptimizer_path)
        self.fo_path.setPlaceholderText("FileOptimizer64.exe")
        self.body.addWidget(card(
            label("<b>Scaling</b>"),
            hrow(QLabel("Resample method:"), self.resample,
                 label("Nearest Neighbor keeps pixel art sharp.", "muted", wrap=False)),
        ))
        self.body.addWidget(card(
            label("<b>FileOptimizer</b> (optional)"),
            hrow(self.run_fo),
            hrow(self.fo_path, button("Browse...", self.browse_fo), stretch=False),
            label(f"Not installed? <a href='{FILEOPTIMIZER_URL}'>Download FileOptimizer</a>.", "muted"),
        ))
        self.body.addStretch(1)
        self.footer.addWidget(button("← Back", lambda: self.win.go(0)))
        self.footer.addStretch(1)

        for w in (self.next_to, self.in_folder, self.run_fo):
            w.toggled.connect(self.save)
        for w in (self.folder, self.suffix, self.fo_path):
            w.editingFinished.connect(self.save)
        self.resample.currentIndexChanged.connect(self.save)
        self.disposal.buttonToggled.connect(lambda *_: self.save())

    def browse_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Pick the output folder", self.folder.text())
        if path:
            self.folder.setText(path)
            self.in_folder.setChecked(True)
            self.save()

    def browse_fo(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Find FileOptimizer", "", "Programs (*.exe)")
        if path:
            self.fo_path.setText(path)
            self.run_fo.setChecked(True)
            self.save()

    def save(self) -> None:
        self.win.save_settings()


# ---------------------------------------------------------------- window

class MainWindow(QMainWindow):
    STEPS = ["Sprites", "Settings"]

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1000, 700)
        self.setMinimumSize(820, 600)
        self.setAcceptDrops(True)

        self.settings = Settings.load()
        self.jobs: dict[str, Job] = {}
        self.rows: dict[str, tuple[QListWidgetItem, JobRow]] = {}
        self._msg_queue: "queue.Queue[tuple[str, object]]" = queue.Queue()
        self._worker: threading.Thread | None = None
        self._ready = False

        central = QWidget()
        lay = QHBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.steps = QListWidget()
        self.steps.setObjectName("steps")
        self.steps.setFixedWidth(200)
        self.steps.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.steps.setFocusPolicy(Qt.NoFocus)
        for s in self.STEPS:
            self.steps.addItem(QListWidgetItem(s))
        self.steps.currentRowChanged.connect(self.go)
        line = QFrame()
        line.setFrameShape(QFrame.VLine)
        line.setFrameShadow(QFrame.Sunken)
        self.stack = QStackedWidget()
        self.sprites = SpritesPage(self)
        self.settings_page = SettingsPage(self)
        self.stack.addWidget(self.sprites)
        self.stack.addWidget(self.settings_page)
        lay.addWidget(self.steps)
        lay.addWidget(line)
        lay.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.start_run)
        self._poll = QTimer(self)
        self._poll.timeout.connect(self._poll_queue)
        self._poll.start(100)

        self._ready = True
        self.go(0)

    # -- navigation --
    def go(self, i: int) -> None:
        self.steps.blockSignals(True)
        self.steps.setCurrentRow(i)
        self.steps.blockSignals(False)
        self.stack.setCurrentIndex(i)
        self.refresh()

    # -- settings --
    def collect_settings(self) -> Settings:
        sp, st = self.sprites, self.settings_page
        checked = st.disposal.checkedButton()
        return Settings(
            fileoptimizer_path=st.fo_path.text().strip(),
            fileoptimizer_extra_args=self.settings.fileoptimizer_extra_args,
            run_fileoptimizer=st.run_fo.isChecked(),
            scale_percent=sp.scale.value(),
            resample_method=st.resample.currentText(),
            crop_enabled=sp.crop.isChecked(),
            frame_delay_ms=round(sp.delay.value(), 1),
            speed_multiplier=round(sp.speed.value(), 2),
            output_mode="folder" if st.in_folder.isChecked() else "suffix",
            output_folder=st.folder.text().strip(),
            output_suffix=st.suffix.text(),
            disposal_mode=checked.property("mode") if checked else DisposalMode.RECYCLE.value,
        )

    def save_settings(self) -> None:
        if not self._ready:  # widgets fire change signals while pages are being built
            return
        self.settings = self.collect_settings()
        self.settings.save()
        self.refresh()

    # -- queue --
    def add_paths(self, paths: list[str]) -> None:
        new_jobs, errors = build_jobs([Path(p) for p in paths])
        for job in new_jobs:
            key = str(job.source)
            if key in self.jobs:
                continue
            self.jobs[key] = job
            row = JobRow(job, self.remove_job, self.open_speed_dialog)
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, row.sizeHint().height()))
            self.sprites.list.addItem(item)
            self.sprites.list.setItemWidget(item, row)
            self.rows[key] = (item, row)
        for err in errors:
            self.log(err)
        if errors:
            self.sprites.log.show()
            self.sprites._update_log_toggle()
        self.refresh()

    def remove_job(self, job: Job) -> None:
        if job.status is JobStatus.RUNNING:
            return
        key = str(job.source)
        item, _ = self.rows.pop(key)
        self.sprites.list.takeItem(self.sprites.list.row(item))
        self.jobs.pop(key, None)
        self.refresh()

    def clear_jobs(self) -> None:
        if self.running():
            return
        self.sprites.list.clear()
        self.rows.clear()
        self.jobs.clear()
        self.refresh()

    def add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Pick PNG or GIF files", "", "Sprites (*.png *.gif)")
        if paths:
            self.add_paths(paths)

    def add_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Pick a folder of PNG frames")
        if path:
            self.add_paths([path])

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.go(0)
            self.add_paths(paths)

    def refresh(self) -> None:
        sp = self.sprites
        sp.list_stack.setCurrentIndex(1 if self.jobs else 0)
        sp.clear_btn.setVisible(bool(self.jobs))
        n_all = len(self.jobs)
        sp.count.setText(f"<b>Your sprites</b> ({n_all})" if n_all else "<b>Your sprites</b>")
        todo = sum(1 for j in self.jobs.values() if j.status is not JobStatus.DONE)
        running = self.running()
        sp.run_btn.setText("Working..." if running else
                           (f"Run {todo} sprite{'' if todo == 1 else 's'} →" if todo else "Run →"))
        sp.run_btn.setEnabled(bool(todo) and not running)

        s = self.settings
        if s.output_mode == "folder" and s.output_folder:
            where = f"Saves to <b>{html.escape(s.output_folder)}</b>"
        else:
            where = "Saves next to the originals"
        originals = {
            DisposalMode.RECYCLE.value: "originals go to the Recycle Bin",
            DisposalMode.DELETE.value: "originals are <b>deleted permanently</b>",
            DisposalMode.NONE.value: "originals are kept",
        }.get(s.disposal_mode, "originals are kept")
        sp.summary.setText(f"{where}; {originals}.")

    # -- running --
    def running(self) -> bool:
        return bool(self._worker and self._worker.is_alive())

    def start_run(self) -> None:
        if self.running():
            return
        job_list = [j for j in self.jobs.values() if j.status is not JobStatus.DONE]
        if not job_list:
            return
        self.save_settings()
        s = self.settings
        if s.output_mode == "folder" and not s.output_folder:
            QMessageBox.warning(self, APP_NAME, "Pick an output folder in Settings, or save next to the originals.")
            self.go(1)
            return
        if s.disposal_mode == DisposalMode.DELETE.value:
            answer = QMessageBox.question(
                self, "Delete originals?",
                f"The original files of {len(job_list)} sprite(s) will be deleted permanently, "
                "not sent to the Recycle Bin. Continue?")
            if answer != QMessageBox.Yes:
                return
        self.sprites.progress.setRange(0, len(job_list))
        self.sprites.progress.setValue(0)
        self.sprites.progress.show()
        self._worker = threading.Thread(target=self._run_jobs_thread, args=(job_list, s), daemon=True)
        self._worker.start()
        self.refresh()

    def _run_jobs_thread(self, job_list: list[Job], settings: Settings) -> None:
        output_paths = []
        for job in job_list:
            self._msg_queue.put(("status", str(job.source)))
            try:
                run_job(job, settings, log=lambda m: self._msg_queue.put(("log", m)))
                if job.status is JobStatus.DONE and job.output_path is not None:
                    output_paths.append(job.output_path)
            except Exception:
                pass  # status/message already captured on the job by run_job
            self._msg_queue.put(("status", str(job.source)))
            self._msg_queue.put(("progress", 1))

        if settings.run_fileoptimizer and output_paths:
            if fileoptimizer.is_configured(settings.fileoptimizer_path):
                extra_args = shlex.split(settings.fileoptimizer_extra_args) if settings.fileoptimizer_extra_args else None
                try:
                    fileoptimizer.run(settings.fileoptimizer_path, output_paths, extra_args=extra_args)
                    self._msg_queue.put(("log", f"FileOptimizer shrank {len(output_paths)} file(s)."))
                except fileoptimizer.FileOptimizerError as exc:
                    self._msg_queue.put(("log", f"FileOptimizer failed; files are kept as they were. {exc}"))
            else:
                self._msg_queue.put(("log", "FileOptimizer isn't set up, so that step was skipped."))
        self._msg_queue.put(("done", None))

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self._msg_queue.get_nowait()
                if kind == "log":
                    self.log(payload)
                elif kind == "status":
                    entry = self.rows.get(payload)
                    if entry:
                        entry[1].refresh()
                elif kind == "progress":
                    bar = self.sprites.progress
                    bar.setValue(min(bar.maximum(), bar.value() + payload))
                elif kind == "done":
                    self.sprites.progress.hide()  # the rows now show each result
                    self.refresh()
        except queue.Empty:
            pass

    def open_speed_dialog(self, job: Job) -> None:
        path = job.output_path
        if path is None or not path.is_file():
            QMessageBox.warning(self, "Adjust speed", f"This file no longer exists:\n{path}")
            return
        SpeedAdjustDialog(self, path, on_saved=lambda ms: (
            self.log(f"Saved {path.name} at {ms} ms per frame."), self.rows[str(job.source)][1].refresh())
        ).exec()

    def log(self, message: str) -> None:
        self.sprites.append_log(message)

    def closeEvent(self, event) -> None:
        self.save_settings()
        super().closeEvent(event)


def make_app(argv: list[str]) -> QApplication:
    if sys.platform == "win32":
        try:  # own taskbar icon instead of Python's
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("sprite-utility-suite.app")
        except (AttributeError, OSError):
            pass
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    icon = _icon_path()
    if icon.is_file():
        app.setWindowIcon(QIcon(str(icon)))
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(STYLE)
    return app


def main() -> None:
    app = make_app(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
