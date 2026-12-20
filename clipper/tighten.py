"""Tighten one clip: one AI call proposes a new start, end and cuts. Nothing changes until you apply it."""
from __future__ import annotations

import logging
from pathlib import Path

from pydantic import BaseModel, Field

from clipper import timecode
from clipper.aiedit import ClipEdit, EditCut, apply_edits, build_edit_prompt
from clipper.models import AppConfig, Clip, Transcript
from clipper.pick import call_llm

MIN_LEN, MAX_LEN = 20.0, 60.0


class TightenProposal(BaseModel):
    start: str
    end: str
    cuts: list[EditCut] = Field(default_factory=list)
    reason: str


def propose(clip: Clip, transcript: Transcript, app: AppConfig, root: Path,
            log: logging.Logger) -> tuple[Clip, str]:
    """Return a copy of the clip with the proposed range and cuts, plus the reason. Raises ValueError."""
    template = (root / "prompts" / "tighten.md").read_text(encoding="utf-8")
    prompt = build_edit_prompt([clip], transcript.words, template.replace("{clip}", "{clips}"))
    text = call_llm(prompt, app.llm_model, log, schema=TightenProposal)
    prop = TightenProposal.model_validate_json(text)

    s, e = timecode.parse(prop.start), timecode.parse(prop.end)
    if not MIN_LEN <= e - s <= MAX_LEN:
        raise ValueError(f"proposal is {e - s:.1f}s; it must be {MIN_LEN:.0f}-{MAX_LEN:.0f} s")
    if e > transcript.duration:
        raise ValueError("proposal ends after the video")

    new = clip.model_copy(update={"start": s, "end": e, "ai_cuts": []})
    notes = apply_edits(new, ClipEdit(id=clip.id, cuts=prop.cuts), transcript.words)
    for n in notes:
        log.info("tighten: %s", n)
    return new, prop.reason
