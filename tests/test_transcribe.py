import logging

from factories import default_app, default_creator, make_job
from clipper.models import Segment, Word
from clipper.transcribe import build_whisper_prompt, drop_hallucinations, stitch


def test_stitch_applies_offsets():
    a = ([Segment(start=0, end=2, text="hi")], [Word(start=0, end=0.5, word="hi")])
    b = ([Segment(start=1, end=3, text="yo")], [Word(start=1, end=1.4, word="yo")])
    segs, words = stitch([(0, *a), (600, *b)])
    assert [s.start for s in segs] == [0, 601]
    assert [w.end for w in words] == [0.5, 601.4]


def test_drop_high_no_speech():
    segs = [Segment(start=0, end=2, text="real"),
            Segment(start=2, end=4, text="music", no_speech_prob=0.9)]
    words = [Word(start=0.5, end=1, word="real"), Word(start=2.5, end=3, word="music")]
    s, w = drop_hallucinations(segs, words)
    assert [x.text for x in s] == ["real"]
    assert [x.word for x in w] == ["real"]


def test_drop_repeated_runs():
    segs = [Segment(start=i, end=i + 1, text="Thanks for watching!") for i in range(3)]
    segs.append(Segment(start=3, end=4, text="ok"))
    s, _ = drop_hallucinations(segs, [])
    assert [x.text for x in s] == ["ok"]


def test_prompt_keeps_vocab_and_fillers():
    p = build_whisper_prompt("GTA VI, Lucia")
    assert p.startswith("GTA VI, Lucia") and "uh" in p


def test_transcribe_stitches_chunks(monkeypatch, tmp_path):
    import clipper.transcribe as t

    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setattr(t, "make_chunks",
                        lambda wav, d, chunk_s=600: [(tmp_path / "0", 0), (tmp_path / "1", 600)])
    monkeypatch.setattr(t, "groq_chunk",
                        lambda p, m, pr: ([Segment(start=0, end=1, text="a")],
                                          [Word(start=0, end=1, word="a")]))
    tr = t.transcribe(make_job(tmp_path, duration=1200), default_creator(), default_app(),
                      logging.getLogger("test"))
    assert [w.start for w in tr.words] == [0, 600]
    assert tr.backend == "groq:whisper-large-v3"


def test_rate_limit_falls_back_to_local_for_remaining_chunks(monkeypatch, tmp_path):
    import clipper.transcribe as t
    from clipper.models import AppConfig, CreatorConfig

    monkeypatch.setenv("GROQ_API_KEY", "x")
    chunks = [(tmp_path / "0", 0), (tmp_path / "1", 600)]
    monkeypatch.setattr(t, "make_chunks", lambda wav, d, chunk_s=600: chunks)

    def groq_or_limit(path, model, prompt, index, log):
        if index == 1:
            raise t.RateLimitedError(1)
        return [Segment(start=0, end=1, text="a")], [Word(start=0, end=1, word="groq")]

    monkeypatch.setattr(t, "_chunk_with_retry", groq_or_limit)
    monkeypatch.setattr(t, "local_transcribe",
                        lambda p, m, pr: ([Segment(start=0, end=1, text="b")],
                                          [Word(start=0, end=0.5, word="local")]))
    app = AppConfig(llm_model="x", fallback_to_local=True)
    tr = t.transcribe(make_job(tmp_path, duration=1200), CreatorConfig(name="T"), app,
                      logging.getLogger("test"))
    assert [w.start for w in tr.words] == [0, 600]
    assert [w.word for w in tr.words] == ["groq", "local"]
    assert tr.backend == "groq+local"


def test_rate_limit_without_fallback_raises(monkeypatch, tmp_path):
    import pytest
    import clipper.transcribe as t
    from clipper.models import AppConfig, CreatorConfig

    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setattr(t, "make_chunks", lambda wav, d, chunk_s=600: [(tmp_path / "0", 0)])

    def limited(path, model, prompt, index, log):
        raise t.RateLimitedError(index)

    monkeypatch.setattr(t, "_chunk_with_retry", limited)
    app = AppConfig(llm_model="x", fallback_to_local=False)
    with pytest.raises(t.RateLimitedError):
        t.transcribe(make_job(tmp_path), CreatorConfig(name="T"), app, logging.getLogger("test"))


def test_local_backend_runs_whole_file(monkeypatch, tmp_path):
    import clipper.transcribe as t
    from clipper.models import AppConfig, CreatorConfig

    monkeypatch.setattr(t, "local_transcribe",
                        lambda p, m, pr: ([Segment(start=0, end=1, text="x")],
                                          [Word(start=2, end=2.5, word="x")]))
    creator = CreatorConfig(name="T", transcribe={"backend": "local"})
    tr = t.transcribe(make_job(tmp_path), creator, AppConfig(llm_model="x"), logging.getLogger("test"))
    assert tr.backend == "local:small.en" and tr.words[0].start == 2


def test_transcribe_requires_key(monkeypatch, tmp_path):
    import pytest
    import clipper.transcribe as t

    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        t.transcribe(make_job(tmp_path), default_creator(), default_app(), logging.getLogger("test"))
