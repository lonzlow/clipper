"""The Videos page's data: every finished clip across jobs, and cached thumbnails."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from clipper.clipstate import is_stale
from clipper.config import load_creator
from clipper.job import Job, load_job
from clipper.models import Timeline, load_timeline
from clipper.pipeline import load_transcript
from clipper.view import clip_view


def _title(clip) -> str:
    if clip.titles:
        return clip.titles[0]
    return clip.hook or clip.id


def list_videos(root: Path) -> list[dict]:
    out: list[dict] = []
    jobs_dir = root / "jobs"
    if not jobs_dir.exists():
        return out
    for d in jobs_dir.iterdir():
        if not (d / "timeline.json").exists() or not (d / "job.json").exists():
            continue
        try:
            job: Job = load_job(d)
            tl: Timeline = load_timeline(job.timeline)
            creator = load_creator(job.creator, root)
            transcript = load_transcript(job)
        except (ValueError, OSError, json.JSONDecodeError):
            continue
        for clip_file in sorted(job.clips_dir.glob("c*.mp4")) if job.clips_dir.exists() else []:
            cid = clip_file.stem
            clip = next((c for c in tl.clips if c.id == cid), None)
            if clip is None:
                continue
            out.append({"job": d.name, "clip": cid, "source": job.source.name, "title": _title(clip),
                        "length": clip_view(job, clip, creator, transcript)["final_length"],
                        "size": clip_file.stat().st_size, "rendered_at": clip_file.stat().st_mtime,
                        "stale": is_stale(job, clip)})
    out.sort(key=lambda v: v["rendered_at"], reverse=True)
    return out


def thumb_path(job: Job, clip_id: str) -> Path:
    return job.dir / "thumbs" / f"{clip_id}.jpg"


def make_thumb(job: Job, clip_id: str) -> Path:
    src = job.clips_dir / f"{clip_id}.mp4"
    if not src.exists():
        raise RuntimeError(f"clip {clip_id} is not rendered")
    out = thumb_path(job, clip_id)
    if out.exists() and out.stat().st_mtime >= src.stat().st_mtime:
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", "1", "-i", str(src),
           "-frames:v", "1", "-vf", "scale=270:-2", str(out)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not out.exists():
        raise RuntimeError(f"thumbnail failed for {clip_id}: {res.stderr.strip()[-300:]}")
    return out
