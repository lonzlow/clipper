"""The whole job, from a video (local file or Drive link) to rendered clips. Used by the CLI and the web API."""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path

from clipper.aiedit import ai_edit
from clipper.audio import extract_audio
from clipper.config import load_app_config, load_creator, load_env
from clipper.fetch import download_drive, drive_file_id, is_url
from clipper.job import Job, atomic_write_text, create_job, load_job
from clipper.models import Timeline, Transcript, check_timeline, load_timeline
from clipper.pick import pick as pick_step
from clipper.render import render_clip
from clipper.report import write_reports
from clipper.transcribe import RateLimitedError
from clipper.transcribe import transcribe as transcribe_step


def job_logger(job: Job) -> logging.Logger:
    """Console plus a per-job log.txt. Handlers from a previous job are closed first."""
    import sys

    log = logging.getLogger("clipper")
    log.setLevel(logging.INFO)
    log.propagate = False
    for h in list(log.handlers):
        log.removeHandler(h)
        h.close()
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(logging.Formatter("%(message)s"))
    file_handler = logging.FileHandler(job.log, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(console)
    log.addHandler(file_handler)
    return log


def load_transcript(job: Job) -> Transcript:
    return Transcript.model_validate_json(job.transcript.read_text(encoding="utf-8"))


def run_job(source: str, creator_slug: str, root: Path, force: set[str] | None = None, draft: bool = False,
            on_job: Callable[[str], None] | None = None) -> Job:
    """Run every step for one video. Finished steps are skipped unless listed in force."""
    force = force or set()
    load_env(root / ".env")
    creator = load_creator(creator_slug, root)
    app = load_app_config(root)
    if is_url(source):
        video = download_drive(drive_file_id(source), root / "downloads")
    else:
        video = Path(source).resolve()
    job = create_job(video, creator_slug, root)
    if on_job:
        on_job(job.dir.name)
    log = job_logger(job)
    log.info("== job %s from %s", job.dir.name, video.name)

    if "transcribe" in force or not job.audio.exists():
        started = time.time()
        extract_audio(video, job.audio, creator.audio_track, job.info)
        log.info("audio extracted in %.0fs", time.time() - started)

    if "transcribe" in force or not job.transcript.exists():
        started = time.time()
        try:
            transcript = transcribe_step(job, creator, app, log)
        except RateLimitedError as e:
            raise RuntimeError(f"{e}; retry later or set fallback_to_local = true in config.toml") from e
        atomic_write_text(job.transcript, transcript.model_dump_json())
        log.info("transcribed in %.0fs (%s)", time.time() - started, transcript.backend)
    transcript = load_transcript(job)

    started = time.time()
    tl = pick_step(job, creator_slug, creator, app, root, log, force="pick" in force)
    log.info("picked clips in %.0fs", time.time() - started)

    started = time.time()
    tl = ai_edit(job, tl, transcript, app, root, log, force="edit" in force)
    log.info("AI edit pass in %.0fs", time.time() - started)
    for warning in check_timeline(tl, job.info.duration):
        log.warning(warning)
    write_reports(job, tl, transcript, creator)

    enabled = [c for c in tl.clips if c.enabled]
    for clip in enabled:
        started = time.time()
        out = render_clip(job, clip, tl, creator, transcript, root, draft=draft)
        log.info("rendered %s in %.0fs -> %s", clip.id, time.time() - started, out.name)
    log.info("done: %d clip(s) in %s", len(enabled), job.clips_dir)
    return job


def render_one(job_dir: Path, clip_id: str, root: Path) -> Path:
    job = load_job(job_dir)
    creator = load_creator(job.creator, root)
    load_env(root / ".env")
    log = job_logger(job)
    tl: Timeline = load_timeline(job.timeline)
    clip = next((c for c in tl.clips if c.id == clip_id), None)
    if clip is None:
        raise ValueError(f"no such clip id: {clip_id}")
    transcript = load_transcript(job)
    write_reports(job, tl, transcript, creator)
    out = render_clip(job, clip, tl, creator, transcript, root)
    log.info("re-rendered %s -> %s", clip.id, out.name)
    return out
