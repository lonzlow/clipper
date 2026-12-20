import json
import logging
import shutil

import pytest

from clipper.aiedit import ClipEdit, EditCut, EditWordFix, ai_edit, apply_edits, build_edit_prompt
from clipper.edit import cut_list
from clipper.job import create_job
from clipper.models import AppConfig, Clip, Timeline, Transcript, Word, load_timeline, save_timeline
from clipper.models import Segment
from factories import ROOT, default_app, default_creator, setup_project


def words_every(n, step=1.0, start=0.0, dur=0.5):
    return [Word(start=start + i * step, end=start + i * step + dur, word=f"w{i}") for i in range(n)]


def make_clip(start=0.0, end=20.0, cid="c01"):
    return Clip(id=cid, start=start, end=end)


def test_apply_edits_snaps_cut_to_word_boundaries():
    clip = make_clip(0, 20)
    ws = words_every(20)
    edit = ClipEdit(id="c01", cuts=[EditCut(start="00:00:05.20", end="00:00:06.90", reason="repeat")])
    apply_edits(clip, edit, ws)
    assert len(clip.ai_cuts) == 1
    assert clip.ai_cuts[0].start == pytest.approx(5.0)
    assert clip.ai_cuts[0].end == pytest.approx(6.5)


def test_apply_edits_drops_cut_outside_clip_and_reports_it():
    clip = make_clip(10, 30)
    edit = ClipEdit(id="c01", cuts=[EditCut(start="00:00:02.00", end="00:00:03.00", reason="ramble")])
    notes = apply_edits(clip, edit, words_every(40))
    assert clip.ai_cuts == []
    assert any("outside the clip" in n for n in notes)


def test_apply_edits_enforces_20_percent_budget():
    clip = make_clip(0, 20)              # budget = 4 s
    ws = words_every(20)
    cuts = [EditCut(start=f"00:00:{i * 4:02d}.00", end=f"00:00:{i * 4 + 3:02d}.00", reason="ramble")
            for i in range(3)]          # three 3-second cuts = 9 s
    notes = apply_edits(clip, ClipEdit(id="c01", cuts=cuts), ws)
    assert sum(c.end - c.start for c in clip.ai_cuts) <= 4.0
    assert any("more than 20%" in n for n in notes)


def test_apply_edits_caps_cut_count():
    clip = make_clip(0, 60)
    cuts = [EditCut(start=f"00:00:{i * 5:02d}.00", end=f"00:00:{i * 5 + 0.5:04.1f}", reason="repeat")
            for i in range(8)]
    apply_edits(clip, ClipEdit(id="c01", cuts=cuts), words_every(60))
    assert len(clip.ai_cuts) <= 3


def test_word_fix_replaces_existing_word_only():
    clip = make_clip(0, 20)
    ws = [Word(start=2.0, end=2.4, word="Vice"), Word(start=3.0, end=3.4, word="Siti")]
    edit = ClipEdit(id="c01", word_fixes=[EditWordFix(time="00:00:02.00", word="Vice City"),
                                          EditWordFix(time="00:00:09.00", word="ghost")])
    apply_edits(clip, edit, ws)
    assert clip.word_fixes == {2.0: "Vice City"}


def test_emphasis_limited_and_matched_to_words():
    clip = make_clip(0, 20)
    ws = words_every(20)
    edit = ClipEdit(id="c01", emphasis=["00:00:01.00", "00:00:02.00", "00:00:03.00", "00:00:04.00",
                                        "00:00:19.00"])
    apply_edits(clip, edit, ws)
    assert clip.emphasis == [1.0, 2.0, 3.0]


def test_ai_cut_is_undone_by_keep_and_shows_in_cut_list():
    ws = words_every(10)
    cut = cut_list(ws, 0.0, 10.0, "talk", ai_cuts=[(4.0, 5.0, "repeat")])
    assert [c.kind for c in cut] == ["ai"]
    undone = cut_list(ws, 0.0, 10.0, "talk", keep=[4.0], ai_cuts=[(4.0, 5.0, "repeat")])
    assert undone == []


def test_ai_cuts_and_emphasis_round_trip_through_timeline(tmp_path):
    clip = make_clip(12.5, 40.0)
    clip.ai_cuts = [__import__("clipper.models", fromlist=["AiCut"]).AiCut(start=20.0, end=21.5, reason="false_start")]
    clip.emphasis = [30.25]
    tl = Timeline(source="x.mp4", creator="demo", default_layout="center", clips=[clip])
    path = tmp_path / "timeline.json"
    save_timeline(tl, path)
    raw = json.loads(path.read_text(encoding="utf-8"))["clips"][0]
    assert raw["ai_cuts"] == [{"start": "00:00:20.00", "end": "00:00:21.50", "reason": "false_start"}]
    assert raw["emphasis"] == ["00:00:30.25"]
    back = load_timeline(path).clips[0]
    assert back.ai_cuts[0].reason == "false_start" and back.emphasis == [30.25]


