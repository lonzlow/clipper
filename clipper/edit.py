"""Cut list for a clip (silences and fillers), the kept ranges, and the source-to-output time re-map.

Everything here is derived at render time from transcript words + clip range + creator rules,
so editing a clip's start/end never leaves stale cut data behind.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from clipper.models import Content, Word
from clipper.words import norm

ALWAYS_FILLERS = {"uh", "um", "uhm", "ah", "eh", "er", "hmm"}
CONTEXT_FILLERS = {"like", "so", "basically", "actually", "right", "you know", "i mean"}
SILENCE_DEFAULTS = {"talk": 0.5, "stream": 1.5}
ISOLATION_GAP = 0.25
MIN_REMAINING = 10.0
MERGE_GAP = 0.05
_RANK = {"silence": 0, "filler": 1, "ai": 2, "manual": 3}


@dataclass(frozen=True)
class Cut:
    start: float
    end: float
    kind: Literal["silence", "filler", "ai", "manual"]
    text: str = ""


def _merge(cuts: list[Cut]) -> list[Cut]:
    out: list[Cut] = []
    for c in sorted(cuts, key=lambda c: c.start):
        if out and c.start <= out[-1].end + MERGE_GAP:
            prev = out[-1]
            kind = max(prev.kind, c.kind, key=_RANK.__getitem__)
            text = " ".join(t for t in (prev.text, c.text) if t)
            out[-1] = Cut(prev.start, max(prev.end, c.end), kind, text)
        else:
            out.append(c)
    return out


def _filler_cuts(ws: list[Word], start: float, end: float, content: Content) -> list[Cut]:
    cuts: list[Cut] = []
    i = 0
    while i < len(ws):
        pair = " ".join(norm(w.word) for w in ws[i:i + 2])
        if norm(ws[i].word) in ALWAYS_FILLERS:
            cuts.append(Cut(ws[i].start, ws[i].end, "filler", ws[i].word))
            i += 1
            continue
        if content == "talk" and pair in CONTEXT_FILLERS and i + 1 < len(ws):
            span, n = ws[i:i + 2], 2
        elif content == "talk" and norm(ws[i].word) in CONTEXT_FILLERS:
            span, n = ws[i:i + 1], 1
        else:
            i += 1
            continue
        first, last = span[0], span[-1]
        prev_w = ws[i - 1] if i > 0 else None
        next_w = ws[i + n] if i + n < len(ws) else None
        prev_gap = first.start - (prev_w.end if prev_w else start)
        next_gap = (next_w.start if next_w else end) - last.end
        repeated = (prev_w is not None and norm(prev_w.word) == norm(first.word)) or \
                   (next_w is not None and norm(next_w.word) == norm(first.word))
        if prev_gap >= ISOLATION_GAP or next_gap >= ISOLATION_GAP or repeated:
            text = " ".join(w.word for w in span)
            cuts.append(Cut(first.start, last.end, "filler", text))
        i += n
    return cuts


def raw_cuts(words: list[Word], start: float, end: float, content: Content,
             silence_min: float | None = None, keep: list[float] = (), pad: float = 0.08,
             min_remaining: float = MIN_REMAINING,
             ai_cuts: list[tuple[float, float, str]] = ()) -> list[Cut]:
    """Automatic cuts before merging, so a page can restore each one. Sorted by start."""
    smin = silence_min if silence_min is not None else SILENCE_DEFAULTS[content]
    ws = sorted(words, key=lambda w: w.start)

    silence: list[Cut] = []
    if ws:
        if ws[0].start - start > smin:
            silence.append(Cut(start, ws[0].start - pad, "silence"))
        for prev, nxt in zip(ws, ws[1:]):
            if nxt.start - prev.end > smin:
                silence.append(Cut(prev.end + pad, nxt.start - pad, "silence"))
        if end - ws[-1].end > smin:
            silence.append(Cut(ws[-1].end + pad, end, "silence"))

    fillers = _filler_cuts(ws, start, end, content)

    # Keep: undo an automatic cut that starts at one of these times.
    fillers = [c for c in fillers if not any(abs(c.start - k) <= 0.02 for k in keep)]
    silence = [c for c in silence if not any(abs(c.start - k) <= 0.02 for k in keep)]
    ai = [Cut(a, b, "ai", reason) for a, b, reason in ai_cuts
          if not any(abs(a - k) <= 0.02 for k in keep)]

    cuts = silence + fillers + ai
    remaining = (end - start) - sum(c.end - c.start for c in _merge(cuts))
    if remaining < min_remaining and silence:
        # Mostly-silent clip (e.g. a gameplay hype moment): keep the silence.
        cuts = fillers + ai
    return sorted(cuts, key=lambda c: c.start)


def cut_list(words: list[Word], start: float, end: float, content: Content,
             silence_min: float | None = None, keep: list[float] = (),
             extra_cuts: list[tuple[float, float]] = (), pad: float = 0.08,
             min_remaining: float = MIN_REMAINING,
             ai_cuts: list[tuple[float, float, str]] = ()) -> list[Cut]:
    cuts = raw_cuts(words, start, end, content, silence_min, keep, pad, min_remaining, ai_cuts)
    manual = [Cut(a, b, "manual") for a, b in extra_cuts]
    clamped = [Cut(max(start, c.start), min(end, c.end), c.kind, c.text)
               for c in _merge(cuts + manual)]
    return sorted((c for c in clamped if c.end > c.start), key=lambda c: c.start)


def keep_ranges(start: float, end: float, cuts: list[Cut]) -> list[tuple[float, float]]:
    ranges: list[tuple[float, float]] = []
    cursor = start
    for c in sorted(cuts, key=lambda c: c.start):
        if c.start > cursor:
            ranges.append((cursor, c.start))
        cursor = max(cursor, c.end)
    if end > cursor:
        ranges.append((cursor, end))
    return ranges


def remap(t: float, start: float, cuts: list[Cut]) -> float | None:
    """Source time -> output time. None if t falls inside a cut."""
    removed = 0.0
    for c in sorted(cuts, key=lambda c: c.start):
        if c.start <= t < c.end:
            return None
        if c.end <= t:
            removed += c.end - c.start
    return t - start - removed
