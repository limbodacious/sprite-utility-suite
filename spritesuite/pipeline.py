"""Runs a single Job end-to-end: load -> crop -> scale -> assemble/save ->
FileOptimizer -> dispose of the original. No Tkinter imports here, so it can
run in a background thread or be unit tested headlessly.
"""
from __future__ import annotations

import shlex
from pathlib import Path
from typing import Callable

from . import core, fileoptimizer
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
                durations = [int(settings.frame_delay_ms)] * len(frames)
            out_path = _resolve_output_path(job, settings, ".gif")
            core.save_gif(frames, durations, out_path, loop=fs.loop)
        else:
            out_path = _resolve_output_path(job, settings, ".png")
            core.save_png(frames[0], out_path)

        job.output_path = out_path
        log(f"[{job.display_name}] saved -> {out_path}")

        if settings.run_fileoptimizer:
            if fileoptimizer.is_configured(settings.fileoptimizer_path):
                extra_args = shlex.split(settings.fileoptimizer_extra_args) if settings.fileoptimizer_extra_args else None
                try:
                    fileoptimizer.run(settings.fileoptimizer_path, [out_path], extra_args=extra_args)
                    log(f"[{job.display_name}] optimized with FileOptimizer")
                except fileoptimizer.FileOptimizerError as exc:
                    log(f"[{job.display_name}] FileOptimizer step failed (output kept as-is): {exc}")
            else:
                log(f"[{job.display_name}] FileOptimizer not configured/found, skipping optimization")

        mode = DisposalMode(settings.disposal_mode)
        disposal_errors = dispose([job.source], mode)
        for err in disposal_errors:
            log(f"[{job.display_name}] {err}")

        job.status = JobStatus.DONE
        job.message = str(out_path)
    except Exception as exc:  # noqa: BLE001 - surfaced to the GUI, not swallowed
        job.status = JobStatus.ERROR
        job.message = str(exc)
        log(f"[{job.display_name}] ERROR: {exc}")
        raise
