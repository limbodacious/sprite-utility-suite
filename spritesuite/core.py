"""Image/GIF processing primitives: loading frames, cropping, scaling, saving.

Pure Pillow logic with no GUI or filesystem-disposal concerns, so it can be
unit tested and reused headlessly.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageSequence

RESAMPLE_METHODS = {
    "Nearest Neighbor": Image.NEAREST,
    "Bilinear": Image.BILINEAR,
    "Bicubic": Image.BICUBIC,
    "Lanczos": Image.LANCZOS,
}

_FRAME_NUM_RE = re.compile(r"(\d+)")


def natural_sort_key(path: Path):
    """Sort '...frame2.png' before '...frame10.png'."""
    parts = _FRAME_NUM_RE.split(path.name)
    return [int(p) if p.isdigit() else p.lower() for p in parts]


@dataclass
class FrameSet:
    frames: list[Image.Image]
    durations_ms: list[int] | None  # None if the source had no timing info
    loop: int = 0


def load_single_png(path: Path) -> FrameSet:
    img = Image.open(path).convert("RGBA")
    return FrameSet(frames=[img], durations_ms=None)


def load_png_folder(folder: Path) -> FrameSet:
    png_paths = sorted(
        (p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".png"),
        key=natural_sort_key,
    )
    if not png_paths:
        raise ValueError("No PNG files in this folder.")
    frames = [Image.open(p).convert("RGBA") for p in png_paths]
    return FrameSet(frames=frames, durations_ms=None)


def load_gif(path: Path) -> FrameSet:
    im = Image.open(path)
    frames = []
    durations = []
    for frame in ImageSequence.Iterator(im):
        frames.append(frame.convert("RGBA"))
        durations.append(frame.info.get("duration", 100))
    loop = im.info.get("loop", 0)
    return FrameSet(frames=frames, durations_ms=durations, loop=loop)


def union_bbox(frames: list[Image.Image]) -> tuple[int, int, int, int] | None:
    """Bounding box (in the shared canvas) of non-transparent pixels across
    every frame, so a cropped animation doesn't jitter between frames."""
    box = None
    for frame in frames:
        alpha = frame.getchannel("A")
        frame_box = alpha.getbbox()
        if frame_box is None:
            continue
        if box is None:
            box = frame_box
        else:
            l, t, r, b = box
            fl, ft, fr, fb = frame_box
            box = (min(l, fl), min(t, ft), max(r, fr), max(b, fb))
    return box


def crop_frames(frames: list[Image.Image], bbox: tuple[int, int, int, int]) -> list[Image.Image]:
    return [f.crop(bbox) for f in frames]


def resize_frames(
    frames: list[Image.Image], scale_percent: float, resample=Image.NEAREST
) -> list[Image.Image]:
    if scale_percent == 100:
        return frames
    factor = scale_percent / 100.0
    resized = []
    for f in frames:
        w, h = f.size
        new_size = (max(1, round(w * factor)), max(1, round(h * factor)))
        resized.append(f.resize(new_size, resample=resample))
    return resized


# Browsers (Firefox, Chromium) play GIF delays of 10 ms or less at 100 ms,
# so a "faster" GIF would play slower. 20 ms is the shortest safe delay.
MIN_DELAY_MS = 20


def frame_durations(count: int, delay_ms: float) -> list[int]:
    """One delay per frame for a uniform frame rate. GIF stores delays in
    10 ms steps, so 33.3 ms (30 fps) becomes 30, 40, 30, 30, 40, 30 ... which
    averages out exactly."""
    delay = max(MIN_DELAY_MS, delay_ms)
    out, prev = [], 0
    for k in range(1, count + 1):
        t = round(k * delay / 10) * 10
        out.append(max(MIN_DELAY_MS, t - prev))
        prev = t
    return out


def scale_durations(durations: list[int], multiplier: float) -> list[int]:
    return [max(MIN_DELAY_MS, round(d * multiplier)) for d in durations]


def save_png(frame: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.save(path, format="PNG")


def save_gif(
    frames: list[Image.Image],
    durations_ms: list[int],
    path: Path,
    loop: int = 0,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Preserve transparency: quantize each frame with a reserved transparent index.
    prepared = []
    for f in frames:
        alpha = f.getchannel("A")
        p = f.convert("RGB").convert(
            "P", palette=Image.ADAPTIVE, colors=255
        )
        mask = Image.eval(alpha, lambda a: 255 if a <= 16 else 0)
        p.paste(255, mask)
        prepared.append(p)

    prepared[0].save(
        path,
        format="GIF",
        save_all=True,
        append_images=prepared[1:],
        duration=durations_ms,
        loop=loop,
        disposal=2,
        transparency=255,
        optimize=False,
    )
