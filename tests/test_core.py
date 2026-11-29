import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image

from spritesuite import core


def _canvas(size=(20, 20)):
    return Image.new("RGBA", size, (0, 0, 0, 0))


def test_union_bbox_across_frames():
    a = _canvas()
    a.paste((255, 0, 0, 255), (2, 2, 6, 6))
    b = _canvas()
    b.paste((0, 255, 0, 255), (10, 10, 14, 14))
    box = core.union_bbox([a, b])
    assert box == (2, 2, 14, 14), box


def test_union_bbox_all_transparent():
    assert core.union_bbox([_canvas(), _canvas()]) is None


def test_crop_frames():
    a = _canvas()
    a.paste((255, 0, 0, 255), (2, 2, 6, 6))
    cropped = core.crop_frames([a], (2, 2, 6, 6))
    assert cropped[0].size == (4, 4)


def test_resize_nearest_no_blur_introduced():
    img = Image.new("RGBA", (2, 2), (0, 0, 0, 0))
    img.putpixel((0, 0), (255, 0, 0, 255))
    resized = core.resize_frames([img], 200, resample=Image.NEAREST)[0]
    assert resized.size == (4, 4)
    assert resized.getpixel((0, 0)) == (255, 0, 0, 255)
    assert resized.getpixel((1, 1)) == (255, 0, 0, 255)


def test_resize_100_percent_is_noop_identity():
    img = _canvas()
    assert core.resize_frames([img], 100) is [img] or core.resize_frames([img], 100)[0] is img


def test_scale_durations():
    assert core.scale_durations([100, 100], 0.5) == [50, 50]
    assert core.scale_durations([100, 100], 2.0) == [200, 200]


def test_natural_sort_key_orders_frame_numbers_correctly():
    names = [Path("frame10.png"), Path("frame2.png"), Path("frame1.png")]
    ordered = sorted(names, key=core.natural_sort_key)
    assert [p.name for p in ordered] == ["frame1.png", "frame2.png", "frame10.png"]


def test_save_and_load_gif_roundtrip(tmp_path):
    frames = [_canvas(), _canvas()]
    frames[0].paste((255, 0, 0, 255), (0, 0, 5, 5))
    frames[1].paste((0, 0, 255, 255), (5, 5, 10, 10))
    out = tmp_path / "out.gif"
    core.save_gif(frames, [80, 120], out, loop=0)
    assert out.is_file()

    fs = core.load_gif(out)
    assert len(fs.frames) == 2
    assert fs.durations_ms == [80, 120]


def test_load_png_folder_orders_and_loads(tmp_path):
    folder = tmp_path / "frames"
    folder.mkdir()
    for i in [1, 2, 10]:
        img = Image.new("RGBA", (4, 4), (i, 0, 0, 255))
        img.save(folder / f"frame{i}.png")
    fs = core.load_png_folder(folder)
    assert len(fs.frames) == 3
    assert fs.frames[0].getpixel((0, 0))[0] == 1
    assert fs.frames[2].getpixel((0, 0))[0] == 10


def test_load_png_folder_empty_raises(tmp_path):
    folder = tmp_path / "empty"
    folder.mkdir()
    try:
        core.load_png_folder(folder)
        assert False, "expected ValueError"
    except ValueError:
        pass


if __name__ == "__main__":
    import inspect

    mod = sys.modules[__name__]
    tests = [f for name, f in vars(mod).items() if name.startswith("test_")]
    passed = 0
    for t in tests:
        sig = inspect.signature(t)
        kwargs = {}
        if "tmp_path" in sig.parameters:
            import tempfile

            kwargs["tmp_path"] = Path(tempfile.mkdtemp())
        t(**kwargs)
        passed += 1
        print(f"PASS {t.__name__}")
    print(f"\n{passed}/{len(tests)} tests passed")


def test_scale_durations_never_goes_below_browser_floor():
    # Browsers play delays of 10 ms or less at 100 ms, so 20 ms is the floor.
    assert core.scale_durations([100, 100], 0.1) == [20, 20]


def test_frame_durations_hit_30fps_on_average():
    # GIF stores 1/100 s, so 33.3 ms has to alternate 30/40 to average 30 fps.
    assert core.frame_durations(6, 33.3) == [30, 40, 30, 30, 40, 30]
    assert sum(core.frame_durations(30, 33.3)) == 1000


def test_frame_durations_whole_steps_and_floor():
    assert core.frame_durations(3, 100) == [100, 100, 100]
    assert core.frame_durations(2, 5) == [20, 20]


def test_pixel_art_defaults():
    from spritesuite.config import Settings

    s = Settings()
    assert s.scale_percent == 200 and s.crop_enabled and s.resample_method == "Nearest Neighbor"
    assert s.frame_delay_ms == 33.3 and s.run_fileoptimizer
