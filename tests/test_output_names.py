import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image

from spritesuite import core
from spritesuite.config import Settings
from spritesuite.jobs import Job, JobStatus, JobType
from spritesuite.pipeline import run_job

KEEP = "Leave original alone"


def _frames():
    frames = [Image.new("RGBA", (10, 10), (0, 0, 0, 0)) for _ in range(2)]
    frames[0].paste((255, 0, 0, 255), (0, 0, 4, 4))
    frames[1].paste((0, 255, 0, 255), (4, 4, 8, 8))
    return frames


def test_folder_and_gif_with_same_name_do_not_overwrite(tmp_path):
    folder = tmp_path / "idle"
    folder.mkdir()
    for i, f in enumerate(_frames()):
        f.save(folder / f"frame{i}.png")
    gif = tmp_path / "idle.gif"
    core.save_gif(_frames(), [100, 100], gif)

    jobs = [Job(source=folder, job_type=JobType.PNG_FRAMES), Job(source=gif, job_type=JobType.GIF)]
    for job in jobs:
        run_job(job, Settings(disposal_mode=KEEP))

    first, second = (j.output_path for j in jobs)
    assert first != second
    assert first.is_file() and second.is_file()
    assert second.name == "idle_processed_2.gif"


def test_blank_suffix_still_replaces_original_in_place(tmp_path):
    gif = tmp_path / "walk.gif"
    core.save_gif(_frames(), [100, 100], gif)

    job = Job(source=gif, job_type=JobType.GIF)
    run_job(job, Settings(output_suffix="", disposal_mode=KEEP))

    assert job.status is JobStatus.DONE
    assert job.output_path == gif
