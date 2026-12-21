"""Stale check: remember what each rendered clip was made from, so the Videos page can flag edits
made after the last render. Videos rendered before this existed have no snapshot and show no label."""
from __future__ import annotations

import hashlib
import json

from clipper.job import Job, atomic_write_text
from clipper.models import Clip

FIELDS = ("start", "end", "layout", "content", "keep", "extra_cuts", "word_fixes", "ai_cuts", "emphasis")


def fingerprint(clip: Clip) -> str:
    data = clip.model_dump(mode="json", include=set(FIELDS))
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode("utf-8")).hexdigest()


def write_snapshot(job: Job, clip: Clip) -> None:
    job.clips_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_text(job.clips_dir / f"{clip.id}.json", json.dumps({"fingerprint": fingerprint(clip)}))


def is_stale(job: Job, clip: Clip) -> bool | None:
    path = job.clips_dir / f"{clip.id}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))["fingerprint"] != fingerprint(clip)
