from clipper.clipstate import fingerprint, is_stale, write_snapshot
from clipper.models import Clip
from factories import make_job


def test_fingerprint_ignores_labels_and_follows_edits():
    a = Clip(id="c01", start=10, end=40, hook="one", score=5)
    b = Clip(id="c01", start=10, end=40, hook="two", score=9, enabled=False, titles=["x"])
    assert fingerprint(a) == fingerprint(b)
    assert fingerprint(a) != fingerprint(Clip(id="c01", start=10, end=41))


def test_stale_none_without_snapshot_then_false_then_true(tmp_path):
    job = make_job(tmp_path)
    clip = Clip(id="c01", start=10, end=40)
    assert is_stale(job, clip) is None
    write_snapshot(job, clip)
    assert is_stale(job, clip) is False
    assert is_stale(job, clip.model_copy(update={"end": clip.end + 1})) is True
