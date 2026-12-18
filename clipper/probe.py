"""ffprobe wrapper and still-frame grabbing."""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path


@dataclass(frozen=True)
class SourceInfo:
    duration: float
    width: int
    height: int
    fps: float
    audio_tracks: int


def _rate(text: str) -> float:
    try:
        return float(Fraction(text or "0"))
    except (ValueError, ZeroDivisionError):
        return 0.0


def probe(path: Path) -> SourceInfo:
    cmd = ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {path.name}: {res.stderr.strip()}")
    data = json.loads(res.stdout)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise ValueError(f"{path.name} has no video stream")
    fps = _rate(video.get("avg_frame_rate", "")) or _rate(video.get("r_frame_rate", ""))
    if not fps:
        raise ValueError(f"{path.name}: could not read frame rate")
    duration = float(data.get("format", {}).get("duration") or video.get("duration") or 0)
    return SourceInfo(
        duration=duration,
        width=int(video["width"]),
        height=int(video["height"]),
        fps=fps,
        audio_tracks=sum(1 for s in streams if s.get("codec_type") == "audio"),
    )


def grab_frame(video: Path, at: float, out: Path) -> Path:
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
           "-ss", str(at), "-i", str(video), "-frames:v", "1", str(out)]
    subprocess.run(cmd, check=True)
    return out
