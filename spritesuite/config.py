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

# Defaults suit pixel-art sprites: 2x nearest-neighbor upscale, cropped, 30 fps timing,
# FileOptimizer on when it is installed in its usual place.
_FO_DEFAULT = r"C:\Program Files\FileOptimizer\FileOptimizer64.exe"
_FO_PATH = _FO_DEFAULT if Path(_FO_DEFAULT).is_file() else ""

DEFAULTS = dict(
    fileoptimizer_path=_FO_PATH,
    fileoptimizer_extra_args="",
    run_fileoptimizer=True,
    scale_percent=200,
    resample_method="Nearest Neighbor",
    crop_enabled=True,
    frame_delay_ms=33.3,  # 30 fps
    speed_multiplier=1.0,
    output_mode="suffix",  # "suffix" (alongside original) or "folder"
    output_folder="",
    output_suffix="_processed",
    disposal_mode="Send to Recycle Bin",
)


@dataclass
class Settings:
    fileoptimizer_path: str = _FO_PATH
    fileoptimizer_extra_args: str = ""
    run_fileoptimizer: bool = True
    scale_percent: float = 200
    resample_method: str = "Nearest Neighbor"
    crop_enabled: bool = True
    frame_delay_ms: float = 33.3
    speed_multiplier: float = 1.0
    output_mode: str = "suffix"
    output_folder: str = ""
    output_suffix: str = "_processed"
    disposal_mode: str = "Send to Recycle Bin"

    @classmethod
    def load(cls) -> "Settings":
        if CONFIG_PATH.is_file():
            try:
                data = json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))  # -sig: Notepad/PowerShell may add a BOM
                merged = {**DEFAULTS, **data}
                return cls(**{k: merged[k] for k in DEFAULTS})
            except (json.JSONDecodeError, OSError, TypeError):
                pass
        return cls()

    def save(self) -> None:
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
