# Sprite Utility Suite

A small Windows GUI tool for turning raw sprite exports (single PNGs, PNG
frame sequences, or GIFs) into clean, cropped, rescaled output — in one pass,
with the originals swept out of the way automatically.

## What it does

For every file or folder you queue, Sprite Utility Suite will:

1. **Load the input** — a single PNG, a folder of PNG frames, or an existing GIF.
2. **Assemble** PNG frames into a GIF, if the input was a frame sequence.
3. **Crop** away transparent padding, using the *union* of every frame's
   opaque pixels so the crop is identical across the whole animation (no
   jitter).
4. **Rescale** (100% by default, set your own via Settings or per-run) using
   nearest-neighbor by default, so pixel art stays crisp instead of blurring.
5. **Adjust timing** — set a frame delay for assembled PNG sequences, or
   apply a speed multiplier to an existing GIF's frame delays.
6. **Optimize** the result by handing it to [FileOptimizer](https://nikkhokkho.sourceforge.io/?page=FileOptimizer), if you have it installed.
7. **Dispose of the original** — send it to the Recycle Bin (default),
   delete it permanently, or leave it alone. Your choice, made once per run.

You can queue as many inputs as you like at once (drag-and-drop or the file
picker), mixing PNGs, GIFs, and frame folders freely, and run them all in one
batch. Once a job finishes, its row grows an **Adjust Speed** button — click
it to loop the result in a live preview and drag a slider to pick a new
frame delay, then Save to re-time the GIF on disk. Re-running the batch
skips anything already marked Done, so it's safe to hit Run again without
re-processing (or erroring on) files whose originals are already gone.

## How it tells PNG vs. GIF vs. "a set of frames"

There's no reliable way to *guess* whether a loose PNG is a single sprite or
one frame of an animation, so the tool uses a simple, explicit rule instead
of guessing:

| You give it...                        | It treats it as...                                  |
|----------------------------------------|-------------------------------------------------------|
| A single `.png` file                   | One static sprite (cropped/rescaled, saved as PNG)     |
| A `.gif` file                          | An existing animation (frames re-cropped/rescaled, timing adjustable) |
| A **folder** containing `.png` files   | One animation's frames, in natural filename order (`frame2.png` before `frame10.png`), assembled into a GIF |

So: export your GIF's frames into their
own folder, then drop that *folder* onto the app. Drop loose PNGs directly if
they're standalone sprites. You can mix any number of files and folders in
one batch — each one is processed as its own independent job.

## Setting up FileOptimizer (optional)

FileOptimizer isn't bundled with this project — grab it yourself from the
official page: **[FileOptimizer download](https://nikkhokkho.sourceforge.io/?page=FileOptimizer)**.
Install it, then in Sprite Utility Suite check "Run FileOptimizer after
processing" and browse to `FileOptimizer64.exe` (or `FileOptimizer.exe`). If
it's left unconfigured, that step is just skipped — everything else still
works.

## Running it

Download `SpriteUtilitySuite.exe` from the
[latest release](https://github.com/limbodacious/sprite-utility-suite/releases/latest)
and double-click it — no Python or install step needed.

If you'd rather run from source (e.g. to modify the code):

```bash
pip install -r requirements.txt
python run.py
```

To rebuild the `.exe` yourself after making changes:

```bash
pip install -r requirements-dev.txt
pyinstaller --noconfirm --onefile --windowed --name SpriteUtilitySuite --icon spritesuite/assets/icon.ico --add-data "spritesuite/assets/icon.ico;spritesuite/assets" --collect-all tkinterdnd2 --exclude-module numpy --distpath . run.py
```

(`--distpath .` puts the exe in the repo root instead of a `dist/` subfolder. The exe, `build/` and `*.spec` are all gitignored; publish the exe as a GitHub Release asset instead of committing it.)

## Development

```bash
pip install -r requirements-dev.txt
pytest tests/
```

The image-processing pipeline (`spritesuite/core.py`, `jobs.py`,
`pipeline.py`, `disposal.py`) is fully covered by headless tests that don't
require a display. `spritesuite/app.py` is the Tkinter GUI layer.

Default scale, frame delay, and GIF speed multiplier can be changed from the
in-app **Settings > Preferences** menu, or by editing
`%APPDATA%\SpriteUtilitySuite\config.json` directly.

## License

MIT License, Copyright (c) 2026 [Limbodacious](https://github.com/limbodacious). See [LICENSE](LICENSE).
