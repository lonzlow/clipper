"""review.md (what you read before adjusting clips) and titles.md (what you deliver)."""
from __future__ import annotations

from clipper.edit import cut_list
from clipper.job import Job, atomic_write_text
from clipper.models import Clip, CreatorConfig, Timeline, Transcript
from clipper.timecode import fmt
from clipper.words import clip_words


def _nearest_word(tr: Transcript, t: float) -> str:
    w = min(tr.words, key=lambda w: abs(w.start - t), default=None)
    return w.word if w and abs(w.start - t) <= 0.02 else "?"


def _clip_block(clip: Clip, tl: Timeline, tr: Transcript, creator: CreatorConfig) -> str:
    words = clip_words(tr, clip.start, clip.end, creator.dictionary, clip.word_fixes)
    content = clip.content or creator.content
    cuts = cut_list(words, clip.start, clip.end, content, silence_min=creator.cuts.silence_min,
                    keep=clip.keep, extra_cuts=clip.extra_cuts, pad=creator.cuts.pad,
                    ai_cuts=[(c.start, c.end, c.reason) for c in clip.ai_cuts])

    def in_cut(w) -> bool:
        mid = (w.start + w.end) / 2
        return any(c.start <= mid < c.end for c in cuts)

    spoken = " ".join(f"~~{w.word}~~" if in_cut(w) else w.word for w in words) or "(no speech)"
    status = "enabled" if clip.enabled else "disabled"
    lines = [
        f"## {clip.id} · {fmt(clip.start)} → {fmt(clip.end)} · {status} · score {clip.score}",
        "",
        f"**Hook:** {clip.hook}",
        "",
        f"**Reason:** {clip.reason}",
        "",
    ]
    if clip.word_fixes:
        fixes = ", ".join(f'"{_nearest_word(tr, k)}" → "{v}"' for k, v in sorted(clip.word_fixes.items()))
        lines += [f"**AI word fixes:** {fixes}", ""]
    if clip.emphasis:
        emph = ", ".join(_nearest_word(tr, t) for t in clip.emphasis)
        lines += [f"**Emphasis (AI):** {emph}", ""]
    lines += [
        spoken,
        "",
        'Cuts (copy a start time into "keep" to undo):',
    ]
    if not cuts:
        lines.append("- (none)")
    for c in cuts:
        if c.kind == "silence":
            lines.append(f"- {fmt(c.start)} → {fmt(c.end)} silence {c.end - c.start:.2f}s")
        elif c.kind == "ai":
            lines.append(f"- {fmt(c.start)} → {fmt(c.end)} AI cut ({c.text.replace('_', ' ')})")
        else:
            label = c.kind if c.kind == "manual" else f'filler "{c.text}"'
            lines.append(f"- {fmt(c.start)} → {fmt(c.end)} {label}")
    return "\n".join(lines) + "\n"


def render_review(tl: Timeline, tr: Transcript, creator: CreatorConfig) -> str:
    ordered = sorted(tl.clips, key=lambda c: (not c.enabled, c.id))
    blocks = [_clip_block(c, tl, tr, creator) for c in ordered]
    return "# Review\n\n" + "\n".join(blocks)


def render_titles(tl: Timeline) -> str:
    parts = ["# Titles and hooks\n"]
    for clip in (c for c in tl.clips if c.enabled):
        parts.append(f"## {clip.id}\n\n**Hook:** {clip.hook}\n")
        parts += [f"- {t}" for t in clip.titles]
        parts.append("")
    return "\n".join(parts)


def write_reports(job: Job, tl: Timeline, tr: Transcript, creator: CreatorConfig) -> None:
    atomic_write_text(job.review, render_review(tl, tr, creator))
    atomic_write_text(job.titles, render_titles(tl))
