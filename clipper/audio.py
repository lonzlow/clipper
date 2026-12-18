"""Audio extraction, chunking for upload, and loudness spike detection."""
from __future__ import annotations

import subprocess
import wave
from pathlib import Path

import numpy as np

from clipper.probe import SourceInfo


def _ffmpeg(args: list[str]) -> None:
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], check=True)


def extract_audio(video: Path, out_wav: Path, track: int, info: SourceInfo) -> Path:
    if track >= info.audio_tracks:
        raise ValueError(f"{video.name} has no audio track {track} (found {info.audio_tracks})")
    _ffmpeg(["-i", str(video), "-map", f"0:a:{track}", "-ac", "1", "-ar", "16000",
             "-c:a", "pcm_s16le", str(out_wav)])
    return out_wav


def make_chunks(wav: Path, out_dir: Path, chunk_s: float = 600) -> list[tuple[Path, float]]:
    """Split the wav into mp3 chunks small enough for upload. Returns (path, offset_seconds)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav)) as w:
        total = w.getnframes() / w.getframerate()
    chunks: list[tuple[Path, float]] = []
    offset = 0.0
    while offset < total:
        path = out_dir / f"{len(chunks):03d}.mp3"
        _ffmpeg(["-ss", str(offset), "-t", str(chunk_s), "-i", str(wav),
                 "-ac", "1", "-ar", "16000", "-b:a", "32k", str(path)])
        chunks.append((path, offset))
        offset += chunk_s
    return chunks


def spikes_from_samples(samples: np.ndarray, rate: int, window: float = 0.5,
                        k: float = 4.0, min_db: float = 6.0, min_gap: float = 20.0) -> list[float]:
    """Times (s) of loud windows: RMS above median + max(k*MAD, min_db), at least min_gap apart."""
    n = int(window * rate)
    m = len(samples) // n if n else 0
    if m == 0:
        return []
    frames = samples[: m * n].reshape(m, n).astype(np.float64)
    db = 20 * np.log10(np.sqrt(np.mean(frames ** 2, axis=1)) + 1e-9)
    med = np.median(db)
    mad = np.median(np.abs(db - med))
    idx = np.where(db > med + max(k * mad, min_db))[0]
    kept: list[float] = []
    for i in idx[np.argsort(-db[idx])]:
        t = float(i * window)
        if all(abs(t - s) >= min_gap for s in kept):
            kept.append(t)
    return sorted(kept)


def loudness_spikes(wav: Path) -> list[float]:
    with wave.open(str(wav)) as w:
        rate = w.getframerate()
        raw = w.readframes(w.getnframes())
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return spikes_from_samples(samples, rate)
