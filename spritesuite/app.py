"""Tkinter GUI for Sprite Utility Suite."""
from __future__ import annotations

import queue
import shlex
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import core, fileoptimizer
from .config import Settings
from .disposal import DisposalMode
from .jobs import Job, JobStatus, JobType, build_jobs
from .pipeline import run_job
from .speed_dialog import SpeedAdjustDialog

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD

    _DND_AVAILABLE = True
except ImportError:
    _DND_AVAILABLE = False

MUTED = "#6b6b6b"


def _icon_path() -> Path:
    """Resolve the app icon, whether run from source or a PyInstaller exe."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    if hasattr(sys, "_MEIPASS"):
        return base / "spritesuite" / "assets" / "icon.ico"
    return Path(__file__).parent / "assets" / "icon.ico"


def _enable_sharp_text() -> None:
    """Tell Windows we handle display scaling ourselves, so text isn't
    bitmap-stretched (blurry) on 125%/150% screens. Must run before Tk starts."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass


class App:
    def __init__(self, root: tk.Misc) -> None:
        self.root = root
        # Tk scaling is pixels per point; 96 DPI (100%) = 1.333. Layout sizes
        # below are written for 100% and multiplied by this factor.
        self._ui_scale = max(1.0, float(root.tk.call("tk", "scaling")) / (96 / 72))
        self.root.title("Sprite Utility Suite")
        self.root.geometry(f"{self._px(820)}x{self._px(600)}")
        self.root.minsize(self._px(640), self._px(480))
        icon_path = _icon_path()
        if icon_path.is_file():
            self.root.iconbitmap(default=str(icon_path))

        self.settings = Settings.load()
        self.jobs: dict[str, Job] = {}
        self.job_rows: dict[str, dict] = {}
        self._msg_queue: "queue.Queue[tuple[str, object]]" = queue.Queue()
        self._worker: threading.Thread | None = None

        self._create_vars()
        self._create_styles()
        self._build_widgets()
        self._poll_queue()

        if not _DND_AVAILABLE:
            self._log(
                "Drag-and-drop support (tkinterdnd2) is not installed; "
                "use the Add files / Add folder buttons instead. "
                "Run: pip install tkinterdnd2"
            )

    def _px(self, n: float) -> int:
        return round(n * self._ui_scale)

    # ---------- UI construction ----------

    def _create_vars(self) -> None:
        s = self.settings
        self.var_crop = tk.BooleanVar(value=s.crop_enabled)
        self.var_scale = tk.StringVar(value=f"{s.scale_percent:g}")
        self.var_delay = tk.StringVar(value=str(s.frame_delay_ms))
        self.var_speed = tk.StringVar(value=f"{s.speed_multiplier:g}")
        self.var_resample = tk.StringVar(value=s.resample_method)
        self.var_output_mode = tk.StringVar(value=s.output_mode)
        self.var_output_folder = tk.StringVar(value=s.output_folder)
        self.var_suffix = tk.StringVar(value=s.output_suffix)
        self.var_run_fo = tk.BooleanVar(value=s.run_fileoptimizer)
        self.var_fo_path = tk.StringVar(value=s.fileoptimizer_path)
        self.var_disposal = tk.StringVar(value=s.disposal_mode)

    def _create_styles(self) -> None:
        style = ttk.Style(self.root)
        style.configure("Row.TFrame", background="white")
        style.configure("Row.TLabel", background="white")
        style.configure("Muted.Row.TLabel", background="white", foreground=MUTED, font=("Segoe UI", 9))
        style.configure("Run.TButton", font=("Segoe UI", 10, "bold"), padding=(self._px(16), self._px(4)))

    def _open_preferences(self) -> None:
        """Everything you set once and rarely touch lives here, not on the main window."""
        prefs_vars = [
            self.var_resample, self.var_output_mode, self.var_output_folder, self.var_suffix,
            self.var_run_fo, self.var_fo_path, self.var_disposal,
        ]
        snapshot = [v.get() for v in prefs_vars]

        dialog = tk.Toplevel(self.root)
        dialog.title("Settings")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        p8, p16 = self._px(8), self._px(16)
        frame = ttk.Frame(dialog, padding=p16)
        frame.grid(row=0, column=0, sticky="nsew")
        frame.columnconfigure(1, weight=1)

        def section(row: int, text: str) -> None:
            ttk.Label(frame, text=text, font=("Segoe UI", 9, "bold")).grid(
                row=row, column=0, columnspan=3, sticky="w", pady=(p16 if row else 0, 4)
            )

        section(0, "Save results")
        ttk.Radiobutton(frame, text="Next to the original", variable=self.var_output_mode, value="suffix").grid(
            row=1, column=0, columnspan=3, sticky="w"
        )
        ttk.Radiobutton(frame, text="In this folder:", variable=self.var_output_mode, value="folder").grid(
            row=2, column=0, sticky="w"
        )
        ttk.Entry(frame, textvariable=self.var_output_folder, width=36).grid(row=2, column=1, sticky="ew", padx=p8)
        ttk.Button(frame, text="Browse...", command=self._browse_output_folder).grid(row=2, column=2)
        ttk.Label(frame, text="Add to file name:").grid(row=3, column=0, sticky="w", pady=(p8, 0))
        ttk.Entry(frame, textvariable=self.var_suffix, width=16).grid(row=3, column=1, sticky="w", padx=p8, pady=(p8, 0))

        section(4, "Original files after processing")
        for i, mode in enumerate(DisposalMode):
            ttk.Radiobutton(frame, text=mode.value, variable=self.var_disposal, value=mode.value).grid(
                row=5 + i, column=0, columnspan=3, sticky="w"
            )

        section(8, "Scaling")
        ttk.Label(frame, text="Resample method:").grid(row=9, column=0, sticky="w")
        ttk.Combobox(
            frame, textvariable=self.var_resample, values=list(core.RESAMPLE_METHODS), state="readonly", width=18
        ).grid(row=9, column=1, sticky="w", padx=p8)

        section(10, "FileOptimizer")
        ttk.Checkbutton(frame, text="Run FileOptimizer after each batch", variable=self.var_run_fo).grid(
            row=11, column=0, columnspan=3, sticky="w"
        )
        ttk.Label(frame, text="FileOptimizer64.exe:").grid(row=12, column=0, sticky="w")
        ttk.Entry(frame, textvariable=self.var_fo_path, width=36).grid(row=12, column=1, sticky="ew", padx=p8)
        ttk.Button(frame, text="Browse...", command=self._browse_fileoptimizer).grid(row=12, column=2)

        def _save() -> None:
            self.settings = self._collect_settings()
            self.settings.save()
            dialog.destroy()

        def _cancel() -> None:
            for var, value in zip(prefs_vars, snapshot):
                var.set(value)
            dialog.destroy()

        btns = ttk.Frame(frame)
        btns.grid(row=13, column=0, columnspan=3, sticky="e", pady=(p16 + p8, 0))
        ttk.Button(btns, text="Cancel", command=_cancel).pack(side="right")
        ttk.Button(btns, text="Save", command=_save).pack(side="right", padx=(0, p8))

        dialog.protocol("WM_DELETE_WINDOW", _cancel)
        dialog.bind("<Escape>", lambda e: _cancel())

    def _build_widgets(self) -> None:
        root = self.root
        p4, p8, p16 = self._px(4), self._px(8), self._px(16)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)  # the job list gets all spare height

        # -- toolbar --
        top = ttk.Frame(root, padding=(p16, p16, p16, p8))
        top.grid(row=0, column=0, sticky="ew")
        ttk.Button(top, text="Add files...", command=self._add_files).pack(side="left")
        ttk.Button(top, text="Add folder...", command=self._add_folder).pack(side="left", padx=(p8, 0))
        ttk.Button(top, text="Clear list", command=self._clear_jobs).pack(side="left", padx=(p8, 0))
        ttk.Button(top, text="Settings...", command=self._open_preferences).pack(side="right")

        # -- job list (the main thing on screen) --
        mid = ttk.Frame(root, padding=(p16, 0))
        mid.grid(row=1, column=0, sticky="nsew")
        mid.columnconfigure(0, weight=1)
        mid.rowconfigure(0, weight=1)

        list_container = ttk.Frame(mid, relief="solid", borderwidth=1)
        list_container.grid(row=0, column=0, sticky="nsew")
        list_container.columnconfigure(0, weight=1)
        list_container.rowconfigure(0, weight=1)

        self.list_canvas = tk.Canvas(list_container, highlightthickness=0, background="white")
        self.list_canvas.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(list_container, orient="vertical", command=self.list_canvas.yview)
        self.list_canvas.configure(yscrollcommand=scroll.set)
        scroll.grid(row=0, column=1, sticky="ns")

        self.rows_frame = ttk.Frame(self.list_canvas)
        self._rows_window = self.list_canvas.create_window((0, 0), window=self.rows_frame, anchor="nw")
        self.rows_frame.bind(
            "<Configure>", lambda e: self.list_canvas.configure(scrollregion=self.list_canvas.bbox("all"))
        )
        self.list_canvas.bind(
            "<Configure>", lambda e: self.list_canvas.itemconfigure(self._rows_window, width=e.width)
        )

        drop_line = "Drop sprites here" if _DND_AVAILABLE else "Add sprites with the buttons above"
        self.empty_state = tk.Label(
            self.list_canvas,
            text=f"{drop_line}\n\n"
            "A .png file is one sprite.  A .gif is an animation.\n"
            "A folder of .png files becomes one animation, in filename order.",
            background="white",
            foreground=MUTED,
            font=("Segoe UI", 10),
            justify="center",
        )
        self.empty_state.place(relx=0.5, rely=0.5, anchor="center")

        def _bind_wheel(_e=None):
            self.list_canvas.bind_all("<MouseWheel>", _on_wheel)

        def _unbind_wheel(_e=None):
            self.list_canvas.unbind_all("<MouseWheel>")

        def _on_wheel(e):
            self.list_canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")

        self.list_canvas.bind("<Enter>", _bind_wheel)
        self.list_canvas.bind("<Leave>", _unbind_wheel)

        if _DND_AVAILABLE:
            for target in (self.list_canvas, self.empty_state):
                target.drop_target_register(DND_FILES)
                target.dnd_bind("<<Drop>>", self._on_drop)

        # -- per-run options: one compact row --
        opts = ttk.Frame(root, padding=(p16, p8, p16, 0))
        opts.grid(row=2, column=0, sticky="ew")
        ttk.Checkbutton(opts, text="Crop empty space", variable=self.var_crop).pack(side="left")

        def field(label: str, var: tk.StringVar, unit: str) -> None:
            ttk.Label(opts, text=label).pack(side="left", padx=(p16 + p8, p4))
            ttk.Entry(opts, textvariable=var, width=6, justify="right").pack(side="left")
            ttk.Label(opts, text=unit, foreground=MUTED).pack(side="left", padx=(p4, 0))

        field("Scale", self.var_scale, "%")
        field("Frame delay", self.var_delay, "ms (PNG folders)")
        field("GIF delay", self.var_speed, "× (0.5 = twice as fast)")

        # -- run bar --
        bottom = ttk.Frame(root, padding=(p16, p16, p16, p8))
        bottom.grid(row=3, column=0, sticky="ew")
        bottom.columnconfigure(1, weight=1)
        self.run_button = ttk.Button(bottom, text="Run", style="Run.TButton", default="active", command=self._start_run)
        root.bind("<Control-Return>", lambda e: self._start_run())
        self.run_button.grid(row=0, column=0, sticky="w")
        self.progress = ttk.Progressbar(bottom, mode="determinate")
        self.progress.grid(row=0, column=1, sticky="ew", padx=(p16, 0))
        self.summary = ttk.Label(bottom, foreground=MUTED)
        self.summary.grid(row=1, column=0, columnspan=2, sticky="w", pady=(p8, 0))
        for var in (self.var_output_mode, self.var_output_folder, self.var_disposal):
            var.trace_add("write", lambda *_: self._update_summary())
        self._update_summary()

        # -- log: short; it only matters after a run --
        log_frame = ttk.Frame(root, padding=(p16, 0, p16, p16))
        log_frame.grid(row=4, column=0, sticky="ew")
        log_frame.columnconfigure(0, weight=1)
        self.log_text = tk.Text(log_frame, height=3, state="disabled", wrap="word", font=("Segoe UI", 9))
        self.log_text.grid(row=0, column=0, sticky="ew")
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        log_scroll.grid(row=0, column=1, sticky="ns")

        root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _update_summary(self) -> None:
        """One honest line saying where results go and what happens to the
        originals, since those settings now live in the Settings dialog."""
        if self.var_output_mode.get() == "folder" and self.var_output_folder.get().strip():
            where = f"Saves to {self.var_output_folder.get().strip()}"
        else:
            where = "Saves next to the originals"
        originals = {
            DisposalMode.RECYCLE.value: "originals go to the Recycle Bin",
            DisposalMode.DELETE.value: "originals are deleted permanently",
            DisposalMode.NONE.value: "originals are kept",
        }.get(self.var_disposal.get(), "originals are kept")
        self.summary.configure(text=f"{where}; {originals}. Change this in Settings.")

    # ---------- job list management ----------

    _STATUS_COLORS = {
        JobStatus.QUEUED: "#444444",
        JobStatus.RUNNING: "#0066cc",
        JobStatus.DONE: "#1a7f37",
        JobStatus.ERROR: "#c0392b",
        JobStatus.SKIPPED: "#888888",
    }

    def _refresh_empty_state(self) -> None:
        if self.jobs:
            self.empty_state.place_forget()
        else:
            self.empty_state.place(relx=0.5, rely=0.5, anchor="center")

    def _add_paths(self, paths: list[str]) -> None:
        new_jobs, errors = build_jobs([Path(p) for p in paths])
        for job in new_jobs:
            key = str(job.source)
            if key in self.jobs:
                continue
            self.jobs[key] = job
            self._add_row(job)
        for err in errors:
            self._log(err)
        self._refresh_empty_state()
        self._refresh_run_button()

    @staticmethod
    def _kind_text(job: Job) -> str:
        if job.job_type is JobType.SINGLE_PNG:
            return "Sprite"
        if job.job_type is JobType.GIF:
            return "GIF"
        try:
            n = sum(1 for p in job.source.iterdir() if p.is_file() and p.suffix.lower() == ".png")
        except OSError:
            n = 0
        return f"{n} frame{'' if n == 1 else 's'}"

    @staticmethod
    def _result_text(job: Job) -> str:
        """What the user got, e.g. '64×64, 4 frames, 12 KB'."""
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

    def _add_row(self, job: Job) -> None:
        key = str(job.source)
        p4, p8 = self._px(4), self._px(8)
        row = ttk.Frame(self.rows_frame, style="Row.TFrame", padding=(p8, p8 - 2))
        row.pack(fill="x")
        row.columnconfigure(0, weight=1)

        name_lbl = ttk.Label(row, text=job.source.name, style="Row.TLabel", font=("Segoe UI", 10))
        name_lbl.grid(row=0, column=0, sticky="w")
        detail_lbl = ttk.Label(row, text=str(job.source.parent), style="Muted.Row.TLabel")
        detail_lbl.grid(row=1, column=0, sticky="w")
        ttk.Label(row, text=self._kind_text(job), style="Muted.Row.TLabel", width=10, anchor="e").grid(
            row=0, column=1, rowspan=2, padx=(p8, p8)
        )
        status_lbl = ttk.Label(
            row, text=job.status.value, style="Row.TLabel", width=12, anchor="w",
            foreground=self._STATUS_COLORS[job.status],
        )
        status_lbl.grid(row=0, column=2, rowspan=2, padx=(p8, p8))
        action_frame = ttk.Frame(row, style="Row.TFrame")
        action_frame.grid(row=0, column=3, rowspan=2, sticky="e")
        # Reserve the Adjust-speed slot on every row so columns line up.
        action_frame.columnconfigure(0, minsize=self._px(128))
        remove_btn = ttk.Button(action_frame, text="Remove", command=lambda: self._remove_job(key))
        remove_btn.grid(row=0, column=1)
        sep = ttk.Separator(self.rows_frame, orient="horizontal")
        sep.pack(fill="x")

        self.job_rows[key] = {
            "frame": row,
            "separator": sep,
            "status": status_lbl,
            "detail": detail_lbl,
            "action_frame": action_frame,
            "remove_button": remove_btn,
            "adjust_button": None,
        }

    def _update_row_result(self, source: str, row: dict, status: JobStatus) -> None:
        job = self.jobs.get(source)
        if job is None:
            return
        if status is JobStatus.DONE and job.output_path is not None:
            row["detail"].configure(text=self._result_text(job), style="Muted.Row.TLabel", foreground="")
        elif status is JobStatus.ERROR:
            message = job.message if len(job.message) <= 140 else job.message[:137] + "..."
            row["detail"].configure(text=message, foreground=self._STATUS_COLORS[JobStatus.ERROR])

    def _refresh_run_button(self) -> None:
        n = sum(1 for j in self.jobs.values() if j.status is not JobStatus.DONE)
        self.run_button.configure(text=f"Run {n} job{'' if n == 1 else 's'}" if n else "Run")

    def _remove_job(self, key: str) -> None:
        row = self.job_rows.pop(key, None)
        if row is not None:
            row["frame"].destroy()
            row["separator"].destroy()
        self.jobs.pop(key, None)
        self._refresh_empty_state()
        self._refresh_run_button()

    def _add_files(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Select PNG or GIF file(s)",
            filetypes=[("Sprite images", "*.png *.gif"), ("All files", "*.*")],
        )
        if paths:
            self._add_paths(list(paths))

    def _add_folder(self) -> None:
        path = filedialog.askdirectory(title="Select a folder of PNG frames")
        if path:
            self._add_paths([path])

    def _on_drop(self, event) -> None:
        paths = self.root.tk.splitlist(event.data)
        self._add_paths(list(paths))

    def _clear_jobs(self) -> None:
        if self._worker and self._worker.is_alive():
            return
        for row in self.job_rows.values():
            row["frame"].destroy()
            row["separator"].destroy()
        self.job_rows.clear()
        self.jobs.clear()
        self._refresh_empty_state()
        self._refresh_run_button()

    def _browse_output_folder(self) -> None:
        path = filedialog.askdirectory(title="Select output folder")
        if path:
            self.var_output_folder.set(path)
            self.var_output_mode.set("folder")

    def _browse_fileoptimizer(self) -> None:
        path = filedialog.askopenfilename(
            title="Locate FileOptimizer executable", filetypes=[("Executable", "*.exe"), ("All files", "*.*")]
        )
        if path:
            self.var_fo_path.set(path)

    # ---------- settings <-> widgets ----------

    def _collect_settings(self) -> Settings:
        def _float(var: tk.StringVar, default: float) -> float:
            try:
                return float(var.get())
            except ValueError:
                return default

        def _int(var: tk.StringVar, default: int) -> int:
            try:
                return int(float(var.get()))
            except ValueError:
                return default

        return Settings(
            fileoptimizer_path=self.var_fo_path.get().strip(),
            fileoptimizer_extra_args=self.settings.fileoptimizer_extra_args,
            run_fileoptimizer=self.var_run_fo.get(),
            scale_percent=_float(self.var_scale, 100),
            resample_method=self.var_resample.get(),
            crop_enabled=self.var_crop.get(),
            frame_delay_ms=_int(self.var_delay, 100),
            speed_multiplier=_float(self.var_speed, 1.0),
            output_mode=self.var_output_mode.get(),
            output_folder=self.var_output_folder.get().strip(),
            output_suffix=self.var_suffix.get(),
            disposal_mode=self.var_disposal.get(),
        )

    # ---------- run pipeline ----------

    def _start_run(self) -> None:
        if self._worker and self._worker.is_alive():
            return
        if not self.jobs:
            messagebox.showinfo("Sprite Utility Suite", "Add at least one PNG, GIF, or folder of frames first.")
            return

        job_list = [j for j in self.jobs.values() if j.status is not JobStatus.DONE]
        if not job_list:
            messagebox.showinfo("Sprite Utility Suite", "Everything in the list has already been processed.")
            return

        settings = self._collect_settings()
        if settings.output_mode == "folder" and not settings.output_folder:
            messagebox.showwarning(
                "Sprite Utility Suite", "Choose an output folder in Settings, or save next to the originals."
            )
            return
        if settings.disposal_mode == DisposalMode.DELETE.value:
            if not messagebox.askyesno(
                "Confirm permanent delete",
                "Original files will be permanently deleted (not sent to the Recycle Bin). Continue?",
            ):
                return

        self.settings = settings
        settings.save()

        self.progress.configure(maximum=len(job_list), value=0)
        self.run_button.configure(state="disabled")

        self._worker = threading.Thread(target=self._run_jobs_thread, args=(job_list, settings), daemon=True)
        self._worker.start()

    def _run_jobs_thread(self, job_list: list[Job], settings: Settings) -> None:
        output_paths = []
        for job in job_list:
            self._msg_queue.put(("status", (str(job.source), JobStatus.RUNNING)))
            try:
                run_job(job, settings, log=lambda m: self._msg_queue.put(("log", m)))
                if job.status is JobStatus.DONE and job.output_path is not None:
                    output_paths.append(job.output_path)
            except Exception:
                pass  # status/message already captured on the job by run_job
            self._msg_queue.put(("status", (str(job.source), job.status)))
            self._msg_queue.put(("progress", 1))

        if settings.run_fileoptimizer and output_paths:
            if fileoptimizer.is_configured(settings.fileoptimizer_path):
                extra_args = shlex.split(settings.fileoptimizer_extra_args) if settings.fileoptimizer_extra_args else None
                try:
                    fileoptimizer.run(settings.fileoptimizer_path, output_paths, extra_args=extra_args)
                    self._msg_queue.put(("log", f"[Batch] optimized {len(output_paths)} file(s) with FileOptimizer"))
                except fileoptimizer.FileOptimizerError as exc:
                    self._msg_queue.put(("log", f"[Batch] FileOptimizer step failed (output kept as-is): {exc}"))
            else:
                self._msg_queue.put(("log", "[Batch] FileOptimizer not configured/found, skipping optimization"))

        self._msg_queue.put(("done", None))

    # ---------- thread-safe UI updates ----------

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self._msg_queue.get_nowait()
                if kind == "log":
                    self._log(payload)
                elif kind == "status":
                    source, status = payload
                    row = self.job_rows.get(source)
                    if row is not None:
                        row["status"].configure(text=status.value, foreground=self._STATUS_COLORS[status])
                        self._update_row_result(source, row, status)
                        self._update_adjust_button(source, row, status)
                elif kind == "progress":
                    # step() wraps to 0 at the maximum, so set the value directly.
                    self.progress.configure(value=min(self.progress["maximum"], self.progress["value"] + payload))
                elif kind == "done":
                    self.run_button.configure(state="normal")
                    self._refresh_run_button()
        except queue.Empty:
            pass
        self.root.after(100, self._poll_queue)

    def _update_adjust_button(self, source: str, row: dict, status: JobStatus) -> None:
        job = self.jobs.get(source)
        is_animated_output = (
            status is JobStatus.DONE
            and job is not None
            and job.output_path is not None
            and job.output_path.suffix.lower() == ".gif"
        )
        if is_animated_output and row["adjust_button"] is None:
            btn = ttk.Button(
                row["action_frame"],
                text="Adjust speed...",
                command=lambda p=job.output_path: self._open_speed_dialog(p),
            )
            btn.grid(row=0, column=0, sticky="e", padx=(0, self._px(8)))
            row["adjust_button"] = btn
        elif not is_animated_output and row["adjust_button"] is not None:
            row["adjust_button"].destroy()
            row["adjust_button"] = None

    def _open_speed_dialog(self, gif_path: Path) -> None:
        if not gif_path.is_file():
            messagebox.showerror("Adjust Speed", f"File no longer exists:\n{gif_path}")
            return
        SpeedAdjustDialog(
            self.root,
            gif_path,
            on_saved=lambda ms: self._log(f"Saved new frame delay ({ms} ms) -> {gif_path}"),
        )

    def _log(self, message: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", message + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _on_close(self) -> None:
        self.settings = self._collect_settings()
        self.settings.save()
        self.root.destroy()


def main() -> None:
    _enable_sharp_text()
    if _DND_AVAILABLE:
        root = TkinterDnD.Tk()
    else:
        root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
