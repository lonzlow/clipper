"""Preview copies for the editor: the clip's source range plus a margin, reframed like the render,
with no captions (the page draws them live) and no cuts (the page skips them in playback)."""
from __future__ import annotations

import array
import json
import os
import subprocess
import wave
from pathlib import Path

from clipper.job import Job
from clipper.models import Clip, CreatorConfig, Timeline
from clipper.render import SEEK_LEAD, _layout_for_clip, build_filter, check_boxes, pick_encoder

PAD = 15.0


def preview_window(clip_start: float, clip_end: float, duration: float) -> tuple[float, float]:
    return max(0.0, clip_start - PAD), min(duration, clip_end + PAD)


def waveform_peaks(audio: Path, start: float, end: float, bins: int = 1600) -> list[float]:
    if not audio.exists():
        return []
    with wave.open(str(audio), "rb") as w:
        if w.getsampwidth() != 2 or end <= start:
            return []
        rate, channels = w.getframerate(), w.getnchannels()
        w.setpos(min(w.getnframes(), int(start * rate)))
        frames = w.readframes(max(0, min(w.getnframes(), int(end * rate)) - int(start * rate)))
    samples = array.array("h", frames)[::channels]
    if not samples:
        return []
    size = max(1, len(samples) // bins)
    peaks = []
    for i in range(0, len(samples), size)[:bins]:
        chunk = samples[i:i + size]
        peaks.append(round(max(abs(x) for x in chunk) / 32768, 3))
    return peaks


def _paths(job: Job, clip_id: str) -> tuple[Path, Path]:
    d = job.dir / "previews"
    return d / f"{clip_id}.mp4", d / f"{clip_id}.json"


def preview_meta(job: Job, clip_id: str) -> dict | None:
    _, meta = _paths(job, clip_id)
    return json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else None


def make_preview(job: Job, timeline: Timeline, clip: Clip, creator: CreatorConfig, root: Path) -> Path:
    start, end = preview_window(clip.start, clip.end, job.info.duration)
    layout, cfg = _layout_for_clip(job, clip, timeline, creator)
    check_boxes(layout, cfg, job.info.width, job.info.height)
    seek = max(0.0, start - SEEK_LEAD)
    graph = build_filter(layout, cfg, [(start - seek, end - seek)], job.info.width, job.info.height,
                         job.info.fps, creator.render_audio_track, None, "", draft=True)
    out_mp4, out_meta = _paths(job, clip.id)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_mp4.with_name(out_mp4.stem + ".tmp.mp4")
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{seek:g}", "-i", str(job.source),
           "-filter_complex", graph, "-map", "[v]", "-map", "[a]", *pick_encoder(True),
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", str(tmp)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        tmp.unlink(missing_ok=True)
        tail = "\n".join(res.stderr.splitlines()[-12:])
        raise RuntimeError(f"preview ffmpeg failed for clip {clip.id}:\n{tail}")
    os.replace(tmp, out_mp4)
    meta = {"clip_start": clip.start, "clip_end": clip.end, "start": start, "end": end,
            "peaks": waveform_peaks(job.audio, start, end)}
    out_meta.write_text(json.dumps(meta), encoding="utf-8")
    return out_mp4
