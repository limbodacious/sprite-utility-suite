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


def _icon_path() -> Path:
    """Resolve the app icon, whether run from source or a PyInstaller exe."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    if hasattr(sys, "_MEIPASS"):
        return base / "spritesuite" / "assets" / "icon.ico"
    return Path(__file__).parent / "assets" / "icon.ico"


class App:
    def __init__(self, root: tk.Misc) -> None:
        self.root = root
        self.root.title("Sprite Utility Suite")
        self.root.geometry("880x640")
        self.root.minsize(760, 560)
        icon_path = _icon_path()
        if icon_path.is_file():
            self.root.iconbitmap(default=str(icon_path))

        self.settings = Settings.load()
        self.jobs: dict[str, Job] = {}
        self.job_rows: dict[str, dict] = {}
        self._msg_queue: "queue.Queue[tuple[str, object]]" = queue.Queue()
        self._worker: threading.Thread | None = None

        self._build_widgets()
        self._poll_queue()

        if not _DND_AVAILABLE:
            self._log(
                "Drag-and-drop support (tkinterdnd2) is not installed; "
                "use the Add File(s) / Add Folder(s) buttons instead. "
                "Run: pip install tkinterdnd2"
            )

    # ---------- UI construction ----------

    def _open_preferences(self) -> None:
        dialog = tk.Toplevel(self.root)
        dialog.title("Preferences")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        pad = dict(padx=10, pady=6)
        frame = ttk.Frame(dialog, padding=10)
        frame.grid(row=0, column=0, sticky="nsew")

        ttk.Label(frame, text="Default scale (%):").grid(row=0, column=0, sticky="w", **pad)
        scale_var = tk.StringVar(value=self.var_scale.get())
        ttk.Entry(frame, textvariable=scale_var, width=10).grid(row=0, column=1, **pad)

        ttk.Label(frame, text="Default new frame delay (ms):").grid(row=1, column=0, sticky="w", **pad)
        delay_var = tk.StringVar(value=self.var_delay.get())
        ttk.Entry(frame, textvariable=delay_var, width=10).grid(row=1, column=1, **pad)

        ttk.Label(frame, text="Default GIF speed multiplier:").grid(row=2, column=0, sticky="w", **pad)
        speed_var = tk.StringVar(value=self.var_speed.get())
        ttk.Entry(frame, textvariable=speed_var, width=10).grid(row=2, column=1, **pad)

        def _save() -> None:
            try:
                scale = float(scale_var.get())
                delay = int(float(delay_var.get()))
                speed = float(speed_var.get())
            except ValueError:
                messagebox.showerror("Preferences", "Scale, frame delay, and speed multiplier must be numbers.")
                return
            self.var_scale.set(str(scale))
            self.var_delay.set(str(delay))
            self.var_speed.set(str(speed))
            self.settings = self._collect_settings()
            self.settings.save()
            dialog.destroy()

        btns = ttk.Frame(frame)
        btns.grid(row=3, column=0, columnspan=2, pady=(8, 0))
        ttk.Button(btns, text="Save", command=_save).pack(side="left", padx=4)
        ttk.Button(btns, text="Cancel", command=dialog.destroy).pack(side="left", padx=4)

        dialog.bind("<Escape>", lambda e: dialog.destroy())

    def _build_widgets(self) -> None:
        root = self.root
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)

        # -- top: add-input controls --
        top = ttk.Frame(root, padding=(10, 10, 10, 0))
        top.grid(row=0, column=0, sticky="ew")
        ttk.Button(top, text="Add File(s)...", command=self._add_files).pack(side="left")
        ttk.Button(top, text="Add Folder...", command=self._add_folder).pack(side="left", padx=(6, 0))
        ttk.Button(top, text="Clear List", command=self._clear_jobs).pack(side="left", padx=(6, 0))
        ttk.Button(top, text="Settings...", command=self._open_preferences).pack(side="left", padx=(6, 0))
        hint = (
            "Drop PNGs / GIFs / folders of PNG frames here"
            if _DND_AVAILABLE
            else "A loose .png = single sprite, a .gif = existing animation, "
            "a folder of .png files = one animation's frames"
        )
        ttk.Label(top, text=hint, foreground="#666").pack(side="left", padx=(12, 0))

        # -- job list --
        mid = ttk.Frame(root, padding=(10, 8))
        mid.grid(row=1, column=0, sticky="nsew")
        mid.columnconfigure(0, weight=1)
        mid.rowconfigure(1, weight=1)

        header = ttk.Frame(mid)
        header.grid(row=0, column=0, sticky="ew")
        ttk.Label(header, text="Source", font=("TkDefaultFont", 9, "bold")).grid(
            row=0, column=0, sticky="w", padx=(4, 0)
        )
        ttk.Label(header, text="Detected as", width=18, font=("TkDefaultFont", 9, "bold")).grid(row=0, column=1)
        ttk.Label(header, text="Status", width=10, font=("TkDefaultFont", 9, "bold")).grid(row=0, column=2)
        ttk.Label(header, text="", width=22).grid(row=0, column=3)
        header.columnconfigure(0, weight=1)

        list_container = ttk.Frame(mid, relief="sunken", borderwidth=1)
        list_container.grid(row=1, column=0, sticky="nsew")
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

        def _bind_wheel(_e=None):
            self.list_canvas.bind_all("<MouseWheel>", _on_wheel)

        def _unbind_wheel(_e=None):
            self.list_canvas.unbind_all("<MouseWheel>")

        def _on_wheel(e):
            self.list_canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")

        self.list_canvas.bind("<Enter>", _bind_wheel)
        self.list_canvas.bind("<Leave>", _unbind_wheel)

        if _DND_AVAILABLE:
            self.list_canvas.drop_target_register(DND_FILES)
            self.list_canvas.dnd_bind("<<Drop>>", self._on_drop)

        # -- options --
        opts = ttk.LabelFrame(root, text="Options", padding=10)
        opts.grid(row=2, column=0, sticky="ew", padx=10)
        for c in range(6):
            opts.columnconfigure(c, weight=1)

        self.var_crop = tk.BooleanVar(value=self.settings.crop_enabled)
        ttk.Checkbutton(opts, text="Crop empty space (union across frames)", variable=self.var_crop).grid(
            row=0, column=0, columnspan=3, sticky="w"
        )

        ttk.Label(opts, text="Scale:").grid(row=1, column=0, sticky="w")
        self.var_scale = tk.StringVar(value=str(self.settings.scale_percent))
        ttk.Entry(opts, textvariable=self.var_scale, width=6).grid(row=1, column=1, sticky="w")
        ttk.Label(opts, text="%").grid(row=1, column=1, sticky="e")

        ttk.Label(opts, text="Resample:").grid(row=1, column=2, sticky="w")
        self.var_resample = tk.StringVar(value=self.settings.resample_method)
        ttk.Combobox(
            opts, textvariable=self.var_resample, values=list(core.RESAMPLE_METHODS), state="readonly", width=16
        ).grid(row=1, column=3, sticky="w")

        ttk.Label(opts, text="New frame delay (ms):").grid(row=2, column=0, sticky="w")
        self.var_delay = tk.StringVar(value=str(self.settings.frame_delay_ms))
        ttk.Entry(opts, textvariable=self.var_delay, width=6).grid(row=2, column=1, sticky="w")
        ttk.Label(opts, text="(used when assembling loose PNG frames)", foreground="#666").grid(
            row=2, column=2, columnspan=2, sticky="w"
        )

        ttk.Label(opts, text="GIF speed multiplier:").grid(row=3, column=0, sticky="w")
        self.var_speed = tk.StringVar(value=str(self.settings.speed_multiplier))
        ttk.Entry(opts, textvariable=self.var_speed, width=6).grid(row=3, column=1, sticky="w")
        ttk.Label(opts, text="(<1 = faster, >1 = slower; applies to existing GIF inputs)", foreground="#666").grid(
            row=3, column=2, columnspan=3, sticky="w"
        )

        ttk.Separator(opts, orient="horizontal").grid(row=4, column=0, columnspan=6, sticky="ew", pady=6)

        ttk.Label(opts, text="Output:").grid(row=5, column=0, sticky="w")
        self.var_output_mode = tk.StringVar(value=self.settings.output_mode)
        ttk.Radiobutton(opts, text="Alongside original", variable=self.var_output_mode, value="suffix").grid(
            row=5, column=1, sticky="w"
        )
        ttk.Radiobutton(opts, text="Folder:", variable=self.var_output_mode, value="folder").grid(
            row=5, column=2, sticky="w"
        )
        self.var_output_folder = tk.StringVar(value=self.settings.output_folder)
        ttk.Entry(opts, textvariable=self.var_output_folder, width=28).grid(row=5, column=3, sticky="w")
        ttk.Button(opts, text="Browse...", command=self._browse_output_folder).grid(row=5, column=4, sticky="w")

        ttk.Label(opts, text="Filename suffix:").grid(row=6, column=0, sticky="w")
        self.var_suffix = tk.StringVar(value=self.settings.output_suffix)
        ttk.Entry(opts, textvariable=self.var_suffix, width=14).grid(row=6, column=1, sticky="w")

        ttk.Separator(opts, orient="horizontal").grid(row=7, column=0, columnspan=6, sticky="ew", pady=6)

        self.var_run_fo = tk.BooleanVar(value=self.settings.run_fileoptimizer)
        ttk.Checkbutton(opts, text="Run FileOptimizer after processing", variable=self.var_run_fo).grid(
            row=8, column=0, columnspan=2, sticky="w"
        )
        self.var_fo_path = tk.StringVar(value=self.settings.fileoptimizer_path)
        ttk.Entry(opts, textvariable=self.var_fo_path, width=36).grid(row=8, column=2, columnspan=2, sticky="w")
        ttk.Button(opts, text="Browse...", command=self._browse_fileoptimizer).grid(row=8, column=4, sticky="w")

        ttk.Label(opts, text="Original file, after processing:").grid(row=9, column=0, columnspan=2, sticky="w")
        self.var_disposal = tk.StringVar(value=self.settings.disposal_mode)
        disp_frame = ttk.Frame(opts)
        disp_frame.grid(row=10, column=0, columnspan=5, sticky="w")
        for mode in DisposalMode:
            ttk.Radiobutton(disp_frame, text=mode.value, variable=self.var_disposal, value=mode.value).pack(
                side="left", padx=(0, 10)
            )

        # -- run + log --
        bottom = ttk.Frame(root, padding=10)
        bottom.grid(row=3, column=0, sticky="ew")
        bottom.columnconfigure(0, weight=1)

        self.run_button = ttk.Button(bottom, text="Run", command=self._start_run)
        self.run_button.grid(row=0, column=0, sticky="w")
        self.progress = ttk.Progressbar(bottom, mode="determinate")
        self.progress.grid(row=0, column=1, sticky="ew", padx=10)
        bottom.columnconfigure(1, weight=1)

        log_frame = ttk.Frame(root, padding=(10, 0, 10, 10))
        log_frame.grid(row=4, column=0, sticky="nsew")
        root.rowconfigure(4, weight=0)
        log_frame.columnconfigure(0, weight=1)
        self.log_text = tk.Text(log_frame, height=8, state="disabled", wrap="word")
        self.log_text.grid(row=0, column=0, sticky="ew")
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        log_scroll.grid(row=0, column=1, sticky="ns")

        root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---------- job list management ----------

    _STATUS_COLORS = {
        JobStatus.QUEUED: "#444444",
        JobStatus.RUNNING: "#0066cc",
        JobStatus.DONE: "#1a7f37",
        JobStatus.ERROR: "#c0392b",
        JobStatus.SKIPPED: "#888888",
    }

    def _add_paths(self, paths: list[str]) -> None:
        new_jobs, errors = build_jobs([Path(p) for p in paths])
        for job in new_jobs:
            key = str(job.source)
            self.jobs[key] = job
            self._add_row(job)
        for err in errors:
            self._log(err)

    def _add_row(self, job: Job) -> None:
        key = str(job.source)
        row = ttk.Frame(self.rows_frame)
        row.pack(fill="x", pady=1)
        row.columnconfigure(0, weight=1)

        name_lbl = ttk.Label(row, text=key, anchor="w")
        name_lbl.grid(row=0, column=0, sticky="ew", padx=(4, 2))
        type_lbl = ttk.Label(row, text=job.job_type.value, width=18, anchor="center")
        type_lbl.grid(row=0, column=1)
        status_lbl = ttk.Label(
            row, text=job.status.value, width=10, anchor="center", foreground=self._STATUS_COLORS[job.status]
        )
        status_lbl.grid(row=0, column=2)
        action_frame = ttk.Frame(row, width=170)
        action_frame.grid(row=0, column=3, sticky="e", padx=(2, 4))
        action_frame.grid_propagate(False)
        remove_btn = ttk.Button(action_frame, text="Remove", width=8, command=lambda: self._remove_job(key))
        remove_btn.pack(side="right")

        self.job_rows[key] = {
            "frame": row,
            "status": status_lbl,
            "action_frame": action_frame,
            "adjust_button": None,
        }

    def _remove_job(self, key: str) -> None:
        row = self.job_rows.pop(key, None)
        if row is not None:
            row["frame"].destroy()
        self.jobs.pop(key, None)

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
        for row in self.job_rows.values():
            row["frame"].destroy()
        self.job_rows.clear()
        self.jobs.clear()

    def _browse_output_folder(self) -> None:
        path = filedialog.askdirectory(title="Select output folder")
        if path:
            self.var_output_folder.set(path)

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
            messagebox.showwarning("Sprite Utility Suite", "Choose an output folder, or switch to 'Alongside original'.")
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
                        self._update_adjust_button(source, row, status)
                elif kind == "progress":
                    self.progress.step(payload)
                elif kind == "done":
                    self.run_button.configure(state="normal")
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
                text="Adjust Speed",
                width=12,
                command=lambda p=job.output_path: self._open_speed_dialog(p),
            )
            btn.pack(side="right", padx=(0, 4))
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
    if _DND_AVAILABLE:
        root = TkinterDnD.Tk()
    else:
        root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
