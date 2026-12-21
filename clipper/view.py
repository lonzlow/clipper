"""What the editor needs for one clip: words, cut bands with their raw parts, and the final length.
Nothing is written. Times are seconds, rounded to milliseconds."""
from __future__ import annotations

from clipper.edit import Cut, cut_list, keep_ranges, raw_cuts
from clipper.job import Job
from clipper.models import Clip, CreatorConfig, Transcript
from clipper.words import apply_word_fixes, clip_words


def _r(x: float) -> float:
    return round(x, 3)


def _ref(c: Cut) -> dict:
    if c.kind == "ai":
        return {"type": "ai", "start": _r(c.start), "end": _r(c.end)}
    if c.kind == "manual":
        return {"type": "manual", "start": _r(c.start), "end": _r(c.end)}
    return {"type": "keep", "value": _r(c.start)}


def clip_view(job: Job, clip: Clip, creator: CreatorConfig, transcript: Transcript) -> dict:
    content = clip.content or creator.content
    original = clip_words(transcript, clip.start, clip.end, creator.dictionary, {})
    fixed = apply_word_fixes(original, clip.word_fixes)
    ai = [(c.start, c.end, c.reason) for c in clip.ai_cuts]
    bands = cut_list(original, clip.start, clip.end, content, silence_min=creator.cuts.silence_min,
                     keep=clip.keep, extra_cuts=clip.extra_cuts, pad=creator.cuts.pad, ai_cuts=ai)
    parts = raw_cuts(original, clip.start, clip.end, content, silence_min=creator.cuts.silence_min,
                     keep=clip.keep, pad=creator.cuts.pad, ai_cuts=ai)
    parts += [Cut(a, b, "manual") for a, b in clip.extra_cuts]

    band_out = []
    for band in bands:
        mine = [p for p in parts if band.start <= p.start < band.end and p.end > p.start]
        band_out.append({
            "start": _r(band.start), "end": _r(band.end), "kind": band.kind, "text": band.text,
            "parts": [{"kind": p.kind, "start": _r(p.start), "end": _r(p.end), "ref": _ref(p),
                       "text": p.text} for p in mine],
        })

    def cut_at(t: float) -> bool:
        return any(b.start <= t < b.end for b in bands)

    words = []
    for orig, now in zip(original, fixed):
        mid = (orig.start + orig.end) / 2
        words.append({"start": _r(orig.start), "end": _r(orig.end), "text": now.word,
                      "original": orig.word, "cut": cut_at(mid), "hidden": now.word == ""})

    final = sum(b - a for a, b in keep_ranges(clip.start, clip.end, bands))
    return {"id": clip.id, "start": _r(clip.start), "end": _r(clip.end), "words": words,
            "cuts": band_out, "final_length": _r(final)}
