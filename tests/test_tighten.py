import json
import logging
import shutil

import pytest

from clipper.models import AppConfig, Clip, Segment, Transcript, Word
from clipper.tighten import propose
from factories import ROOT


def _transcript(duration=60.0):
    words = [Word(start=k * 0.5, end=k * 0.5 + 0.4, word=f"w{k}") for k in range(120)]
    return Transcript(backend="t", language="en", duration=duration,
                      segments=[Segment(start=0, end=60, text="x")], words=words)


def _root(tmp_path):
    (tmp_path / "prompts").mkdir()
    shutil.copy(ROOT / "prompts" / "tighten.md", tmp_path / "prompts" / "tighten.md")
    return tmp_path


def _fake(payload):
    def call(prompt, model, log, schema=None):
        return json.dumps(payload)
    return call


def test_valid_proposal_applies_new_range_and_cut(tmp_path, monkeypatch):
    monkeypatch.setattr("clipper.tighten.call_llm", _fake({
        "start": "00:00:10.00", "end": "00:00:40.00", "reason": "trimmed intro",
        "cuts": [{"start": "00:00:20.00", "end": "00:00:21.00", "reason": "repeat"}]}))
    clip = Clip(id="c01", start=0, end=50)
    new, reason = propose(clip, _transcript(), AppConfig(llm_model="m"), _root(tmp_path),
                          logging.getLogger("t"))
    assert (new.start, new.end) == (10.0, 40.0)
    assert [c.reason for c in new.ai_cuts] == ["repeat"]
    assert reason == "trimmed intro"


def test_proposal_outside_20_to_60_seconds_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr("clipper.tighten.call_llm", _fake({
        "start": "00:00:10.00", "end": "00:00:15.00", "reason": "too short", "cuts": []}))
    with pytest.raises(ValueError, match="20-60 s"):
        propose(Clip(id="c01", start=0, end=50), _transcript(), AppConfig(llm_model="m"),
                _root(tmp_path), logging.getLogger("t"))


def test_proposal_past_end_of_video_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr("clipper.tighten.call_llm", _fake({
        "start": "00:00:30.00", "end": "00:01:30.00", "reason": "x", "cuts": []}))
    with pytest.raises(ValueError, match="after the video"):
        propose(Clip(id="c01", start=0, end=50), _transcript(60.0), AppConfig(llm_model="m"),
                _root(tmp_path), logging.getLogger("t"))
