import wave
import array

import pytest

from clipper.preview import preview_window, waveform_peaks


def test_window_clamps_to_source():
    assert preview_window(3, 30, 100) == (0.0, 45.0)
    assert preview_window(80, 99, 100) == (65.0, 100.0)


def test_waveform_peaks_are_per_bin_maxima(tmp_path):
    path = tmp_path / "a.wav"
    samples = array.array("h", [16384, -16384, 0, 0, 32767, 0, 0, 0])
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(4)
        w.writeframes(samples.tobytes())
    assert waveform_peaks(path, 0, 2, bins=2) == [0.5, 1.0]
    assert waveform_peaks(tmp_path / "missing.wav", 0, 1) == []


@pytest.mark.ffmpeg
def test_make_preview_writes_mp4_and_meta(tmp_path, lavfi_video, monkeypatch):
    import shutil
    from clipper import preview as preview_mod
    from clipper.models import Clip, CreatorConfig, Timeline
    from factories import make_job, setup_project
    setup_project(tmp_path)
    job = make_job(tmp_path, duration=60)
    shutil.copy(lavfi_video("src.mp4", seconds=40, size="1920x1080"), job.source)
    monkeypatch.setattr(preview_mod, "_layout_for_clip", lambda j, c, t, cr: ("center", cr.layout))
    clip = Clip(id="c01", start=10, end=20)
    tl = Timeline(source="x", creator="juan", default_layout="center", clips=[clip])
    out = preview_mod.make_preview(job, tl, clip, CreatorConfig(name="j"), tmp_path)
    meta = preview_mod.preview_meta(job, "c01")
    assert out.exists() and out.stat().st_size > 0
    assert meta["clip_start"] == 10 and meta["start"] == 0.0 and meta["end"] == 35.0
