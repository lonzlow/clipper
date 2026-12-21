from clipper.models import Clip, CreatorConfig, Transcript, Word
from clipper.view import clip_view
from factories import make_job


def _transcript():
    words = [Word(start=0, end=0.4, word="a"), Word(start=2.0, end=2.3, word="um"),
             Word(start=2.4, end=2.8, word="b"), Word(start=4.5, end=4.9, word="c")]
    return Transcript(backend="t", language="en", duration=5, segments=[], words=words)


def test_view_marks_words_bands_and_parts(tmp_path):
    job = make_job(tmp_path)
    clip = Clip(id="c01", start=0, end=5, word_fixes={2.4: ""})
    v = clip_view(job, clip, CreatorConfig(name="t"), _transcript())
    um = next(w for w in v["words"] if w["original"] == "um")
    assert um["cut"] is True and um["hidden"] is False
    b = next(w for w in v["words"] if w["original"] == "b")
    assert b["hidden"] is True and b["text"] == ""
    filler = next(c for c in v["cuts"] if c["kind"] == "filler")
    assert filler["parts"][0]["ref"]["type"] == "keep"
    assert filler["parts"][0]["ref"]["value"] == 2.0
    assert v["final_length"] == round(5 - sum(c["end"] - c["start"] for c in v["cuts"]), 3)


def test_manual_cut_becomes_a_manual_part(tmp_path):
    job = make_job(tmp_path)
    clip = Clip(id="c01", start=0, end=5, extra_cuts=[("00:00:04.00", "00:00:04.80")])
    v = clip_view(job, clip, CreatorConfig(name="t"), _transcript())
    manual = [p for c in v["cuts"] for p in c["parts"] if p["kind"] == "manual"]
    assert manual and manual[0]["ref"] == {"type": "manual", "start": 4.0, "end": 4.8}
