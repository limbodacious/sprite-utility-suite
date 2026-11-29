import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image

from spritesuite.config import Settings
from spritesuite.jobs import Job, JobStatus, JobType
from spritesuite.pipeline import run_job


def _frame(path: Path):
    img = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    img.paste((255, 0, 0, 255), (2, 2, 8, 8))
    img.save(path)


def test_delete_keeps_non_png_files_in_frame_folder(tmp_path):
    folder = tmp_path / "walk"
    folder.mkdir()
    _frame(folder / "frame1.png")
    _frame(folder / "frame2.png")
    project = folder / "walk.aseprite"
    project.write_text("my source file")

    job = Job(source=folder, job_type=JobType.PNG_FRAMES)
    run_job(job, Settings(disposal_mode="Delete permanently"))

    assert job.status is JobStatus.DONE
    assert project.is_file()  # not a frame, so it must survive
    assert not (folder / "frame1.png").exists()
    assert not (folder / "frame2.png").exists()


def test_delete_removes_folder_once_it_is_empty(tmp_path):
    folder = tmp_path / "idle"
    folder.mkdir()
    _frame(folder / "frame1.png")
    _frame(folder / "frame2.png")

    job = Job(source=folder, job_type=JobType.PNG_FRAMES)
    run_job(job, Settings(disposal_mode="Delete permanently"))

    assert not folder.exists()
