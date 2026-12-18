import wave

import numpy as np
import pytest

from clipper.audio import extract_audio, make_chunks, spikes_from_samples
from clipper.probe import probe


def test_spike_found_in_burst():
    rate = 16000
    rng = np.random.default_rng(0)
    x = rng.normal(0, 0.01, 60 * rate).astype(np.float32)
    x[30 * rate:31 * rate] = rng.normal(0, 0.8, rate)
    s = spikes_from_samples(x, rate)
    assert len(s) == 1 and 29.9 <= s[0] <= 31.0


def test_min_gap_merges_close_spikes():
    rate = 16000
    x = np.full(60 * rate, 0.01, np.float32)
    x[10 * rate:10 * rate + 8000] = 0.9
    x[15 * rate:15 * rate + 8000] = 0.9
    assert len(spikes_from_samples(x, rate, min_gap=20)) == 1


@pytest.mark.ffmpeg
def test_extract_and_chunk(lavfi_video, tmp_path):
    v = lavfi_video("audio a.mp4", seconds=25)
    wav = extract_audio(v, tmp_path / "audio.wav", 0, probe(v))
    with wave.open(str(wav)) as w:
        assert (w.getnchannels(), w.getframerate()) == (1, 16000)
    chunks = make_chunks(wav, tmp_path / "chunks", chunk_s=10)
    assert [offset for _, offset in chunks] == [0, 10, 20]


@pytest.mark.ffmpeg
def test_extract_audio_missing_track_raises(lavfi_video, tmp_path):
    v = lavfi_video("silent.mp4", seconds=3, audio=False)
    with pytest.raises(ValueError, match="no audio track 0"):
        extract_audio(v, tmp_path / "a.wav", 0, probe(v))
