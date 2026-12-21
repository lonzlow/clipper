import json

import pytest

from clipper.library import list_videos, make_thumb
from clipper.models import Clip, Timeline, Transcript, Word, save_timeline
from factories import ROOT, setup_project, write_job


def test_list_videos_reads_titles_length_and_stale(tmp_path, monkeypatch):
    from clipper.probe import SourceInfo
    monkeypatch.setattr("clipper.job.probe", lambda p: SourceInfo(duration=40.0, width=1920, height=1080, fps=30.0, audio_tracks=1))
    setup_project(tmp_path)
    video = tmp_path / "raw.mp4"
    video.write_bytes(b"x")
    words = [Word(start=i * 0.4, end=i * 0.4 + 0.4, word="hello") for i in range(100)]  # no gaps: no silence cuts
    transcript = Transcript(backend="t", language="en", duration=40, segments=[], words=words)
    clips = [{"id": "c01", "start": "00:00:00.00", "end": "00:00:20.00", "titles": ["First title"]}]
    job = write_job(tmp_path, video, clips, transcript)
    job.clips_dir.mkdir(parents=True, exist_ok=True)
    (job.clips_dir / "c01.mp4").write_bytes(b"0" * 10)
    items = list_videos(tmp_path)
    assert len(items) == 1
    v = items[0]
    assert v["clip"] == "c01" and v["title"] == "First title" and v["size"] == 10
    assert v["length"] == pytest.approx(20.0, abs=0.01)
    assert v["stale"] is None


@pytest.mark.ffmpeg
def test_make_thumb_writes_a_jpeg(tmp_path, lavfi_video):
    setup_project(tmp_path)
    from factories import make_job
    job = make_job(tmp_path)
    job.clips_dir.mkdir(parents=True, exist_ok=True)
    import shutil
    shutil.copy(lavfi_video("thumb.mp4", seconds=3, size="540x960"), job.clips_dir / "c01.mp4")
    out = make_thumb(job, "c01")
    assert out.exists() and out.read_bytes()[:2] == b"\xff\xd8"
