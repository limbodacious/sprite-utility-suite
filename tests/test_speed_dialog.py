import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from PIL import Image

from spritesuite import core
from spritesuite.speed_dialog import SpeedAdjustDialog


def test_speed_dialog_save_rewrites_gif_with_uniform_delay(tmp_path):
    frames = [Image.new("RGBA", (10, 10), (0, 0, 0, 0)) for _ in range(3)]
    for i, f in enumerate(frames):
        f.paste((255, 0, 0, 255), (i, i, i + 4, i + 4))
    gif_path = tmp_path / "anim.gif"
    core.save_gif(frames, [100, 150, 200], gif_path, loop=0)

    QApplication.instance() or QApplication([])
    dialog = SpeedAdjustDialog(None, gif_path)
    try:
        # GIF delays are stored in 1/100s units, so only multiples of 10ms
        # round-trip exactly - use 80 rather than an arbitrary value like 77.
        dialog._on_slider_move("80")
        assert dialog._delay_ms == 80

        dialog._save()  # also closes the dialog

        fs = core.load_gif(gif_path)
        assert fs.durations_ms == [80, 80, 80]
    finally:
        dialog.deleteLater()


def test_speed_dialog_cancel_leaves_gif_untouched(tmp_path):
    # Frames must differ - Pillow's GIF writer merges byte-identical
    # consecutive frames into one, which would make this test meaningless.
    frames = [Image.new("RGBA", (10, 10), (0, 0, 0, 0)) for _ in range(2)]
    frames[0].paste((255, 0, 0, 255), (0, 0, 4, 4))
    frames[1].paste((0, 255, 0, 255), (4, 4, 8, 8))
    gif_path = tmp_path / "anim.gif"
    core.save_gif(frames, [90, 90], gif_path, loop=0)

    QApplication.instance() or QApplication([])
    dialog = SpeedAdjustDialog(None, gif_path)
    try:
        dialog._on_slider_move("500")
        dialog._close()  # cancel, not save

        fs = core.load_gif(gif_path)
        assert fs.durations_ms == [90, 90]
    finally:
        dialog.deleteLater()


if __name__ == "__main__":
    import tempfile

    for fn in [
        test_speed_dialog_save_rewrites_gif_with_uniform_delay,
        test_speed_dialog_cancel_leaves_gif_untouched,
    ]:
        fn(Path(tempfile.mkdtemp()))
        print(f"PASS {fn.__name__}")
