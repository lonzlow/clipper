from clipper.models import Clip, CreatorConfig, Timeline, Transcript, Word
from clipper.report import render_review, render_titles


def W(t, s, e):
    return Word(start=s, end=e, word=t)


def _transcript():
    words = [W("Okay", 0, .3), W("so", .3, .5), W("uh", 1.0, 1.2), W("the", 1.25, 1.4),
             W("car", 1.4, 1.7), W("exploded", 3.0, 3.5)]
    words += [W("and", 4.0 + i * 0.5, 4.4 + i * 0.5) for i in range(20)]
    words.append(W("wow", 14.0, 14.5))
    return Transcript(backend="t", language="en", duration=20, segments=[], words=words)


def _timeline():
    clips = [
        Clip(id="c01", enabled=True, start=0, end=15.0, hook="Boom", reason="Big moment",
             titles=["One", "Two", "Three"], score=9),
        Clip(id="c02", enabled=False, start=0, end=15.0, hook="Quiet", reason="", titles=["X"], score=3),
    ]
    return Timeline(source="a.mp4", creator="juan", default_layout="center", clips=clips)


def test_review_marks_cuts_and_times():
    text = render_review(_timeline(), _transcript(), CreatorConfig(name="J"))
    assert "~~uh~~" in text
    assert '- 00:00:01.00 → 00:00:01.20 filler "uh"' in text
    assert "silence 1.14s" in text
    assert text.index("## c01") < text.index("## c02")


def test_titles_only_enabled():
    text = render_titles(_timeline())
    assert "## c01" in text and "- One" in text
    assert "c02" not in text
