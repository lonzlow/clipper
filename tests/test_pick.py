import json
import logging

import pytest

from clipper.models import Candidate, Candidates, CreatorConfig, Segment, Transcript, Word
from clipper.pick import build_prompt, pick, to_timeline
from factories import default_app, make_job


def test_build_prompt_orders_spikes():
    tr = Transcript(backend="t", language="en", duration=100, words=[],
                    segments=[Segment(start=0, end=5, text="Hello there"),
                              Segment(start=65, end=70, text="No way!")])
    p = build_prompt(tr, [66.4], "X\n{transcript}\nY")
    assert "[00:00:00] Hello there\n[00:01:05] No way!\n[00:01:06] (LOUD)" in p


def C(s, e, score):
    return Candidate(start=s, end=e, hook="h", reason="r", titles=["a", "b", "c"], score=score)


def _words():
    return [Word(start=k * .5, end=k * .5 + .4, word="w") for k in range(400)]


def test_to_timeline_validates_snaps_ranks():
    tr = Transcript(backend="t", language="en", duration=200, segments=[], words=_words())
    cands = Candidates(clips=[C("00:00:10.2", "00:00:40.3", 9), C("00:00:30", "00:01:00", 7),
                              C("00:01:40", "00:01:50", 8), C("00:02:00", "00:02:55", 6),
                              C("00:03:10", "00:04:20", 5)])
    tl, dropped = to_timeline(cands, tr, 200, "juan", CreatorConfig(name="J", clip_count=1), "a.mp4")
    assert [(c.id, c.start, c.end, c.enabled) for c in tl.clips] == [
        ("c01", 10.0, 40.4, True), ("c02", 120.0, 174.9, False)]
    assert len(dropped) == 3


def test_pick_keeps_edits_and_backs_up_on_force(tmp_path, monkeypatch):
    import clipper.pick as pk

    calls = []
    cands = Candidates(clips=[C("00:00:10.0", "00:00:40.0", 9)])

    def fake_llm(prompt, model, log):
        calls.append(prompt)
        return cands.model_dump_json()

    monkeypatch.setattr(pk, "call_llm", fake_llm)
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "pick.md").write_text("{transcript}", encoding="utf-8")
    job = make_job(tmp_path, duration=200)
    job.loudness.write_text("[]", encoding="utf-8")
    job.transcript.write_text(Transcript(backend="t", language="en", duration=200, segments=[],
                                         words=_words()).model_dump_json(), encoding="utf-8")
    creator = CreatorConfig(name="J")
    log = logging.getLogger("test")

    pick(job, "juan", creator, default_app(), tmp_path, log)
    assert len(calls) == 1 and job.timeline.exists()

    data = json.loads(job.timeline.read_text(encoding="utf-8"))
    data["clips"][0]["enabled"] = False
    job.timeline.write_text(json.dumps(data), encoding="utf-8")
    edited = job.timeline.read_text(encoding="utf-8")

    pick(job, "juan", creator, default_app(), tmp_path, log)
    assert len(calls) == 1
    assert job.timeline.read_text(encoding="utf-8") == edited

    pick(job, "juan", creator, default_app(), tmp_path, log, force=True)
    assert len(calls) == 2
    backups = list(job.dir.glob("timeline.*.bak.json"))
    assert len(backups) == 1
    assert json.loads(backups[0].read_text(encoding="utf-8"))["clips"][0]["enabled"] is False
