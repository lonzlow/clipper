"""AI edit pass: one Gemini call for all enabled clips. It proposes false-start, repeat and ramble
cuts, word fixes, and emphasis. The results are data in timeline.json. The AI never touches video."""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from clipper import timecode
from clipper.job import Job, atomic_write_text, backup_timeline
from clipper.models import AiCut, AppConfig, Clip, Timeline, Word, Transcript, save_timeline
from clipper.pick import call_llm
from clipper.words import norm

MAX_CUT_SHARE = 0.20        # AI may remove at most 20% of a clip
MAX_AI_CUTS = 3             # per clip, before the share check
MAX_EMPHASIS = 3            # per clip
STATE_FILE = "edits.json"


class EditCut(BaseModel):
    start: str
    end: str
    reason: Literal["false_start", "repeat", "ramble"]


class EditWordFix(BaseModel):
    time: str
    word: str


class ClipEdit(BaseModel):
    id: str
    cuts: list[EditCut] = Field(default_factory=list)
    word_fixes: list[EditWordFix] = Field(default_factory=list)
    emphasis: list[str] = Field(default_factory=list)


class EditBatch(BaseModel):
    clips: list[ClipEdit]


def build_edit_prompt(clips: list[Clip], words: list[Word], template: str) -> str:
    blocks = []
    for c in clips:
        cw = [w for w in words if c.start <= w.start < c.end]
        lines = [f"[{timecode.fmt(w.start)}] {w.word}" for w in cw]
        blocks.append(f"## {c.id} ({timecode.fmt(c.start)} to {timecode.fmt(c.end)})\n" + "\n".join(lines))
    return template.replace("{clips}", "\n\n".join(blocks))


def _state_hash(clip: Clip) -> str:
    # Hash the saved (centisecond) form, so a reload gives the same hash as the save.
    raw = json.dumps({"ai_cuts": [[timecode.fmt(c.start), timecode.fmt(c.end), c.reason] for c in clip.ai_cuts],
                      "emphasis": [timecode.fmt(t) for t in clip.emphasis]}, sort_keys=True)
    return hashlib.sha1(raw.encode()).hexdigest()[:12]


def _word_at(words: list[Word], t: float, tol: float) -> Word | None:
    if not words:
        return None
    w = min(words, key=lambda w: abs(w.start - t))
    return w if abs(w.start - t) <= tol else None


def apply_edits(clip: Clip, edit: ClipEdit, words: list[Word]) -> list[str]:
    """Validate one clip's AI edits and store them on the clip. Returns notes for the log."""
    notes: list[str] = []
    cw = sorted((w for w in words if clip.start <= w.start < clip.end), key=lambda w: w.start)
    starts = [w.start for w in cw]
    ends = [w.end for w in cw]
    length = clip.end - clip.start

    proposed: list[AiCut] = []
    for c in edit.cuts[:MAX_AI_CUTS]:
        try:
            s, e = timecode.parse(c.start), timecode.parse(c.end)
        except ValueError as err:
            notes.append(f"{clip.id}: bad cut time ({err})")
            continue
        if not (clip.start <= s < e <= clip.end) or not starts:
            notes.append(f"{clip.id}: cut {c.start}-{c.end} is outside the clip")
            continue
        s = min(starts, key=lambda x: abs(x - s))   # snap to word boundaries
        e = min(ends, key=lambda x: abs(x - e))
        if e - s < 0.2:
            continue
        proposed.append(AiCut(start=s, end=e, reason=c.reason))

    budget, used, kept = MAX_CUT_SHARE * length, 0.0, []
    for c in sorted(proposed, key=lambda c: c.start):
        if any(c.start < k.end and k.start < c.end for k in kept):
            continue
        if used + (c.end - c.start) > budget:
            notes.append(f"{clip.id}: dropped a {c.reason} cut, it would remove more than 20% of the clip")
            continue
        used += c.end - c.start
        kept.append(c)
    clip.ai_cuts = kept

    clip.emphasis = []
    for t in edit.emphasis:
        try:
            w = _word_at(cw, timecode.parse(t), 0.05)
        except ValueError:
            continue
        if w and w.start not in clip.emphasis and len(clip.emphasis) < MAX_EMPHASIS:
            clip.emphasis.append(w.start)

    for fix in edit.word_fixes:
        try:
            w = _word_at(cw, timecode.parse(fix.time), 0.05)
        except ValueError:
            continue
        new = fix.word.strip()
        if w and new and norm(new) != norm(w.word) and w.start not in clip.word_fixes:
            clip.word_fixes[w.start] = new
    return notes


def ai_edit(job: Job, tl: Timeline, transcript: Transcript, app: AppConfig, root: Path,
            log: logging.Logger, force: bool = False) -> Timeline:
    state_path = job.dir / STATE_FILE
    applied: dict[str, str] = {}
    if state_path.exists():
        if not force:
            log.info("AI edit pass already done; use --force edit to redo it")
            return tl
        applied = json.loads(state_path.read_text(encoding="utf-8")).get("applied", {})

    enabled = [c for c in tl.clips if c.enabled]
    targets = [c for c in enabled if c.id not in applied or applied[c.id] == _state_hash(c)]
    for c in enabled:
        if c not in targets:
            log.info("%s: AI edits were changed by hand, keeping them", c.id)
    if not targets:
        return tl

    template = (root / "prompts" / "edit.md").read_text(encoding="utf-8")
    try:
        text = call_llm(build_edit_prompt(targets, transcript.words, template), app.llm_model, log,
                        schema=EditBatch)
        batch = EditBatch.model_validate_json(text)
    except (RuntimeError, ValueError) as e:
        log.warning("AI edit pass failed; clips render without AI edits (%s)", e)
        return tl
    atomic_write_text(job.dir / "edits.raw.json", text)

    by_id = {c.id: c for c in targets}
    changed = False
    for ce in batch.clips:
        clip = by_id.get(ce.id)
        if clip is None:
            log.info("AI returned an unknown clip id %s, ignored", ce.id)
            continue
        for note in apply_edits(clip, ce, transcript.words):
            log.info("ai edit: %s", note)
        applied[clip.id] = _state_hash(clip)
        changed = True
        log.info("ai edit %s: %d cut(s), %d word fix(es), %d emphasis", clip.id, len(clip.ai_cuts),
                 len(clip.word_fixes), len(clip.emphasis))

    if changed:
        if job.timeline.exists():
            backup_timeline(job.timeline)
        save_timeline(tl, job.timeline)
    atomic_write_text(state_path, json.dumps({"applied": applied}, indent=2) + "\n")
    return tl
