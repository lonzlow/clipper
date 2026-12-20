"""End-to-end scenarios: real CLI, real FFmpeg on synthetic video. Only the paid API calls are mocked."""
import json
import socket

import pytest

import clipper.cli as cli
import clipper.pick as pk
import clipper.pipeline as pipeline
from clipper.models import Candidate, Candidates
from clipper.probe import probe
from factories import setup_project, words_every, write_job
from clipper.cli import main


def _clip(cid, start, end, enabled=True):
    return {"id": cid, "enabled": enabled, "start": start, "end": end}


def _only_job_dir(root):
    return next((root / "jobs").iterdir())


# ---- failures a real user hits ----

def test_missing_groq_key_fails_with_clear_message(lavfi_video, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    setup_project(tmp_path)
    video = lavfi_video("nokey.mp4", seconds=5)
    assert main(["run", str(video), "--creator", "juan"]) == 1
    assert "GROQ_API_KEY is not set" in capsys.readouterr().err


def test_broken_creator_file_names_the_file(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    setup_project(tmp_path, creator_toml='name = "Juan"\nclip_count = "eight"\n')
    assert main(["run", str(tmp_path / "missing.mp4"), "--creator", "juan"]) == 1
    err = capsys.readouterr().err
    assert "juan.toml" in err and "clip_count" in err


def test_llm_with_no_usable_clips_stops_and_writes_no_timeline(
        lavfi_video, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GROQ_API_KEY", "x")
    setup_project(tmp_path)
    video = lavfi_video("nouse.mp4", seconds=70)
    monkeypatch.setattr(pipeline, "transcribe_step", lambda job, c, a, log: words_every(70))
    too_short = Candidates(clips=[Candidate(start="00:00:05", end="00:00:08", hook="h",
                                            reason="r", titles=["a", "b", "c"], score=9)])
    monkeypatch.setattr(pk, "call_llm", lambda prompt, model, log: too_short.model_dump_json())
    assert main(["run", str(video), "--creator", "juan"]) == 1
    job = _only_job_dir(tmp_path)
    assert (job / "candidates.json").exists()
    assert not (job / "timeline.json").exists()
    assert "no usable clips" in capsys.readouterr().err


def test_render_unknown_clip_id_is_refused(lavfi_video, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    setup_project(tmp_path)
    video = lavfi_video("unknown id.mp4", seconds=30)
    job = write_job(tmp_path, video, [_clip("c01", "00:00:01", "00:00:20")], words_every(30))
    assert main(["render", str(job.dir), "--clip", "c99", "--draft"]) == 1
    assert "c99" in capsys.readouterr().err
    assert not (job.clips_dir / "c01.mp4").exists()


def test_clip_past_video_end_is_refused(lavfi_video, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    setup_project(tmp_path)
    video = lavfi_video("short.mp4", seconds=30)
    job = write_job(tmp_path, video, [_clip("c01", "00:00:05", "00:01:00")], words_every(30))
    assert main(["render", str(job.dir), "--draft"]) == 1
    assert not (job.clips_dir / "c01.mp4").exists()


# ---- scenarios from the acceptance criteria ----

def test_frame_command_saves_a_png(lavfi_video, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    video = lavfi_video("frame src.mp4", seconds=10)
    assert main(["frame", str(video), "--at", "00:00:02"]) == 0
    out = video.with_name("frame_00-00-02.png")
    assert out.exists() and out.stat().st_size > 0


def test_rerender_one_clip_offline_leaves_others_untouched(lavfi_video, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    setup_project(tmp_path)
    video = lavfi_video("rerender.mp4", seconds=60)
    job = write_job(tmp_path, video,
                    [_clip("c01", "00:00:01", "00:00:20"), _clip("c02", "00:00:25", "00:00:45")],
                    words_every(60))
    assert main(["render", str(job.dir), "--draft"]) == 0
    other_before = (job.clips_dir / "c02.draft.mp4").stat().st_mtime_ns

    data = json.loads(job.timeline.read_text(encoding="utf-8"))
    data["clips"][0]["end"] = "00:00:15.00"
    job.timeline.write_text(json.dumps(data), encoding="utf-8")

    def no_network(*args, **kwargs):
        raise OSError("network call during render")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    assert main(["render", str(job.dir), "--clip", "c01", "--draft"]) == 0
    assert (job.clips_dir / "c02.draft.mp4").stat().st_mtime_ns == other_before
    assert probe(job.clips_dir / "c01.draft.mp4").duration == pytest.approx(14, abs=1.0)


def test_hand_edited_long_clip_renders_with_warning(lavfi_video, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    setup_project(tmp_path)
    video = lavfi_video("long edit.mp4", seconds=80)
    job = write_job(tmp_path, video, [_clip("c01", "00:00:00.50", "00:01:15.50")], words_every(80))
    assert main(["render", str(job.dir), "--draft"]) == 0
    assert "outside the 20-60 s guideline" in capsys.readouterr().out
    assert (job.clips_dir / "c01.draft.mp4").exists()
