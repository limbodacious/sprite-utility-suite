# Design rules

Read this before changing the UI (`spritesuite/app.py`, `speed_dialog.py`).

- **Reference:** my vgmtrans-to-fl app. Same Qt Fusion style (follows Windows light/dark), same `STYLE` sheet and helpers (`label`, `button`, `card`, `hrow`, `Page`), same sidebar of pages.
- **Page shape:** big title, one gray subtitle sentence, cards in the middle, footer with the one primary button bottom-right.
- **One most important thing:** the sprite list. It gets all spare height. Details (the log) stay folded until asked for.
- **Main page holds only per-run controls:** crop, scale, frame delay, GIF delay. Everything set once lives on the Settings page, which saves right away.
- **Say what will happen:** the footer line states where results go and what happens to the originals.
- **Rows show results, not internals:** file name, then a gray line with the output name, size, frame count and KB, or the error in red. Long text ends in "...", never a half word.
- **Color:** palette grays, the system highlight, and status colors only (green done, orange working, red failed). No gradients, no emoji.
- **Actions in a row are link buttons** (Show, Adjust speed, Remove); real buttons are for page-level actions.
- **Plain words:** say what the user gets ("0.5 x plays twice as fast"), not how the code works.
- **Process:** screenshot, name one problem, fix it, repeat.
