"""Data models: transcript, LLM candidates, the timeline you edit, and creator config."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    Field,
    ValidationError,
    ValidationInfo,
    field_serializer,
    field_validator,
    model_validator,
)

from clipper import timecode

Layout = Literal["stacked", "split", "center", "blurfit"]
Content = Literal["talk", "stream"]
Box = tuple[int, int, int, int]


class TimelineError(ValueError):
    """Invalid timeline. The message names the clip and field."""


# ---- transcript (generated; float seconds) ----

class Word(BaseModel):
    start: float
    end: float
    word: str


class Segment(BaseModel):
    start: float
    end: float
    text: str
    no_speech_prob: float = 0.0


class Transcript(BaseModel):
    backend: str
    language: str
    duration: float
    segments: list[Segment]
    words: list[Word]


# ---- LLM output ----

class Candidate(BaseModel):
    start: str
    end: str
    hook: str
    reason: str
    titles: list[str]
    score: int


class Candidates(BaseModel):
    clips: list[Candidate]


# ---- timeline (the file you edit; times are HH:MM:SS.ss strings) ----

Time = Annotated[float, BeforeValidator(timecode.parse)]


class AiCut(BaseModel):
    start: Time
    end: Time
    reason: Literal["false_start", "repeat", "ramble"]


class Clip(BaseModel):
    id: str
    enabled: bool = True
    start: Time
    end: Time
    layout: Layout | None = None
    content: Content | None = None
    hook: str = ""
    reason: str = ""
    titles: list[str] = Field(default_factory=list)
    score: int = 0
    keep: list[Time] = Field(default_factory=list)
    extra_cuts: list[tuple[Time, Time]] = Field(default_factory=list)
    word_fixes: dict[float, str] = Field(default_factory=dict)
    ai_cuts: list[AiCut] = Field(default_factory=list)
    emphasis: list[Time] = Field(default_factory=list)

    @field_serializer("ai_cuts")
    def _ser_ai_cuts(self, v: list[AiCut]) -> list[dict]:
        return [{"start": timecode.fmt(c.start), "end": timecode.fmt(c.end), "reason": c.reason} for c in v]

    @field_serializer("emphasis")
    def _ser_emphasis(self, v: list[float]) -> list[str]:
        return [timecode.fmt(x) for x in v]

    @field_validator("end")
    @classmethod
    def _end_after_start(cls, v: float, info: ValidationInfo) -> float:
        start = info.data.get("start")
        if start is not None and v <= start:
            raise ValueError("must be after start")
        return v

    @field_validator("word_fixes", mode="before")
    @classmethod
    def _parse_fix_keys(cls, v):
        if isinstance(v, dict):
            return {timecode.parse(k) if isinstance(k, str) else k: val for k, val in v.items()}
        return v

    @field_serializer("start", "end")
    def _ser_time(self, v: float) -> str:
        return timecode.fmt(v)

    @field_serializer("keep")
    def _ser_keep(self, v: list[float]) -> list[str]:
        return [timecode.fmt(x) for x in v]

    @field_serializer("extra_cuts")
    def _ser_cuts(self, v: list[tuple[float, float]]) -> list[list[str]]:
        return [[timecode.fmt(a), timecode.fmt(b)] for a, b in v]

    @field_serializer("word_fixes")
    def _ser_fixes(self, v: dict[float, str]) -> dict[str, str]:
        return {timecode.fmt(k): val for k, val in v.items()}


class Timeline(BaseModel):
    schema_version: Literal[1] = 1
    source: str
    creator: str
    default_layout: Layout
    clips: list[Clip]

    @model_validator(mode="after")
    def _unique_ids(self):
        ids = [c.id for c in self.clips]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate clip ids: {dupes}")
        return self


def _describe(cid: str, err: dict) -> str:
    msg = err["msg"].removeprefix("Value error, ")
    if not err["loc"]:
        return f"{cid}: {msg}"
    field = ".".join(str(x) for x in err["loc"])
    return f"clip {cid}, field {field}: {msg}"


def load_timeline(path: Path) -> Timeline:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise TimelineError(f"{path.name} is not valid JSON: {e}") from e
    problems: list[str] = []
    clips_raw = raw.get("clips", []) if isinstance(raw, dict) else []
    for i, c in enumerate(clips_raw if isinstance(clips_raw, list) else []):
        cid = c.get("id", f"#{i + 1}") if isinstance(c, dict) else f"#{i + 1}"
        try:
            Clip.model_validate(c)
        except ValidationError as e:
            problems += [_describe(str(cid), err) for err in e.errors()]
    if problems:
        raise TimelineError("; ".join(problems))
    try:
        return Timeline.model_validate(raw)
    except ValidationError as e:
        raise TimelineError("; ".join(_describe("timeline", err) for err in e.errors())) from e


def save_timeline(tl: Timeline, path: Path) -> None:
    from clipper.job import atomic_write_text  # local import keeps models free of job deps

    atomic_write_text(path, json.dumps(tl.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n")


def check_timeline(tl: Timeline, duration: float) -> list[str]:
    """Raise for enabled clips outside the video; return warnings for lengths outside 20-60 s."""
    warnings: list[str] = []
    for c in tl.clips:
        if not c.enabled:
            continue
        if c.end > duration:
            raise TimelineError(
                f"clip {c.id}, field end: {c.end:.2f}s is past the end of the video ({duration:.2f}s)")
        length = c.end - c.start
        if not 20 <= length <= 60:
            warnings.append(f"clip {c.id}: length {length:.1f}s is outside the 20-60 s guideline")
    return warnings


# ---- creator config (creators/<slug>.toml) ----

class StackedCfg(BaseModel):
    top: Box
    bottom: Box
    top_ratio: float = 0.33


class SplitCfg(BaseModel):
    top: Box
    bottom: Box


class CenterCfg(BaseModel):
    box: Box | None = None


class LayoutCfg(BaseModel):
    stacked: StackedCfg | None = None
    split: SplitCfg | None = None
    center: CenterCfg = Field(default_factory=CenterCfg)


class TranscribeCfg(BaseModel):
    backend: Literal["groq", "local"] = "groq"
    language: str = "en"
    vocabulary: str = ""


class CutsCfg(BaseModel):
    silence_min: float | None = None
    pad: float = 0.08


class CaptionCfg(BaseModel):
    font: str = "Montserrat ExtraBold"
    size: int = 80
    color: str = "#FFFFFF"
    highlight: str = "#FFE500"
    outline: int = 6
    max_words: int = 3
    y: float = 0.62
    emphasis_scale: int = 115  # percent size for AI-emphasised words


class CreatorConfig(BaseModel):
    name: str
    default_layout: Layout = "center"
    content: Content = "talk"
    clip_count: int = 8
    audio_track: int = 0
    render_audio_track: int = 0
    transcribe: TranscribeCfg = Field(default_factory=TranscribeCfg)
    dictionary: dict[str, str] = Field(default_factory=dict)
    layout: LayoutCfg = Field(default_factory=LayoutCfg)
    cuts: CutsCfg = Field(default_factory=CutsCfg)
    captions: CaptionCfg = Field(default_factory=CaptionCfg)
    auto_crop: bool = True   # place crop boxes from detected faces; false = use the boxes above exactly


class AppConfig(BaseModel):
    transcribe_model: str = "whisper-large-v3"
    llm_model: str
    local_model: str = "small.en"
    fallback_to_local: bool = True
