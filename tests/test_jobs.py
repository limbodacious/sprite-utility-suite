import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image

from spritesuite.jobs import ClassificationError, JobType, build_jobs, classify_path


def test_classify_folder_as_png_frames(tmp_path):
    folder = tmp_path / "frames"
    folder.mkdir()
    assert classify_path(folder) is JobType.PNG_FRAMES


def test_classify_gif(tmp_path):
    p = tmp_path / "anim.gif"
    p.write_bytes(b"GIF89a")
    assert classify_path(p) is JobType.GIF


def test_classify_png(tmp_path):
    p = tmp_path / "sprite.png"
    Image.new("RGBA", (2, 2)).save(p)
    assert classify_path(p) is JobType.SINGLE_PNG


def test_classify_unsupported_extension_raises(tmp_path):
    p = tmp_path / "notes.txt"
    p.write_text("hi")
    try:
        classify_path(p)
        assert False, "expected ClassificationError"
    except ClassificationError:
        pass


def test_build_jobs_mixed_batch_and_dedup(tmp_path):
    png = tmp_path / "a.png"
    Image.new("RGBA", (2, 2)).save(png)
    gif = tmp_path / "b.gif"
    gif.write_bytes(b"GIF89a")
    folder = tmp_path / "frames"
    folder.mkdir()
    bad = tmp_path / "bad.txt"
    bad.write_text("x")

    jobs, errors = build_jobs([png, gif, folder, bad, png])  # png duplicated on purpose
    assert len(jobs) == 3
    assert len(errors) == 1
    types = {j.job_type for j in jobs}
    assert types == {JobType.SINGLE_PNG, JobType.GIF, JobType.PNG_FRAMES}


if __name__ == "__main__":
    import inspect
    import tempfile

    mod = sys.modules[__name__]
    tests = [f for name, f in vars(mod).items() if name.startswith("test_")]
    for t in tests:
        sig = inspect.signature(t)
        kwargs = {"tmp_path": Path(tempfile.mkdtemp())} if "tmp_path" in sig.parameters else {}
        t(**kwargs)
        print(f"PASS {t.__name__}")
    print(f"\n{len(tests)}/{len(tests)} tests passed")
