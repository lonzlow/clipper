from pathlib import Path

import pytest

import clipper.job as job
from clipper.job import atomic_write_text, backup_timeline, job_slug


def test_job_slug_sanitizes():
    assert job_slug("juan", Path("C:/v/My Stream #3!.mp4")) == "juan-my-stream-3"


def test_atomic_write_leaves_no_file_on_error(tmp_path, monkeypatch):
    target = tmp_path / "transcript.json"

    def boom(*args):
        raise KeyboardInterrupt

    monkeypatch.setattr(job.os, "replace", boom)
    with pytest.raises(KeyboardInterrupt):
        atomic_write_text(target, "{}")
    assert list(tmp_path.iterdir()) == []


def test_atomic_write_writes_text(tmp_path):
    target = tmp_path / "x.json"
    atomic_write_text(target, '{"a": 1}')
    assert target.read_text(encoding="utf-8") == '{"a": 1}'


def test_backup_timeline(tmp_path):
    p = tmp_path / "timeline.json"
    p.write_text("x", encoding="utf-8")
    b1, b2 = backup_timeline(p), backup_timeline(p)
    assert b1 != b2
    assert b1.read_text(encoding="utf-8") == "x"
    assert b1.name.startswith("timeline.") and b1.name.endswith(".bak.json")
