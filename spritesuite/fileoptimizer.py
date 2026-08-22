"""Thin wrapper around FileOptimizer's command-line mode.

FileOptimizer (https://nikkhokkho.sourceforge.io/?page=FileOptimizer) is NOT
bundled with this project - see README.md for why. If the user has it
installed, we just shell out to its exe the same way it's used from a batch
file: `FileOptimizer64.exe "path\to\file.gif"`. It optimizes the file in
place, so there is nothing to move/rename afterward.
"""
from __future__ import annotations

import subprocess
from pathlib import Path


class FileOptimizerError(RuntimeError):
    pass


def is_configured(exe_path: str | None) -> bool:
    return bool(exe_path) and Path(exe_path).is_file()


def run(
    exe_path: str,
    target_files: list[Path],
    extra_args: list[str] | None = None,
    timeout: int = 300,
) -> None:
    """Run FileOptimizer on one or more files. Raises FileOptimizerError on
    failure; the caller decides whether that should fail the whole job.

    `extra_args` lets users pass flags their FileOptimizer build wants (e.g.
    a silent/no-GUI switch) - see README.md, exact flags vary by version and
    aren't asserted here.
    """
    if not is_configured(exe_path):
        raise FileOptimizerError(f"FileOptimizer executable not found: {exe_path}")
    if not target_files:
        return
    cmd = [exe_path, *(extra_args or []), *[str(f) for f in target_files]]
    try:
        subprocess.run(
            cmd,
            check=True,
            timeout=timeout,
            capture_output=True,
        )
    except subprocess.TimeoutExpired as exc:
        raise FileOptimizerError(
            f"FileOptimizer timed out after {timeout}s on {target_files}"
        ) from exc
    except subprocess.CalledProcessError as exc:
        raise FileOptimizerError(
            f"FileOptimizer exited with code {exc.returncode}: {exc.stderr!r}"
        ) from exc
    except OSError as exc:
        raise FileOptimizerError(f"Could not launch FileOptimizer: {exc}") from exc
