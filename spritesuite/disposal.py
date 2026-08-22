"""What happens to the original source file(s) after a job succeeds."""
from __future__ import annotations

import os
from enum import Enum
from pathlib import Path

from send2trash import send2trash


class DisposalMode(Enum):
    RECYCLE = "Send to Recycle Bin"
    DELETE = "Delete permanently"
    NONE = "Leave original alone"


def dispose(paths: list[Path], mode: DisposalMode) -> list[str]:
    """Apply the disposal mode to every given path. Returns a list of
    human-readable error strings for anything that failed (empty on full
    success). Never raises."""
    errors: list[str] = []
    if mode is DisposalMode.NONE:
        return errors
    for p in paths:
        try:
            if not p.exists():
                continue
            if mode is DisposalMode.RECYCLE:
                send2trash(str(p))
            elif mode is DisposalMode.DELETE:
                if p.is_dir():
                    for child in p.iterdir():
                        if child.is_file():
                            os.remove(child)
                    p.rmdir()
                else:
                    os.remove(p)
        except OSError as exc:
            errors.append(f"Could not remove {p}: {exc}")
    return errors