def test_build_edit_prompt_lists_words_per_clip():
    clip = make_clip(0, 3, cid="c07")
    ws = [Word(start=0.5, end=0.9, word="hello"), Word(start=9.0, end=9.4, word="outside")]
    p = build_edit_prompt([clip], ws, "T:\n{clips}")
    assert "## c07" in p and "[00:00:00.50] hello" in p and "outside" not in p


class FakeLLM:
    def __init__(self, text=None, error=None):
        self.text, self.error, self.calls = text, error, 0

    def __call__(self, prompt, model, log, schema=None):
        self.calls += 1
        if self.error:
            raise self.error
        return self.text


def _job_with_timeline(tmp_path, monkeypatch):
    root = tmp_path
    setup_project(root, creator_toml='name = "Demo"\n')
    shutil.copy(ROOT / "prompts" / "edit.md", root / "prompts" / "edit.md")
    video = tmp_path / "in.mp4"
    video.write_bytes(b"x")
    from clipper.probe import SourceInfo
    monkeypatch.setattr("clipper.job.probe", lambda p: SourceInfo(duration=60.0, width=1920, height=1080,
                                                                  fps=30.0, audio_tracks=1))
    job = create_job(video, "juan", root)
    job.transcript.write_text(Transcript(
        backend="test", language="en", duration=60.0,
        segments=[Segment(start=0, end=20, text="hello there")],
        words=words_every(40)).model_dump_json(), encoding="utf-8")
    tl = Timeline(source=str(video), creator="juan", default_layout="center",
                  clips=[Clip(id="c01", start=0, end=20, enabled=True)])
    save_timeline(tl, job.timeline)
    return root, job, tl


def test_pass_writes_edits_and_is_cached(tmp_path, monkeypatch):
    root, job, tl = _job_with_timeline(tmp_path, monkeypatch)
    fake = FakeLLM(text=json.dumps({"clips": [{"id": "c01", "cuts": [
        {"start": "00:00:05.00", "end": "00:00:06.00", "reason": "repeat"}], "word_fixes": [],
        "emphasis": ["00:00:02.00"]}]}))
    monkeypatch.setattr("clipper.aiedit.call_llm", fake)
    tl = ai_edit(job, tl, _transcript(job), AppConfig(llm_model="m"), root, logging.getLogger("t"))
    assert fake.calls == 1 and tl.clips[0].ai_cuts[0].reason == "repeat"
    tl2 = ai_edit(job, tl, _transcript(job), AppConfig(llm_model="m"), root, logging.getLogger("t"))
    assert fake.calls == 1 and tl2.clips[0].ai_cuts  # cached, no second call


def test_pass_keeps_hand_edits_on_rerun(tmp_path, monkeypatch):
    root, job, tl = _job_with_timeline(tmp_path, monkeypatch)
    fake = FakeLLM(text=json.dumps({"clips": [{"id": "c01", "cuts": [], "word_fixes": [],
                                                 "emphasis": []}]}))
    monkeypatch.setattr("clipper.aiedit.call_llm", fake)
    ai_edit(job, tl, _transcript(job), AppConfig(llm_model="m"), root, logging.getLogger("t"))
    tl.clips[0].emphasis = [3.0]                       # hand edit after the AI pass
    ai_edit(job, tl, _transcript(job), AppConfig(llm_model="m"), root, logging.getLogger("t"), force=True)
    assert fake.calls == 1                             # clip skipped, no call made


def test_failed_pass_keeps_timeline_and_does_not_raise(tmp_path, monkeypatch):
    root, job, tl = _job_with_timeline(tmp_path, monkeypatch)
    monkeypatch.setattr("clipper.aiedit.call_llm", FakeLLM(error=RuntimeError("quota")))
    out = ai_edit(job, tl, _transcript(job), AppConfig(llm_model="m"), root, logging.getLogger("t"))
    assert out.clips[0].ai_cuts == []
    assert not (job.dir / "edits.json").exists()


def _transcript(job):
    return Transcript.model_validate_json(job.transcript.read_text(encoding="utf-8"))


def test_state_hash_survives_save_and_reload(tmp_path):
    from clipper.aiedit import _state_hash
    from clipper.models import AiCut
    clip = make_clip(0, 40)
    clip.ai_cuts = [AiCut(start=5.1234, end=6.9876, reason="repeat")]
    clip.emphasis = [12.3456]
    before = _state_hash(clip)
    path = tmp_path / "timeline.json"
    save_timeline(Timeline(source="x", creator="c", default_layout="center", clips=[clip]), path)
    assert _state_hash(load_timeline(path).clips[0]) == before
