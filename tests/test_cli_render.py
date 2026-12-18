import json
import shutil
from pathlib import Path

import pytest

from clipper.cli import main
from clipper.job import create_job
from clipper.probe import probe

ROOT = Path(__file__).resolve().parents[1]


def _project(tmp_path, video):
    """Project folder with config, a creator, fonts, and a job with a hand-written transcript and timeline."""
    shutil.copy(ROOT / "config.toml", tmp_path / "config.toml")
    (tmp_path / "creators").mkdir()
    (tmp_path / "creators" / "juan.toml").write_text('name = "Juan"\n', encoding="utf-8")
    (tmp_path / "fonts").mkdir()
    job = create_job(video, "juan", tmp_path)
    transcript = {
        "backend": "test", "language": "en", "duration": 25.0, "segments": [],
        "words": [{"start": 1.0, "end": 1.3, "word": "This"},
                  {"start": 1.3, "end": 1.5, "word": "is"},
                  {"start": 2.0, "end": 2.2, "word": "uh"},
                  {"start": 2.3, "end": 2.5, "word": "a"},
                  {"start": 2.5, "end": 3.0, "word": "test"}],
    }
    job.transcript.write_text(json.dumps(transcript), encoding="utf-8")
    return job


def _timeline(job, **clip):
    c = {"id": "c01", "enabled": True, "start": "00:00:00.50", "end": "00:00:22.00"} | clip
    data = {"schema_version": 1, "source": str(job.source), "creator": "juan",
            "default_layout": "center", "clips": [c]}
    job.timeline.write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.ffmpeg
def test_render_one_clip(lavfi_video, tmp_path, monkeypatch):
    video = lavfi_video("my stream.mp4", seconds=25)
    monkeypatch.chdir(tmp_path)
    job = _project(tmp_path, video)
    _timeline(job)
    assert main(["render", str(job.dir), "--clip", "c01"]) == 0
    out = job.clips_dir / "c01.mp4"
    info = probe(out)
    assert (info.width, info.height) == (1080, 1920)
    assert "Dialogue:" in (job.clips_dir / "c01.ass").read_text(encoding="utf-8")


@pytest.mark.ffmpeg
def test_invalid_timeline_renders_nothing(lavfi_video, tmp_path, monkeypatch):
    video = lavfi_video("bad edit.mp4", seconds=25)
    monkeypatch.chdir(tmp_path)
    job = _project(tmp_path, video)
    _timeline(job, start="00:00:20.00", end="00:00:10.00")
    assert main(["render", str(job.dir), "--clip", "c01"]) == 1
    assert not (job.clips_dir / "c01.mp4").exists()
