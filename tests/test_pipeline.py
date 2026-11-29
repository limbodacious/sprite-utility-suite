import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image

from spritesuite.config import Settings
from spritesuite.jobs import Job, JobStatus, JobType
from spritesuite.pipeline import run_job


def _sprite(path: Path, box):
    img = Image.new("RGBA", (30, 30), (0, 0, 0, 0))
    img.paste((255, 0, 0, 255), box)
    img.save(path)


def test_run_job_single_png_crops_and_disposes(tmp_path):
    src = tmp_path / "sprite.png"
    _sprite(src, (5, 5, 15, 15))

    settings = Settings(crop_enabled=True, scale_percent=100, disposal_mode="Leave original alone")
    job = Job(source=src, job_type=JobType.SINGLE_PNG)
    logs = []
    run_job(job, settings, log=logs.append)

    assert job.status is JobStatus.DONE
    assert job.output_path.is_file()
    out_img = Image.open(job.output_path)
    assert out_img.size == (10, 10)
    assert src.is_file()  # "leave alone" kept the original


def test_run_job_png_frames_assembles_gif_and_recycles(tmp_path):
    folder = tmp_path / "frames"
    folder.mkdir()
    _sprite(folder / "frame1.png", (5, 5, 10, 10))
    _sprite(folder / "frame2.png", (12, 12, 18, 18))

    settings = Settings(
        crop_enabled=True,
        scale_percent=200,
        resample_method="Nearest Neighbor",
        frame_delay_ms=120,
        disposal_mode="Send to Recycle Bin",
    )
    job = Job(source=folder, job_type=JobType.PNG_FRAMES)
    logs = []
    run_job(job, settings, log=logs.append)

    assert job.status is JobStatus.DONE
    assert job.output_path.suffix == ".gif"
    assert job.output_path.is_file()
    assert not folder.exists()  # sent to recycle bin


def test_run_job_gif_speed_multiplier(tmp_path):
    from spritesuite import core

    frames = [Image.new("RGBA", (10, 10), (0, 0, 0, 0)) for _ in range(2)]
    frames[0].paste((255, 0, 0, 255), (0, 0, 4, 4))
    frames[1].paste((0, 255, 0, 255), (4, 4, 8, 8))
    src = tmp_path / "anim.gif"
    core.save_gif(frames, [100, 100], src, loop=0)

    settings = Settings(crop_enabled=False, scale_percent=100, speed_multiplier=0.5, disposal_mode="Leave original alone")
    job = Job(source=src, job_type=JobType.GIF)
    run_job(job, settings, log=lambda m: None)

    result = core.load_gif(job.output_path)
    assert result.durations_ms == [50, 50]


def test_run_job_handles_mixed_batch_png_gif_and_folder_together(tmp_path):
    from spritesuite import core
    from spritesuite.jobs import build_jobs

    png = tmp_path / "sprite.png"
    _sprite(png, (5, 5, 12, 12))

    frames_dir = tmp_path / "frames"
    frames_dir.mkdir()
    _sprite(frames_dir / "frame1.png", (2, 2, 8, 8))
    _sprite(frames_dir / "frame2.png", (10, 10, 16, 16))

    gif_frames = [Image.new("RGBA", (10, 10), (0, 0, 0, 0)) for _ in range(2)]
    gif_frames[0].paste((255, 0, 0, 255), (0, 0, 4, 4))
    gif_frames[1].paste((0, 255, 0, 255), (4, 4, 8, 8))
    gif_path = tmp_path / "anim.gif"
    core.save_gif(gif_frames, [100, 100], gif_path, loop=0)

    jobs, errors = build_jobs([png, gif_path, frames_dir])
    assert errors == []
    assert len(jobs) == 3

    settings = Settings(disposal_mode="Leave original alone")
    for job in jobs:
        run_job(job, settings, log=lambda m: None)

    statuses = {j.job_type: j.status for j in jobs}
    assert all(s is JobStatus.DONE for s in statuses.values())
    outputs = {j.job_type: j.output_path for j in jobs}
    assert outputs[JobType.SINGLE_PNG].suffix == ".png"
    assert outputs[JobType.GIF].suffix == ".gif"
    assert outputs[JobType.PNG_FRAMES].suffix == ".gif"
    assert all(p.is_file() for p in outputs.values())


def test_run_job_error_sets_status_and_reraises(tmp_path):
    missing = tmp_path / "does_not_exist.png"
    job = Job(source=missing, job_type=JobType.SINGLE_PNG)
    settings = Settings()
    raised = False
    try:
        run_job(job, settings, log=lambda m: None)
    except Exception:
        raised = True
    assert raised
    assert job.status is JobStatus.ERROR
    assert job.message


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


def test_typed_frame_delay_below_floor_is_raised_to_20ms(tmp_path):
    from spritesuite import core

    folder = tmp_path / "fast"
    folder.mkdir()
    _sprite(folder / "frame1.png", (5, 5, 10, 10))
    _sprite(folder / "frame2.png", (12, 12, 18, 18))

    job = Job(source=folder, job_type=JobType.PNG_FRAMES)
    run_job(job, Settings(frame_delay_ms=0, disposal_mode="Leave original alone"))

    assert core.load_gif(job.output_path).durations_ms == [20, 20]
