import pytest

from clipper.edit import Cut, cut_list, keep_ranges, remap
from clipper.models import Word


def W(t, s, e):
    return Word(start=s, end=e, word=t)


WORDS = [W("Okay", 0, .3), W("so", .3, .5), W("uh", 1.0, 1.2), W("the", 1.25, 1.4),
         W("car", 1.4, 1.7), W("exploded", 3.0, 3.5)]


def spans(cuts):
    return [(round(c.start, 2), round(c.end, 2), c.kind) for c in cuts]


def test_talk_cuts_with_min_remaining_off():
    cuts = cut_list(WORDS + [W("wow", 14.0, 14.5)], 0, 15.0, "talk", min_remaining=0)
    assert spans(cuts)[:3] == [(0.3, 0.5, "filler"), (1.0, 1.2, "filler"), (1.78, 2.92, "silence")]


def test_stream_only_always_fillers_and_long_gaps():
    cuts = cut_list(WORDS + [W("wow", 14.0, 14.5)], 0, 15.0, "stream", min_remaining=0)
    assert spans(cuts) == [(1.0, 1.2, "filler"), (3.58, 13.92, "silence")]


def test_like_as_real_word_kept():
    ws = [W("I", 0, .2), W("like", .2, .5), W("it", .5, .7)]
    assert cut_list(ws, 0, .7, "talk") == []


def test_keep_and_extra_cuts():
    ws = WORDS + [W("wow", 14.0, 14.5)]
    cuts = cut_list(ws, 0, 15.0, "stream", keep=[1.0], extra_cuts=[(14.5, 14.9)], min_remaining=0)
    assert (1.0, 1.2, "filler") not in spans(cuts)
    assert (14.5, 14.9, "manual") in spans(cuts)


def test_mostly_silent_clip_keeps_silence():
    ws = [W("Let's", 0, .3), W("go", .3, .6)]
    assert cut_list(ws, 0, 30.0, "stream") == []
    assert cut_list([], 0, 30.0, "talk") == []


def test_keep_ranges_and_remap():
    cuts = [Cut(1.0, 1.2, "filler"), Cut(1.78, 2.92, "silence")]
    assert keep_ranges(0, 4.0, cuts) == [(0, 1.0), (1.2, 1.78), (2.92, 4.0)]
    assert remap(0.5, 0, cuts) == 0.5
    assert remap(1.1, 0, cuts) is None
    assert remap(1.5, 0, cuts) == pytest.approx(1.3)
    assert remap(3.0, 0, cuts) == pytest.approx(1.66)
    assert remap(12.5, 10.0, []) == 2.5


def test_raw_cuts_and_cut_list_agree():
    from clipper.edit import raw_cuts
    words = [W("hi", 0, 1), W("there", 4, 5)]
    # The clip is mostly silent (1.96 s left of 10 s), so the mostly-silent fallback drops silence.
    raw = raw_cuts(words, 0, 10, "talk", ai_cuts=[(3.0, 4.2, "repeat")])
    assert [(round(c.start, 2), c.kind) for c in raw] == [(3.0, "ai")]
    merged = cut_list(words, 0, 10, "talk", ai_cuts=[(3.0, 4.2, "repeat")])
    assert all(c.end > c.start for c in merged)
    assert merged == sorted(merged, key=lambda c: c.start)
