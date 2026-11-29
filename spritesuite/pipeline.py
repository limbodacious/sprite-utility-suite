"""Runs a single Job end-to-end: load -> crop -> scale -> assemble/save ->
FileOptimizer -> dispose of the original. No Tkinter imports here, so it can
run in a background thread or be unit tested headlessly.
"""
from __future__ import annotations

import os
import shlex
import tempfile
from pathlib import Path
from typing import Callable

from . import core
from .config import Settings
from .disposal import DisposalMode, dispose
from .jobs import Job, JobStatus, JobType

Logger = Callable[[str], None]


def _resolve_output_path(job: Job, settings: Settings, extension: str) -> Path:
    stem = job.source.stem if job.job_type != JobType.PNG_FRAMES else job.source.name
    filename = f"{stem}{settings.output_suffix}{extension}"
    if settings.output_mode == "folder" and settings.output_folder:
        return Path(settings.output_folder) / filename
    parent = job.source.parent if job.job_type != JobType.PNG_FRAMES else job.source.parent
    return parent / filename


def _unique_path(path: Path) -> Path:
    """Return path with _2, _3, ... added to the stem until no file has that name."""
    n = 2
    while True:
        candidate = path.with_name(f"{path.stem}_{n}{path.suffix}")
        if not candidate.exists():
            return candidate
        n += 1


def run_job(job: Job, settings: Settings, log: Logger = lambda msg: None) -> None:
    job.status = JobStatus.RUNNING
    try:
        resample = core.RESAMPLE_METHODS.get(settings.resample_method, core.RESAMPLE_METHODS["Nearest Neighbor"])

        if job.job_type is JobType.SINGLE_PNG:
            fs = core.load_single_png(job.source)
        elif job.job_type is JobType.PNG_FRAMES:
            fs = core.load_png_folder(job.source)
        elif job.job_type is JobType.GIF:
            fs = core.load_gif(job.source)
        else:
            raise ValueError(f"Unhandled job type: {job.job_type}")

        frames = fs.frames
        log(f"[{job.display_name}] loaded {len(frames)} frame(s)")

        if settings.crop_enabled:
            bbox = core.union_bbox(frames)
            if bbox is not None and bbox != (0, 0, frames[0].width, frames[0].height):
                frames = core.crop_frames(frames, bbox)
                log(f"[{job.display_name}] cropped to {bbox}")

        if settings.scale_percent != 100:
            frames = core.resize_frames(frames, settings.scale_percent, resample=resample)
            log(f"[{job.display_name}] scaled to {settings.scale_percent}%")

        is_animation = job.job_type in (JobType.PNG_FRAMES, JobType.GIF) and len(frames) > 1

        if is_animation:
            if fs.durations_ms is not None:
                durations = core.scale_durations(fs.durations_ms, settings.speed_multiplier)
            else:
                durations = [max(core.MIN_DELAY_MS, int(settings.frame_delay_ms))] * len(frames)
            out_path = _resolve_output_path(job, settings, ".gif")
        else:
            out_path = _resolve_output_path(job, settings, ".png")

        # A blank suffix (alongside original) can make out_path == job.source
        # for SINGLE_PNG/GIF jobs. Save under a temp name first so disposing
        # of the "original" doesn't also trash the just-written output.
        same_as_source = job.source.is_file() and out_path.resolve() == job.source.resolve()
        if not same_as_source and out_path.exists():
            out_path = _unique_path(out_path)
            log(f"[{job.display_name}] output name taken, using {out_path.name}")
        if same_as_source:
            fd, tmp_name = tempfile.mkstemp(dir=out_path.parent, prefix=".spritesuite_tmp_", suffix=out_path.suffix)
            os.close(fd)
            save_path = Path(tmp_name)
        else:
            save_path = out_path

        if is_animation:
            core.save_gif(frames, durations, save_path, loop=fs.loop)
        else:
            core.save_png(frames[0], save_path)

        job.output_path = out_path
        log(f"[{job.display_name}] saved -> {out_path}")

        mode = DisposalMode(settings.disposal_mode)
        # For a frame folder, dispose of only the PNG frames this job read,
        # never other files that happen to live there (e.g. .aseprite sources).
        if job.job_type is JobType.PNG_FRAMES:
            targets = [p for p in job.source.iterdir() if p.is_file() and p.suffix.lower() == ".png"]
        else:
            targets = [job.source]
        disposal_errors = dispose(targets, mode)
        for err in disposal_errors:
            log(f"[{job.display_name}] {err}")
        if job.job_type is JobType.PNG_FRAMES and mode is not DisposalMode.NONE:
            try:
                job.source.rmdir()  # only succeeds if the folder is now empty
            except OSError:
                log(f"[{job.display_name}] kept folder (it still holds non-PNG files)")

        if same_as_source:
            os.replace(save_path, out_path)

        job.status = JobStatus.DONE
        job.message = str(out_path)
    except Exception as exc:  # noqa: BLE001 - surfaced to the GUI, not swallowed
        job.status = JobStatus.ERROR
        job.message = str(exc)
        log(f"[{job.display_name}] ERROR: {exc}")
        raise
