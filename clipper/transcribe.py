"""Transcription: Groq Whisper (default, free tier) with stitching and a hallucination filter."""
from __future__ import annotations

import logging
import os
import re
import time
from pathlib import Path
from typing import Any

from groq import Groq, RateLimitError

from clipper.audio import make_chunks
from clipper.job import Job
from clipper.models import AppConfig, CreatorConfig, Segment, Transcript, Word

MAX_RATE_RETRIES = 3
MAX_RETRY_WAIT = 900


class RateLimitedError(RuntimeError):
    """Groq kept rate-limiting one chunk after retries."""

    def __init__(self, chunk_index: int, message: str = ""):
        super().__init__(message or f"rate limited on chunk {chunk_index}")
        self.chunk_index = chunk_index


def _g(obj: Any, key: str) -> Any:
    return obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)


def build_whisper_prompt(vocabulary: str) -> str:
    # The filler examples nudge Whisper to keep "uh"/"um" in the transcript instead of cleaning them up.
    return f"{vocabulary} Um, so, like, uh, I mean, you know, we were, uh, playing.".strip()


def stitch(parts: list[tuple[float, list[Segment], list[Word]]]) -> tuple[list[Segment], list[Word]]:
    segments: list[Segment] = []
    words: list[Word] = []
    for offset, segs, ws in parts:
        segments += [s.model_copy(update={"start": s.start + offset, "end": s.end + offset}) for s in segs]
        words += [w.model_copy(update={"start": w.start + offset, "end": w.end + offset}) for w in ws]
    return segments, words


def _norm(text: str) -> str:
    return re.sub(r"[^\w\s]", "", text.lower()).strip()


def drop_hallucinations(segments: list[Segment], words: list[Word],
                        no_speech_max: float = 0.6) -> tuple[list[Segment], list[Word]]:
    bad: set[int] = {i for i, s in enumerate(segments) if s.no_speech_prob > no_speech_max}
    i = 0
    while i < len(segments):
        j = i
        while (j + 1 < len(segments) and _norm(segments[i].text)
               and _norm(segments[j + 1].text) == _norm(segments[i].text)):
            j += 1
        if j - i + 1 >= 3:
            bad.update(range(i, j + 1))
        i = j + 1
    dropped = [segments[k] for k in bad]
    kept_segs = [s for k, s in enumerate(segments) if k not in bad]
    kept_words = [w for w in words
                  if not any(d.start <= (w.start + w.end) / 2 <= d.end for d in dropped)]
    return kept_segs, kept_words


def groq_chunk(path: Path, model: str, prompt: str, language: str = "en") -> tuple[list[Segment], list[Word]]:
    client = Groq()
    with path.open("rb") as f:
        resp = client.audio.transcriptions.create(
            file=(path.name, f.read()),
            model=model,
            language=language,
            prompt=prompt,
            response_format="verbose_json",
            timestamp_granularities=["word", "segment"],
        )
    words = [Word(start=float(_g(w, "start")), end=float(_g(w, "end")), word=str(_g(w, "word")))
             for w in (_g(resp, "words") or [])]
    segments = [Segment(start=float(_g(s, "start")), end=float(_g(s, "end")),
                        text=str(_g(s, "text")), no_speech_prob=float(_g(s, "no_speech_prob") or 0))
                for s in (_g(resp, "segments") or [])]
    return segments, words


def _retry_wait(err: RateLimitError) -> int:
    header = getattr(getattr(err, "response", None), "headers", {}).get("retry-after")
    try:
        wait = int(float(header))
    except (TypeError, ValueError):
        wait = 60
    return min(max(wait, 1), MAX_RETRY_WAIT)


def _chunk_with_retry(path: Path, model: str, prompt: str, index: int,
                      log: logging.Logger) -> tuple[list[Segment], list[Word]]:
    for attempt in range(1, MAX_RATE_RETRIES + 1):
        try:
            return groq_chunk(path, model, prompt)
        except RateLimitError as e:
            if attempt == MAX_RATE_RETRIES:
                raise RateLimitedError(index) from e
            wait = _retry_wait(e)
            log.warning("chunk %d rate-limited; waiting %ds (retry %d/%d)",
                        index, wait, attempt, MAX_RATE_RETRIES)
            time.sleep(wait)
    raise AssertionError("unreachable")


def local_transcribe(wav: Path, model: str, prompt: str) -> tuple[list[Segment], list[Word]]:
    try:
        from faster_whisper import WhisperModel
    except ImportError as e:
        raise RuntimeError("Local backend needs: uv sync --extra local") from e
    whisper = WhisperModel(model, device="cpu", compute_type="int8")
    raw_segments, _info = whisper.transcribe(str(wav), language="en", word_timestamps=True,
                                             initial_prompt=prompt, vad_filter=True)
    segments: list[Segment] = []
    words: list[Word] = []
    for s in raw_segments:
        segments.append(Segment(start=s.start, end=s.end, text=s.text,
                                no_speech_prob=float(getattr(s, "no_speech_prob", 0) or 0)))
        for w in s.words or []:
            words.append(Word(start=w.start, end=w.end, word=w.word))
    return segments, words


def transcribe(job: Job, creator: CreatorConfig, app: AppConfig, log: logging.Logger) -> Transcript:
    prompt = build_whisper_prompt(creator.transcribe.vocabulary)
    if creator.transcribe.backend == "local":
        segs, words = local_transcribe(job.audio, app.local_model, prompt)
        parts = [(0.0, segs, words)]
        backend = f"local:{app.local_model}"
    else:
        if not os.environ.get("GROQ_API_KEY"):
            raise RuntimeError("GROQ_API_KEY is not set (see .env.example)")
        parts = []
        backend = f"groq:{app.transcribe_model}"
        chunks = make_chunks(job.audio, job.chunks_dir)
        for index, (path, offset) in enumerate(chunks):
            try:
                segs, words = _chunk_with_retry(path, app.transcribe_model, prompt, index, log)
            except RateLimitedError:
                if not app.fallback_to_local:
                    raise
                log.warning("Groq rate limit hit at chunk %d; transcribing the rest locally (%s)",
                            index, app.local_model)
                backend = "groq+local"
                for rest_index in range(index, len(chunks)):
                    rest_path, rest_offset = chunks[rest_index]
                    segs, words = local_transcribe(rest_path, app.local_model, prompt)
                    parts.append((rest_offset, segs, words))
                break
            parts.append((offset, segs, words))
    segments, words = stitch(parts)
    segments, words = drop_hallucinations(segments, words)
    return Transcript(backend=backend, language="en", duration=job.info.duration,
                      segments=segments, words=words)
