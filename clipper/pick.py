"""Clip picking: one LLM call over the transcript, then validation into a timeline."""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

from pydantic import BaseModel

from clipper import timecode
from clipper.audio import loudness_spikes
from clipper.job import Job, atomic_write_text, backup_timeline
from clipper.models import (
    AppConfig,
    Candidate,
    Candidates,
    Clip,
    CreatorConfig,
    Timeline,
    Transcript,
    load_timeline,
    save_timeline,
)

MAX_ATTEMPTS = 3
MIN_LEN, MAX_LEN = 20.0, 60.0


def _hms(t: float) -> str:
    s = int(t)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def build_prompt(transcript: Transcript, spikes: list[float], template: str) -> str:
    lines = [(s.start, f"[{_hms(s.start)}] {s.text.strip()}") for s in transcript.segments]
    lines += [(t, f"[{_hms(t)}] (LOUD)") for t in spikes]
    body = "\n".join(text for _, text in sorted(lines, key=lambda x: x[0]))
    return template.replace("{transcript}", body)


def call_llm(prompt: str, model: str, log: logging.Logger, schema: type[BaseModel] = Candidates) -> str:
    if not os.environ.get("GEMINI_API_KEY"):
        raise RuntimeError("GEMINI_API_KEY is not set (see .env.example)")
    from google import genai
    from google.genai import errors as genai_errors
    from google.genai import types
    from pydantic import ValidationError

    # shortcut: fixed 2-minute timeout per request; a hung request would otherwise block the job forever
    client = genai.Client(http_options=types.HttpOptions(timeout=120_000))
    last: Exception | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        log.info("llm attempt %d", attempt)
        try:
            resp = client.models.generate_content(
                model=model,
                contents=prompt,
                config={"response_mime_type": "application/json", "response_schema": schema},
            )
            text = resp.text or ""
            schema.model_validate_json(text)
            return text
        except (ValidationError, genai_errors.APIError) as e:
            last = e
            log.warning("llm attempt %d failed: %s", attempt, e)
            time.sleep(5 * attempt)
    raise RuntimeError(f"LLM failed after {MAX_ATTEMPTS} attempts: {last}")


def _snap(t: float, words, which: str) -> float:
    if not words:
        return t
    key = (lambda w: w.start) if which == "start" else (lambda w: w.end)
    return min((key(w) for w in words), key=lambda x: abs(x - t))


def to_timeline(cands: Candidates, transcript: Transcript, duration: float, creator_slug: str,
                creator: CreatorConfig, source: str) -> tuple[Timeline, list[str]]:
    words = sorted(transcript.words, key=lambda w: w.start)
    dropped: list[str] = []
    kept: list[tuple[int, float, float, Candidate]] = []
    ranked = sorted(cands.clips, key=lambda c: -c.score)
    for c in ranked:
        label = f"{c.start}-{c.end}"
        try:
            raw_s, raw_e = timecode.parse(c.start), timecode.parse(c.end)
        except ValueError as e:
            dropped.append(f"{label}: {e}")
            continue
        if raw_e > duration or raw_s < 0 or raw_e <= raw_s:
            dropped.append(f"{label}: outside the video or end before start")
            continue
        s, e = _snap(raw_s, words, "start"), _snap(raw_e, words, "end")
        if not MIN_LEN <= e - s <= MAX_LEN:
            dropped.append(f"{label}: {e - s:.1f}s is outside {MIN_LEN:.0f}-{MAX_LEN:.0f} s")
            continue
        if any(s < k_e and k_s < e for _, k_s, k_e, _ in kept):
            dropped.append(f"{label}: overlaps a higher-scored clip")
            continue
        kept.append((c.score, s, e, c))

    top = {id(k) for k in sorted(kept, key=lambda k: -k[0])[: creator.clip_count]}
    kept.sort(key=lambda k: k[1])
    clips = [
        Clip(id=f"c{i + 1:02d}", enabled=id(k) in top, start=k[1], end=k[2],
             hook=k[3].hook, reason=k[3].reason, titles=k[3].titles, score=k[3].score)
        for i, k in enumerate(kept)
    ]
    tl = Timeline(source=source, creator=creator_slug, default_layout=creator.default_layout, clips=clips)
    return tl, dropped


def pick(job: Job, creator_slug: str, creator: CreatorConfig, app: AppConfig, root: Path,
         log: logging.Logger, force: bool = False) -> Timeline:
    if job.timeline.exists() and not force:
        log.info("timeline.json exists; keeping your edits (use --force pick to redo)")
        return load_timeline(job.timeline)

    transcript = Transcript.model_validate_json(job.transcript.read_text(encoding="utf-8"))
    if job.loudness.exists():
        spikes = json.loads(job.loudness.read_text(encoding="utf-8"))
    else:
        spikes = loudness_spikes(job.audio)
        atomic_write_text(job.loudness, json.dumps(spikes))

    template = (root / "prompts" / "pick.md").read_text(encoding="utf-8")
    text = call_llm(build_prompt(transcript, spikes, template), app.llm_model, log)
    atomic_write_text(job.candidates, text)

    tl, dropped = to_timeline(Candidates.model_validate_json(text), transcript, job.info.duration,
                              creator_slug, creator, str(job.source))
    for reason in dropped:
        log.info("dropped candidate: %s", reason)
    if not tl.clips:
        raise RuntimeError("LLM returned no usable clips (see candidates.json)")
    enabled = sum(c.enabled for c in tl.clips)
    if enabled < creator.clip_count:
        log.warning("only %d of %d wanted clips passed validation", enabled, creator.clip_count)

    if job.timeline.exists():
        backup = backup_timeline(job.timeline)
        log.info("backed up previous timeline to %s", backup.name)
    save_timeline(tl, job.timeline)
    return tl
