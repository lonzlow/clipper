import json

import pytest

from clipper.models import TimelineError, check_timeline, load_timeline, save_timeline


def tl_dict(**clip):
    c = {"id": "c01", "start": "00:00:10.00", "end": "00:00:40.00"} | clip
    return {"schema_version": 1, "source": "a.mp4", "creator": "juan",
            "default_layout": "center", "clips": [c]}


def write(tmp_path, d):
    p = tmp_path / "timeline.json"
    p.write_text(json.dumps(d), encoding="utf-8")
    return p


def test_round_trip(tmp_path):
    p = write(tmp_path, tl_dict(start="00:12:34.2", end=784.0, word_fixes={"00:12:50.32": "Lucia"}))
    tl = load_timeline(p)
    assert tl.clips[0].start == 754.2
    assert tl.clips[0].word_fixes == {770.32: "Lucia"}
    save_timeline(tl, p)
    raw = json.loads(p.read_text(encoding="utf-8"))
    assert raw["clips"][0]["start"] == "00:12:34.20"
    assert raw["clips"][0]["word_fixes"] == {"00:12:50.32": "Lucia"}
    assert load_timeline(p) == tl


def test_end_before_start_names_clip_and_field(tmp_path):
    d = tl_dict(id="c03", start="00:01:00", end="00:00:30")
    with pytest.raises(TimelineError, match=r"c03.*end"):
        load_timeline(write(tmp_path, d))


def test_unknown_layout_names_clip_and_field(tmp_path):
    with pytest.raises(TimelineError, match=r"c01.*layout"):
        load_timeline(write(tmp_path, tl_dict(layout="vertical")))


def test_bad_time_string(tmp_path):
    with pytest.raises(TimelineError, match=r"c01.*start"):
        load_timeline(write(tmp_path, tl_dict(start="12:xx")))


def test_check_timeline(tmp_path):
    tl = load_timeline(write(tmp_path, tl_dict(start=10, end=120)))
    with pytest.raises(TimelineError, match=r"c01.*end"):
        check_timeline(tl, duration=100)
    tl = load_timeline(write(tmp_path, tl_dict(start=10, end=85)))
    assert any("c01" in w for w in check_timeline(tl, duration=100))
    tl = load_timeline(write(tmp_path, tl_dict(enabled=False, start=10, end=120)))
    assert check_timeline(tl, duration=100) == []
