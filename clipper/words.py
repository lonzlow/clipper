"""Words for one clip, with the creator dictionary and per-clip word fixes applied.

Never mutates the transcript: every change returns new Word objects.
"""
from __future__ import annotations

import re

from clipper.models import Transcript, Word


def norm(text: str) -> str:
    return re.sub(r"[^\w]", "", text.lower())


def apply_dictionary(words: list[Word], dictionary: dict[str, str]) -> list[Word]:
    if not dictionary:
        return list(words)
    rules = [([norm(t) for t in key.split()], value) for key, value in dictionary.items()]
    out: list[Word] = []
    i = 0
    while i < len(words):
        for keys, value in rules:
            n = len(keys)
            span = words[i:i + n]
            if len(span) == n and all(norm(w.word) == k for w, k in zip(span, keys)):
                trailing = re.search(r"[^\w]*$", span[-1].word).group(0)
                out.append(Word(start=span[0].start, end=span[-1].end, word=value + trailing))
                i += n
                break
        else:
            out.append(words[i])
            i += 1
    return out


def apply_word_fixes(words: list[Word], fixes: dict[float, str]) -> list[Word]:
    out: list[Word] = []
    for w in words:
        new = next((text for t, text in fixes.items() if abs(w.start - t) <= 0.01), None)
        out.append(w if new is None else w.model_copy(update={"word": new}))
    return out


def clip_words(transcript: Transcript, start: float, end: float,
               dictionary: dict[str, str], fixes: dict[float, str]) -> list[Word]:
    inside = [w for w in transcript.words if start <= (w.start + w.end) / 2 <= end]
    return apply_word_fixes(apply_dictionary(inside, dictionary), fixes)
