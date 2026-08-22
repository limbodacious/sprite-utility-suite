"""Persisted user settings, stored as JSON under %APPDATA%."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path


def _config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "SpriteUtilitySuite"


CONFIG_PATH = _config_dir() / "config.json"

DEFAULTS = dict(
    fileoptimizer_path="",
    fileoptimizer_extra_args="",
    run_fileoptimizer=False,
    scale_percent=100,
    resample_method="Nearest Neighbor",
    crop_enabled=True,
    frame_delay_ms=100,
    speed_multiplier=1.0,
    output_mode="suffix",  # "suffix" (alongside original) or "folder"
    output_folder="",
    output_suffix="_processed",
    disposal_mode="Send to Recycle Bin",
)


@dataclass
class Settings:
    fileoptimizer_path: str = ""
    fileoptimizer_extra_args: str = ""
    run_fileoptimizer: bool = False
    scale_percent: float = 100
    resample_method: str = "Nearest Neighbor"
    crop_enabled: bool = True
    frame_delay_ms: int = 100
    speed_multiplier: float = 1.0
    output_mode: str = "suffix"
    output_folder: str = ""
    output_suffix: str = "_processed"
    disposal_mode: str = "Send to Recycle Bin"

    @classmethod
    def load(cls) -> "Settings":
        if CONFIG_PATH.is_file():
            try:
                data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
                merged = {**DEFAULTS, **data}
                return cls(**{k: merged[k] for k in DEFAULTS})
            except (json.JSONDecodeError, OSError, TypeError):
                pass
        return cls()

    def save(self) -> None:
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
