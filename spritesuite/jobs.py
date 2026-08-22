"""Classifying dropped/selected paths into processing jobs.

The rule that resolves the "is this a PNG, a GIF, or a set of frames?"
ambiguity: a loose .png file is a single static sprite; a .gif file is an
existing animation to re-crop/re-scale; a *folder* is treated as one
animation's frames (its .png files, in natural sort order). Multiple
files/folders can be queued at once and are processed independently.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class JobType(Enum):
    SINGLE_PNG = "PNG (single image)"
    PNG_FRAMES = "PNG frames (folder)"
    GIF = "GIF (existing animation)"


class JobStatus(Enum):
    QUEUED = "Queued"
    RUNNING = "Processing..."
    DONE = "Done"
    ERROR = "Error"
    SKIPPED = "Skipped"


_id_counter = itertools.count(1)


@dataclass
class Job:
    source: Path
    job_type: JobType
    id: int = field(default_factory=lambda: next(_id_counter))
    status: JobStatus = JobStatus.QUEUED
    output_path: Path | None = None
    message: str = ""

    @property
    def display_name(self) -> str:
        return self.source.name


class ClassificationError(ValueError):
    pass


def classify_path(path: Path) -> JobType:
    if path.is_dir():
        return JobType.PNG_FRAMES
    suffix = path.suffix.lower()
    if suffix == ".gif":
        return JobType.GIF
    if suffix == ".png":
        return JobType.SINGLE_PNG
    raise ClassificationError(
        f"Unsupported file type: {path.name} (expected .png, .gif, or a folder of .png frames)"
    )


def build_jobs(paths: list[Path]) -> tuple[list[Job], list[str]]:
    """Classify a batch of dropped/selected paths into jobs.

    Returns (jobs, errors) - errors are human-readable strings for paths
    that couldn't be classified, so the caller can surface them without
    aborting the whole batch.
    """
    jobs: list[Job] = []
    errors: list[str] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw).resolve()
        if p in seen:
            continue
        seen.add(p)
        try:
            job_type = classify_path(p)
        except ClassificationError as exc:
            errors.append(str(exc))
            continue
        jobs.append(Job(source=p, job_type=job_type))
    return jobs, errors
