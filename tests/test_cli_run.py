import json
import shutil
from pathlib import Path

import pytest

import clipper.pick as pk
import clipper.pipeline as pipeline
import clipper.cli as cli
from clipper.aiedit import EditBatch
from clipper.cli import main
from clipper.models import Candidate, Candidates, Segment, Transcript, Word

ROOT = Path(__file__).resolve().parents[1]


def _transcript():
    words = [Word(start=k * .5, end=k * .5 + .4, word="word") for k in range(140)]
    return Transcript(backend="fake", language="en", duration=70, segments=[
        Segment(start=0, end=70, text="word " * 140)], words=words)


def _cands():
    def c(s, e, score):
        return Candidate(start=s, end=e, hook="Hook line", reason="Reason",
                         titles=["T1", "T2", "T3"], score=score)
    return Candidates(clips=[c("00:00:05", "00:00:30", 9), c("00:00:35", "00:01:00", 7)])


@pytest.mark.ffmpeg
def test_run_end_to_end_with_caching(lavfi_video, tmp_path, monkeypatch):
    video = lavfi_video("run test.mp4", seconds=70)
    shutil.copy(ROOT / "config.toml", tmp_path / "config.toml")
    (tmp_path / "creators").mkdir()
    (tmp_path / "creators" / "juan.toml").write_text('name = "Juan"\n', encoding="utf-8")
    (tmp_path / "fonts").mkdir()
    (tmp_path / "prompts").mkdir()
    shutil.copy(ROOT / "prompts" / "pick.md", tmp_path / "prompts" / "pick.md")
    shutil.copy(ROOT / "prompts" / "edit.md", tmp_path / "prompts" / "edit.md")
    (tmp_path / ".env").write_text("", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    llm_calls = []
    transcribe_calls = []

    def fake_transcribe(job, creator, app, log):
        transcribe_calls.append(1)
        return _transcript()

    def fake_llm(prompt, model, log, schema=None):
        if schema is EditBatch:           # the AI edit pass: no edits proposed
            return EditBatch(clips=[]).model_dump_json()
        llm_calls.append(1)               # clip picking
        log.info("llm attempt 1")
        return _cands().model_dump_json()

    monkeypatch.setattr(pipeline, "transcribe_step", fake_transcribe)
    monkeypatch.setattr(pk, "call_llm", fake_llm)
    monkeypatch.setattr("clipper.aiedit.call_llm", fake_llm)

    assert main(["run", str(video), "--creator", "juan"]) == 0
    job = next((tmp_path / "jobs").iterdir())
    for name in ("timeline.json", "review.md", "titles.md", "clips/c01.mp4", "clips/c02.mp4"):
        assert (job / name).exists(), name
    assert len(transcribe_calls) == 1 and len(llm_calls) == 1
    assert (job / "log.txt").read_text(encoding="utf-8").count("llm attempt 1") == 1

    # Hand edit: disable c02. A plain re-run must not transcribe or call the LLM again.
    data = json.loads((job / "timeline.json").read_text(encoding="utf-8"))
    data["clips"][1]["enabled"] = False
    (job / "timeline.json").write_text(json.dumps(data), encoding="utf-8")
    edited = (job / "timeline.json").read_text(encoding="utf-8")
    assert main(["run", str(video), "--creator", "juan"]) == 0
    assert len(transcribe_calls) == 1 and len(llm_calls) == 1
    assert (job / "timeline.json").read_text(encoding="utf-8") == edited

    # --force pick replaces the timeline but keeps a backup of the edited one.
    assert main(["run", str(video), "--creator", "juan", "--force", "pick"]) == 0
    assert len(llm_calls) == 2 and len(transcribe_calls) == 1
    assert len(list(job.glob("timeline.*.bak.json"))) == 1
