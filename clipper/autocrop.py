"""Automatic crop placement. Faces are found on sampled frames with OpenCV's bundled Haar detector
(offline, no model download). One placement per clip: the median face position decides it, so the
crop never moves during a clip. Results are cached in the job folder (faces.json)."""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import cv2
import numpy as np

from clipper.job import Job, atomic_write_text

SAMPLE_FPS = 1.0
SAMPLE_W = 480
SPLIT_SEPARATION = 0.30      # two faces this far apart (fraction of width) count as two people
TWO_FACE_SHARE = 0.6         # share of sampled frames that must show two people for split
ONE_FACE_SHARE = 0.5         # share of frames with a face needed for a center/stacked placement
PANEL_ASPECT = 1080 / 960    # split and stacked panels are full width, so aspect = width / height
Face = tuple[float, float, float]   # (cx, cy, w), normalised to the frame (0..1)

_cascade_cache: cv2.CascadeClassifier | None = None


@dataclass
class Placement:
    mode: Literal["center", "split", "none"]
    faces: list[Face]   # center: one face; split: [left, right]; none: empty


def _cascade() -> cv2.CascadeClassifier:
    global _cascade_cache
    if _cascade_cache is None:
        _cascade_cache = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    return _cascade_cache


def sample_frames(src: Path, start: float, duration: float, src_w: int, src_h: int) -> np.ndarray:
    sh = max(2, round(src_h * SAMPLE_W / src_w))
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{start:.3f}", "-t", f"{duration:.3f}",
           "-i", str(src), "-vf", f"fps={SAMPLE_FPS},scale={SAMPLE_W}:{sh}",
           "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"]
    res = subprocess.run(cmd, capture_output=True, check=False)
    if res.returncode != 0:
        tail = res.stderr.decode("utf-8", errors="replace")[-300:]
        raise RuntimeError(f"ffmpeg failed while sampling frames: {tail}")
    n = len(res.stdout) // (SAMPLE_W * sh)
    return np.frombuffer(res.stdout[: n * SAMPLE_W * sh], dtype=np.uint8).reshape(n, sh, SAMPLE_W)


def detect(frames: np.ndarray) -> list[list[Face]]:
    cas = _cascade()
    h, w = frames.shape[1], frames.shape[2]
    out: list[list[Face]] = []
    for frame in frames:
        boxes = cas.detectMultiScale(frame, scaleFactor=1.1, minNeighbors=5, minSize=(24, 24))
        out.append([((x + bw / 2) / w, (y + bh / 2) / h, bw / w) for x, y, bw, bh in boxes])
    return out


def analyse_clip(job: Job, clip_id: str, start: float, end: float) -> list[list[Face]]:
    """Per-second face detections for one clip, cached in faces.json."""
    cache_path = job.dir / "faces.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    hit = cache.get(clip_id)
    if hit and hit["start"] == start and hit["end"] == end:
        return [[tuple(f) for f in frame] for frame in hit["frames"]]
    frames = sample_frames(job.source, start, end - start, job.info.width, job.info.height)
    per_frame = detect(frames)
    cache[clip_id] = {"start": start, "end": end, "frames": per_frame}
    atomic_write_text(cache_path, json.dumps(cache))
    return per_frame


def _median_face(faces: list[Face]) -> Face:
    arr = np.array(faces)
    return tuple(float(v) for v in np.median(arr, axis=0))  # type: ignore[return-value]


def decide(per_frame: list[list[Face]]) -> Placement:
    n = len(per_frame)
    if n == 0:
        return Placement("none", [])
    ordered = [sorted(f, key=lambda t: t[0]) for f in per_frame]
    two = [f for f in ordered if len(f) >= 2 and f[-1][0] - f[0][0] >= SPLIT_SEPARATION]
    if len(two) >= TWO_FACE_SHARE * n:
        return Placement("split", [_median_face([f[0] for f in two]), _median_face([f[-1] for f in two])])
    one = [max(f, key=lambda t: t[2]) for f in per_frame if f]   # the largest face is the speaker
    if len(one) >= ONE_FACE_SHARE * n:
        return Placement("center", [_median_face(one)])
    return Placement("none", [])


def _clamp(v: int, lo: int, hi: int) -> int:
    return max(lo, min(v, hi))


def box_around(face: Face, src_w: int, src_h: int, w: int, h: int) -> tuple[int, int, int, int]:
    cx, cy = face[0] * src_w, face[1] * src_h
    x = _clamp(round(cx - w / 2), 0, src_w - w)
    y = _clamp(round(cy - h / 2), 0, src_h - h)
    return (x, y, w, h)


def panel_box(face: Face, src_w: int, src_h: int, aspect: float) -> tuple[int, int, int, int]:
    h = round(src_h * 0.75)
    w = round(h * aspect)
    if w > src_w:
        w = src_w
        h = round(w / aspect)
    return box_around(face, src_w, src_h, w, h)


def center_box(face: Face, src_w: int, src_h: int) -> tuple[int, int, int, int]:
    w = round(src_h * 9 / 16)
    return box_around(face, src_w, src_h, w, src_h)
