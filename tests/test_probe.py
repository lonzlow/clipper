import pytest

from clipper.probe import grab_frame, probe


@pytest.mark.ffmpeg
def test_probe(lavfi_video):
    info = probe(lavfi_video("probe a b.mp4", seconds=3))
    assert (info.width, info.height, info.audio_tracks) == (1920, 1080, 1)
    assert info.duration == pytest.approx(3, abs=0.1)
    assert info.fps == pytest.approx(30)


@pytest.mark.ffmpeg
def test_grab_frame(lavfi_video, tmp_path):
    out = grab_frame(lavfi_video("frame.mp4", seconds=3), 1.0, tmp_path / "f.png")
    assert out.stat().st_size > 0
