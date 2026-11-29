# Design rules

Read this before changing the UI (`spritesuite/app.py`, `speed_dialog.py`).

- **Reference:** ImageOptim. The main window is the file list; everything you set once lives in Settings.
- **One most important thing:** the job list. It gets all spare height. Nothing else grows.
- **Main window holds only per-run controls:** crop, scale, frame delay, GIF delay. Output location, file suffix, what happens to originals, resample method and FileOptimizer go in Settings.
- **Say what will happen:** the line under Run states where results go and what happens to the originals.
- **Native look:** standard ttk widgets and Segoe UI. No custom themes, no web fonts, no emoji.
- **Color:** grays, plus the status colors (blue running, green done, red error). No other accents.
- **Spacing:** only 4, 8, 16, 24 px, multiplied by `App._px()` so it scales with the display.
- **Sharp text:** the app is DPI aware (`_enable_sharp_text`). Check every change at 150% scaling.
- **Plain words:** say what the user gets ("0.5 = twice as fast"), not how the code works.
- **Process:** screenshot, name one problem, fix it, repeat.
