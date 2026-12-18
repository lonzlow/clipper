# Clipper Phase 1 (Auto-clipper MVP) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local Python CLI that turns one 30–120 min English video into 5–10 captioned 1080×1920 clips plus `titles.md`, with a JSON timeline you edit and re-render per clip.

**Architecture:** Straight pipeline of small modules; each step writes one file into `jobs/<slug>/` and is skipped if that file exists. The LLM only produces data (`candidates.json` → `timeline.json`); cuts and caption timings are recomputed at render time from `transcript.json` + `timeline.json` + creator config; FFmpeg renders each clip in one process.

**Tech Stack:** Python 3.12, uv, pydantic v2, numpy, groq SDK, google-genai SDK, faster-whisper (optional extra), FFmpeg/ffprobe via `subprocess`, pytest, GitHub Actions.

**Spec:** `SPEC.md`, `ARCHITECTURE.md`, `ROADMAP.md` (project root). Read all three before starting any task.

## Global Constraints

- Python **3.12**; project managed with **uv** (`uv sync`, `uv run pytest`).
- Runtime deps limited to: `groq`, `google-genai`, `pydantic>=2`, `numpy`. Optional extra `local = ["faster-whisper"]`. Dev: `pytest`. Everything else stdlib (`argparse`, `tomllib`, `json`, `subprocess`, `wave`, `logging`).
- ₱0: no paid service, nothing that needs a credit card.
- **English only**: transcription `language="en"`.
- FFmpeg/ffprobe called with list args via `subprocess.run`, never `shell=True`. FFmpeg runs with `cwd=<job>/clips` and a relative `.ass` filename.
- Output: **1080×1920**, H.264 + AAC 160k, fps = min(source fps, 60). Draft: 540×960, `libx264 -preset ultrafast`.
- Encoder: `h264_qsv` if a probe encode succeeds, else `libx264 -preset veryfast -crf 20`.
- Times in `timeline.json`: strings `HH:MM:SS.ss` (floats also accepted on load), absolute source seconds. Generated files use float seconds.
- LLM picks: **10–15 candidates**, valid length **20–60 s** (source range, before cuts), `clip_count` default **8** enabled. One *successful* LLM call per run; up to **3 attempts** on transport/JSON errors; fail only if **zero** clips survive.
- Cuts: silence default **talk 0.5 s / stream 1.5 s** (explicit `[cuts].silence_min` overrides), padding **0.08 s**, audio fade **0.015 s** at each join.
- Always-cut fillers: `uh, um, uhm, ah, eh, er, hmm`. Cut-only-when-isolated (talk content only): `like, so, basically, actually, right, you know, i mean`.
- Captions default: font `Montserrat ExtraBold` (bundled OFL file in `fonts/`), size 80, color `#FFFFFF`, highlight `#FFE500`, outline 6, max_words 3, y 0.62.
- Groq: model `whisper-large-v3`, audio chunks of **600 s**, mono 16 kHz mp3 32 kbps (must stay < 25 MB).
- `clipper render` makes **no network calls**.
- `timeline.json` is never overwritten without a timestamped backup (`timeline.<YYYY-MM-DDTHH-MM>.bak.json`).
- Every generated file is written atomically (temp file + `os.replace`).
- Tests that need FFmpeg are marked `@pytest.mark.ffmpeg` and skipped when `ffmpeg` is not on PATH; they build their own input with `ffmpeg -f lavfi` (no binary fixtures in git).
- Commit messages end with: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **A no-talk clip (gameplay hype, picked via a LOUD marker)** must render nearly intact, not get silence-cut to nothing → Task 8 test `test_mostly_silent_clip_keeps_silence`.
2. **Crop boxes larger than the source** (creator config made on a 1080p stream, then a 720p video arrives) must stop with a message naming the box, not produce a broken FFmpeg error → Task 10 test `test_check_boxes_rejects_box_outside_source`.
3. **Video with no audio track, or `audio_track` higher than the track count** must fail at extraction with a clear message → Task 4 test `test_extract_audio_missing_track_raises`.
4. **File names with spaces/symbols** (`My Stream #3!.mp4`) must give a safe job folder name and still render → Task 3 test `test_job_slug_sanitizes`, plus the Task 11 e2e test uses a source path with a space.
5. **Ctrl+C mid-step** must not leave a half-written `transcript.json`/`timeline.json` that later runs treat as done → Task 3 test `test_atomic_write_leaves_no_file_on_error`.

---

## File Structure

```
pyproject.toml            deps, [project.scripts] clipper = "clipper.cli:main", pytest marker "ffmpeg"
config.toml               provider/model names (AppConfig)
.env.example              GROQ_API_KEY=, GEMINI_API_KEY=
.gitignore                .env, jobs/, *.mp4, .venv/
.github/workflows/ci.yml  uv sync + apt ffmpeg + pytest
clipper/__init__.py
clipper/__main__.py       from clipper.cli import main; main()
clipper/timecode.py       parse/fmt times
clipper/models.py         pydantic models + timeline load/save/check
clipper/config.py         creator/app config + .env loading
clipper/job.py            Job folder, slug, atomic write, backup
clipper/probe.py          ffprobe → SourceInfo
clipper/audio.py          extract, chunks, loudness spikes
clipper/transcribe.py     groq + local backends, stitch, hallucination filter
clipper/words.py          clip words with dictionary + word_fixes
clipper/edit.py           cut list, keep ranges, remap
clipper/captions.py       caption cards + ASS writer
clipper/render.py         filtergraph builder, encoder probe, render_clip
clipper/pick.py           prompt, Gemini call, candidates → timeline
clipper/report.py         review.md, titles.md
clipper/cli.py            run / render / pick / frame
prompts/pick.md           LLM prompt template
creators/example.toml     example creator config
fonts/                    Montserrat-ExtraBold.ttf + OFL.txt
scripts/wer.py            word error rate for the accuracy check
tests/conftest.py         ffmpeg marker skip + lavfi video fixture
tests/test_*.py
```

`job.py` is the one module not listed in ARCHITECTURE §2; it holds the job-folder helpers so `cli.py` stays thin.

---

### Task 1: Scaffold + timecode

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `.env.example`, `config.toml`, `clipper/__init__.py`, `clipper/__main__.py`, `clipper/timecode.py`, `tests/conftest.py`, `.github/workflows/ci.yml`
- Test: `tests/test_timecode.py`

**Interfaces:**
- Produces: `timecode.parse(value: str | float | int) -> float`, `timecode.fmt(seconds: float) -> str` (always `HH:MM:SS.ss`).
- Produces: `tests/conftest.py` fixture `lavfi_video(tmp_path_factory) -> callable(name: str, seconds: float = 25, size="1920x1080", fps=30, audio=True) -> Path` that builds a test video with `testsrc` + `sine`; and auto-skip of `@pytest.mark.ffmpeg` tests when `shutil.which("ffmpeg")` is None.

- [ ] **Step 1: Prerequisites (manual, once).** `winget install Gyan.FFmpeg`, install uv, `uv python install 3.12`. In `C:\Users\Alonzo\Projects\clipper`: `git init`. Create free Groq and Gemini keys; in each console check the current free-tier limits and data terms and the current Gemini Flash model id; if they differ from SPEC risk 6, update SPEC.md.
- [ ] **Step 2: Write the failing test**

```python
# tests/test_timecode.py
import pytest
from clipper.timecode import parse, fmt

def test_parse_formats():
    assert parse("00:12:34.5") == 754.5
    assert parse("12:34") == 754.0
    assert parse("1:02:03") == 3723.0
    assert parse("34.25") == 34.25
    assert parse(754.5) == 754.5
    assert parse(10) == 10.0

@pytest.mark.parametrize("bad", ["abc", "00:61:00", "-5", "1:2:3:4", ""])
def test_parse_rejects(bad):
    with pytest.raises(ValueError):
        parse(bad)

def test_fmt():
    assert fmt(754.5) == "00:12:34.50"
    assert fmt(3723) == "01:02:03.00"
    assert parse(fmt(5423.37)) == pytest.approx(5423.37)
```

- [ ] **Step 3: Run it, expect FAIL** — `uv run pytest tests/test_timecode.py -v` → ImportError (no module).
- [ ] **Step 4: Create scaffold and implement `timecode.py`.** `pyproject.toml`: `requires-python = ">=3.12,<3.13"`, deps from Global Constraints, `[project.optional-dependencies] local = ["faster-whisper"]`, `[dependency-groups] dev = ["pytest"]`, hatchling build with `packages = ["clipper"]`, `[project.scripts] clipper = "clipper.cli:main"`, `[tool.pytest.ini_options] markers = ["ffmpeg: needs ffmpeg on PATH"]`. `config.toml`: `transcribe_model = "whisper-large-v3"`, `llm_model = "gemini-flash-latest"` (replace with the id checked in Step 1 if that alias is gone), `local_model = "small.en"`, `fallback_to_local = true`. CI: ubuntu-latest, `astral-sh/setup-uv`, `sudo apt-get install -y ffmpeg`, `uv sync`, `uv run pytest`. `parse` rejects negatives and minutes/seconds ≥ 60 in colon form.
- [ ] **Step 5: Run it, expect PASS** — `uv run pytest -v`.
- [ ] **Step 6: Commit** — `git add -A && git commit -m "chore: scaffold project, add timecode" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"` (this first commit also adds SPEC/ARCHITECTURE/ROADMAP and this plan).

---

### Task 2: Models + config loading

**Files:**
- Create: `clipper/models.py`, `clipper/config.py`, `creators/example.toml`
- Test: `tests/test_models.py`, `tests/test_config.py`

**Interfaces:**
- Consumes: `timecode.parse/fmt`.
- Produces (models.py):
  - `Layout = Literal["stacked", "split", "center", "blurfit"]`, `Content = Literal["talk", "stream"]`, `Box = tuple[int, int, int, int]`
  - `Word(start: float, end: float, word: str)`, `Segment(start: float, end: float, text: str, no_speech_prob: float = 0.0)`
  - `Transcript(backend: str, language: str, duration: float, segments: list[Segment], words: list[Word])`
  - `Candidate(start: str, end: str, hook: str, reason: str, titles: list[str], score: int)` (score 1–10), `Candidates(clips: list[Candidate])`
  - `Clip(id: str, enabled: bool = True, start: float, end: float, layout: Layout | None = None, content: Content | None = None, hook: str = "", reason: str = "", titles: list[str] = [], score: int = 0, keep: list[float] = [], extra_cuts: list[tuple[float, float]] = [], word_fixes: dict[float, str] = {})` — all time fields (incl. `word_fixes` keys) accept strings or floats on input and serialize via `fmt`.
  - `Timeline(schema_version: Literal[1] = 1, source: str, creator: str, default_layout: Layout, clips: list[Clip])` — ids unique, `end > start`.
  - `class TimelineError(ValueError)`
  - `load_timeline(path: Path) -> Timeline` (pydantic errors → `TimelineError` whose message names clip id + field, e.g. `clip c03, field end: ...`)
  - `save_timeline(tl: Timeline, path: Path) -> None` (atomic, via `job.atomic_write_text` from Task 3 — until then write directly; Task 3 switches it)
  - `check_timeline(tl: Timeline, duration: float) -> list[str]` — raises `TimelineError` for an enabled clip outside `[0, duration]` (message `c01.end ...`), returns warnings for enabled clips whose length is outside 20–60 s.
  - Creator config: `StackedCfg(top: Box, bottom: Box, top_ratio: float = 0.33)`, `SplitCfg(top: Box, bottom: Box)`, `CenterCfg(box: Box | None = None)`, `LayoutCfg(stacked: StackedCfg | None = None, split: SplitCfg | None = None, center: CenterCfg = CenterCfg())`, `TranscribeCfg(backend: Literal["groq","local"] = "groq", language: str = "en", vocabulary: str = "")`, `CutsCfg(silence_min: float | None = None, pad: float = 0.08)`, `CaptionCfg(font="Montserrat ExtraBold", size=80, color="#FFFFFF", highlight="#FFE500", outline=6, max_words=3, y=0.62)`, `CreatorConfig(name: str, default_layout: Layout = "center", content: Content = "talk", clip_count: int = 8, audio_track: int = 0, render_audio_track: int = 0, transcribe: TranscribeCfg = ..., dictionary: dict[str, str] = {}, layout: LayoutCfg = ..., cuts: CutsCfg = ..., captions: CaptionCfg = ...)`
  - `AppConfig(transcribe_model: str = "whisper-large-v3", llm_model: str, local_model: str = "small.en", fallback_to_local: bool = True)`
- Produces (config.py): `load_creator(slug: str, root: Path) -> CreatorConfig`, `load_app_config(root: Path) -> AppConfig`, `load_env(path: Path) -> None` (sets `KEY=VALUE` lines into `os.environ` only if not already set; ignores blanks and `#` lines; missing file is fine).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_models.py
import json, pytest
from clipper.models import load_timeline, save_timeline, check_timeline, TimelineError

def tl_dict(**clip):
    c = {"id": "c01", "start": "00:00:10.00", "end": "00:00:40.00"} | clip
    return {"schema_version": 1, "source": "a.mp4", "creator": "juan",
            "default_layout": "center", "clips": [c]}

def write(tmp_path, d):
    p = tmp_path / "timeline.json"; p.write_text(json.dumps(d)); return p

def test_round_trip(tmp_path):
    p = write(tmp_path, tl_dict(start="00:12:34.2", end=784.0, word_fixes={"00:12:50.32": "Lucia"}))
    tl = load_timeline(p)
    assert tl.clips[0].start == 754.2 and tl.clips[0].word_fixes == {770.32: "Lucia"}
    save_timeline(tl, p)
    raw = json.loads(p.read_text())
    assert raw["clips"][0]["start"] == "00:12:34.20"
    assert load_timeline(p) == tl

def test_end_before_start_names_clip_and_field(tmp_path):
    d = tl_dict(id="c03", start="00:01:00", end="00:00:30")
    with pytest.raises(TimelineError, match=r"c03.*end|end.*c03"):
        load_timeline(write(tmp_path, d))

def test_unknown_layout_names_clip_and_field(tmp_path):
    with pytest.raises(TimelineError, match=r"c01.*layout"):
        load_timeline(write(tmp_path, tl_dict(layout="vertical")))

def test_bad_time_string(tmp_path):
    with pytest.raises(TimelineError, match=r"c01.*start"):
        load_timeline(write(tmp_path, tl_dict(start="12:xx")))

def test_check_timeline(tmp_path):
    tl = load_timeline(write(tmp_path, tl_dict(start=10, end=120)))
    with pytest.raises(TimelineError, match=r"c01\.end"):
        check_timeline(tl, duration=100)
    tl = load_timeline(write(tmp_path, tl_dict(start=10, end=85)))
    assert any("c01" in w for w in check_timeline(tl, duration=100))
    tl = load_timeline(write(tmp_path, tl_dict(enabled=False, start=10, end=120)))
    assert check_timeline(tl, duration=100) == []
```

```python
# tests/test_config.py
import os
from clipper.config import load_creator, load_env

def test_load_creator_defaults(tmp_path):
    (tmp_path / "creators").mkdir()
    (tmp_path / "creators/juan.toml").write_text(
        'name = "Juan"\ncontent = "stream"\n[dictionary]\n"Vice Siti" = "Vice City"\n'
        '[layout.stacked]\ntop = [1520, 40, 360, 270]\nbottom = [240, 0, 1440, 1080]\n')
    c = load_creator("juan", tmp_path)
    assert c.clip_count == 8 and c.captions.size == 80 and c.captions.highlight == "#FFE500"
    assert c.dictionary == {"Vice Siti": "Vice City"}
    assert c.layout.stacked.top_ratio == 0.33 and c.cuts.silence_min is None

def test_load_env_does_not_override(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "keep")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    (tmp_path / ".env").write_text("# c\nGROQ_API_KEY=new\n\nGEMINI_API_KEY=abc\n")
    load_env(tmp_path / ".env")
    assert os.environ["GROQ_API_KEY"] == "keep" and os.environ["GEMINI_API_KEY"] == "abc"
```

- [ ] **Step 2: Run, expect FAIL** — `uv run pytest tests/test_models.py tests/test_config.py -v`.
- [ ] **Step 3: Implement `models.py` and `config.py`.** Time fields use a `BeforeValidator(timecode.parse)` + `PlainSerializer(timecode.fmt)` annotated type. Map pydantic `loc` like `("clips", 2, "end")` to `clip <id>, field end` using the raw JSON's clip id at that index (fall back to `clips[2]`). `creators/example.toml` = the ARCHITECTURE §3.4 example, adjusted to these field names.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** — `feat: add data models and config loading`.

---

### Task 3: Job folder helpers + probe + frame grab

**Files:**
- Create: `clipper/job.py`, `clipper/probe.py`
- Modify: `clipper/models.py` (`save_timeline` uses `atomic_write_text`)
- Test: `tests/test_job.py`, `tests/test_probe.py`

**Interfaces:**
- Produces (job.py):
  - `job_slug(creator: str, video: Path) -> str` — lowercase, non-alphanumerics → `-`, collapsed, trimmed.
  - `atomic_write_text(path: Path, text: str) -> None` — writes `path.with_suffix(path.suffix + ".tmp")` then `os.replace`; on exception removes the temp file and re-raises.
  - `backup_timeline(path: Path) -> Path` — copies to `timeline.<YYYY-MM-DDTHH-MM>.bak.json` beside it (add `-2`, `-3` if the name exists).
  - `@dataclass Job(dir: Path, source: Path, creator: str, info: SourceInfo)` with properties `audio`, `chunks_dir`, `loudness`, `transcript`, `candidates`, `timeline`, `review`, `titles`, `clips_dir`, `log` (paths per ARCHITECTURE §4); `create_job(video: Path, creator: str, root: Path) -> Job` (writes `job.json`, reuses existing), `load_job(dir: Path) -> Job`.
- Produces (probe.py): `@dataclass SourceInfo(duration: float, width: int, height: int, fps: float, audio_tracks: int)`; `probe(path: Path) -> SourceInfo` (ffprobe JSON; fps from `avg_frame_rate`); `grab_frame(video: Path, at: float, out: Path) -> Path` (`ffmpeg -ss at -i video -frames:v 1 out`).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_job.py
from pathlib import Path
import pytest
from clipper.job import job_slug, atomic_write_text, backup_timeline

def test_job_slug_sanitizes():
    assert job_slug("juan", Path("C:/v/My Stream #3!.mp4")) == "juan-my-stream-3"

def test_atomic_write_leaves_no_file_on_error(tmp_path, monkeypatch):
    target = tmp_path / "transcript.json"
    import clipper.job as job
    def boom(*a): raise KeyboardInterrupt
    monkeypatch.setattr(job.os, "replace", boom)
    with pytest.raises(KeyboardInterrupt):
        atomic_write_text(target, "{}")
    assert list(tmp_path.iterdir()) == []

def test_backup_timeline(tmp_path):
    p = tmp_path / "timeline.json"; p.write_text("x")
    b1, b2 = backup_timeline(p), backup_timeline(p)
    assert b1 != b2 and b1.read_text() == "x" and b1.name.startswith("timeline.") and b1.name.endswith(".bak.json")
```

```python
# tests/test_probe.py
import pytest
from clipper.probe import probe, grab_frame

@pytest.mark.ffmpeg
def test_probe(lavfi_video):
    info = probe(lavfi_video("a b.mp4", seconds=3))
    assert (info.width, info.height, info.audio_tracks) == (1920, 1080, 1)
    assert info.duration == pytest.approx(3, abs=0.1) and info.fps == pytest.approx(30)

@pytest.mark.ffmpeg
def test_grab_frame(lavfi_video, tmp_path):
    out = grab_frame(lavfi_video("f.mp4", seconds=3), 1.0, tmp_path / "f.png")
    assert out.stat().st_size > 0
```

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement `job.py` and `probe.py`; switch `save_timeline` to `atomic_write_text`.**
- [ ] **Step 4: Run, expect PASS** — `uv run pytest -v`.
- [ ] **Step 5: Commit** — `feat: add job folder helpers and ffprobe wrapper`.

---

### Task 4: Audio extraction, chunks, loudness spikes

**Files:**
- Create: `clipper/audio.py`
- Test: `tests/test_audio.py`

**Interfaces:**
- Consumes: `probe.SourceInfo`.
- Produces:
  - `extract_audio(video: Path, out_wav: Path, track: int, info: SourceInfo) -> Path` — raises `ValueError("<video> has no audio track <n> (found <k>)")` if `track >= info.audio_tracks`; else `ffmpeg -i video -map 0:a:<track> -ac 1 -ar 16000 out_wav`.
  - `make_chunks(wav: Path, out_dir: Path, chunk_s: float = 600) -> list[tuple[Path, float]]` — `(chunk_path, offset_seconds)`, mp3 mono 16 kHz 32 kbps, files `000.mp3`, `001.mp3`…
  - `spikes_from_samples(samples: np.ndarray, rate: int, window: float = 0.5, k: float = 4.0, min_gap: float = 20.0) -> list[float]`
  - `loudness_spikes(wav: Path) -> list[float]` (reads with stdlib `wave`, int16 → float32, calls the above)

Spike algorithm (not determined by the signature):
```
rms_db per window = 20*log10(rms + 1e-9)
thr = median(rms_db) + k * MAD(rms_db)          # MAD = median(|x - median|)
candidates = window start times where rms_db > thr, sorted by rms_db descending
keep a candidate only if it is >= min_gap seconds from every kept one
return sorted kept times
```

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_audio.py
import numpy as np, pytest, wave
from clipper.audio import spikes_from_samples, extract_audio, make_chunks
from clipper.probe import probe

def test_spike_found_in_burst():
    rate = 16000
    rng = np.random.default_rng(0)
    x = rng.normal(0, 0.01, 60 * rate).astype(np.float32)
    x[30 * rate:31 * rate] = rng.normal(0, 0.8, rate)
    s = spikes_from_samples(x, rate)
    assert len(s) == 1 and 29.9 <= s[0] <= 31.0

def test_min_gap_merges_close_spikes():
    rate = 16000
    x = np.full(60 * rate, 0.01, np.float32)
    x[10 * rate:10 * rate + 8000] = 0.9
    x[15 * rate:15 * rate + 8000] = 0.9
    assert len(spikes_from_samples(x, rate, min_gap=20)) == 1

@pytest.mark.ffmpeg
def test_extract_and_chunk(lavfi_video, tmp_path):
    v = lavfi_video("a.mp4", seconds=25)
    wav = extract_audio(v, tmp_path / "audio.wav", 0, probe(v))
    with wave.open(str(wav)) as w:
        assert (w.getnchannels(), w.getframerate()) == (1, 16000)
    chunks = make_chunks(wav, tmp_path / "chunks", chunk_s=10)
    assert [o for _, o in chunks] == [0, 10, 20]

@pytest.mark.ffmpeg
def test_extract_audio_missing_track_raises(lavfi_video, tmp_path):
    v = lavfi_video("silent.mp4", seconds=3, audio=False)
    with pytest.raises(ValueError, match="no audio track 0"):
        extract_audio(v, tmp_path / "a.wav", 0, probe(v))
```

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement `audio.py`.**
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** — `feat: add audio extraction, chunking, loudness spikes`.

---

### Task 5: Transcription (Groq backend)

**Files:**
- Create: `clipper/transcribe.py`
- Test: `tests/test_transcribe.py`

**Interfaces:**
- Consumes: `audio.make_chunks`, models `Transcript/Segment/Word`, `CreatorConfig`, `AppConfig`.
- Produces:
  - `stitch(parts: list[tuple[float, list[Segment], list[Word]]]) -> tuple[list[Segment], list[Word]]` — adds each part's offset to every time.
  - `drop_hallucinations(segments, words, no_speech_max: float = 0.6) -> tuple[list[Segment], list[Word]]` — drops segments with `no_speech_prob > no_speech_max`, and any run of ≥ 3 consecutive segments with identical normalized text (lowercase, stripped punctuation); drops words whose midpoint falls inside a dropped segment.
  - `build_whisper_prompt(vocabulary: str) -> str` — vocabulary followed by `"Um, so, like, uh, I mean, you know, we were, uh, playing."` (keeps fillers in the transcript).
  - `groq_chunk(path: Path, model: str, prompt: str) -> tuple[list[Segment], list[Word]]` — `Groq().audio.transcriptions.create(file=..., model=model, language="en", prompt=prompt, response_format="verbose_json", timestamp_granularities=["word", "segment"])`; map response (dicts or objects) to models.
  - `transcribe(job: Job, creator: CreatorConfig, app: AppConfig, log: logging.Logger) -> Transcript` — chunks → `groq_chunk` per chunk → `stitch` → `drop_hallucinations` → `Transcript(backend=f"groq:{model}", language="en", duration=job.info.duration, ...)`. On `groq.RateLimitError`: wait `retry-after` seconds (cap 900) and retry, at most 3 times per chunk, logging each wait; after that raise `RateLimitedError` (defined here) carrying the index of the failed chunk. (Task 15 adds the local fallback at this point.)
  - Raises `RuntimeError("GROQ_API_KEY is not set (see .env.example)")` before any work if the key is missing.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_transcribe.py
from clipper.models import Segment, Word
from clipper.transcribe import stitch, drop_hallucinations, build_whisper_prompt

def test_stitch_applies_offsets():
    a = ([Segment(start=0, end=2, text="hi")], [Word(start=0, end=0.5, word="hi")])
    b = ([Segment(start=1, end=3, text="yo")], [Word(start=1, end=1.4, word="yo")])
    segs, words = stitch([(0, *a), (600, *b)])
    assert [s.start for s in segs] == [0, 601] and [w.end for w in words] == [0.5, 601.4]

def test_drop_high_no_speech():
    segs = [Segment(start=0, end=2, text="real"), Segment(start=2, end=4, text="music", no_speech_prob=0.9)]
    words = [Word(start=0.5, end=1, word="real"), Word(start=2.5, end=3, word="music")]
    s, w = drop_hallucinations(segs, words)
    assert [x.text for x in s] == ["real"] and [x.word for x in w] == ["real"]

def test_drop_repeated_runs():
    segs = [Segment(start=i, end=i + 1, text="Thanks for watching!") for i in range(3)]
    segs.append(Segment(start=3, end=4, text="ok"))
    s, _ = drop_hallucinations(segs, [])
    assert [x.text for x in s] == ["ok"]

def test_prompt_keeps_vocab_and_fillers():
    p = build_whisper_prompt("GTA VI, Lucia")
    assert p.startswith("GTA VI, Lucia") and "uh" in p

def test_transcribe_stitches_chunks(monkeypatch, tmp_path):
    import clipper.transcribe as t
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setattr(t, "make_chunks", lambda wav, d, chunk_s=600: [(tmp_path / "0", 0), (tmp_path / "1", 600)])
    monkeypatch.setattr(t, "groq_chunk", lambda p, m, pr: ([Segment(start=0, end=1, text="a")], [Word(start=0, end=1, word="a")]))
    # build a minimal Job with info.duration=1200 (see Task 3 Job/SourceInfo) and default CreatorConfig/AppConfig
    tr = t.transcribe(make_job(tmp_path, duration=1200), default_creator(), default_app(), logging.getLogger())
    assert [w.start for w in tr.words] == [0, 600] and tr.backend == "groq:whisper-large-v3"
```

(`make_job`, `default_creator`, `default_app` go in `tests/conftest.py` as small helpers; add `import logging` at the top.)

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement `transcribe.py`.**
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Live smoke check (manual):** with a real key, run `uv run python -c "..."` (or a temporary script) on one 2-minute sample chunk; confirm words have timestamps. Do not commit the script.
- [ ] **Step 6: Commit** — `feat: add Groq transcription with stitching and hallucination filter`.

---

### Task 6: WER script + accuracy check (decision gate)

**Files:**
- Create: `scripts/wer.py`, `notes/accuracy.md`
- Test: `tests/test_wer.py`

**Interfaces:**
- Produces: `wer(ref: str, hyp: str) -> float` (word-level Levenshtein / ref word count; lowercase, punctuation stripped); CLI `uv run python scripts/wer.py REF.txt HYP.txt` prints e.g. `WER 12.4%`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_wer.py
import pytest, sys
sys.path.insert(0, "scripts")
from wer import wer

def test_wer():
    assert wer("The car exploded.", "the car exploded") == 0
    assert wer("the red car", "the car") == pytest.approx(1 / 3)
    assert wer("a b", "a b c d") == pytest.approx(1.0)
```

- [ ] **Step 2: Run, expect FAIL. Step 3: implement. Step 4: run, expect PASS.**
- [ ] **Step 5: Accuracy check (manual).** On the 5-min hand-corrected English excerpt, transcribe with: (a) no vocabulary, (b) vocabulary prompt, (c) mic-only track if the sample has one, (d) `whisper-large-v3-turbo`. Record WER per setting in `notes/accuracy.md` and set the best as defaults in `config.toml` / `creators/example.toml`. **Gate:** if every setting is far above 15%, follow ROADMAP M1's gate (continue with heavier manual fixes; record honestly).
- [ ] **Step 6: Commit** — `feat: add WER script and record transcription accuracy`.

---

### Task 7: Clip words with fixes

**Files:**
- Create: `clipper/words.py`
- Test: `tests/test_words.py`

**Interfaces:**
- Produces:
  - `norm(text: str) -> str` — lowercase, strip surrounding punctuation.
  - `apply_dictionary(words: list[Word], dictionary: dict[str, str]) -> list[Word]` — a key of n tokens matches n consecutive words by `norm`; replaced by one word with the replacement text, `start` of the first and `end` of the last; trailing punctuation of the last matched word is kept.
  - `apply_word_fixes(words: list[Word], fixes: dict[float, str]) -> list[Word]` — replace text of the word whose `start` is within 0.01 s of the key; unmatched keys are ignored.
  - `clip_words(transcript: Transcript, start: float, end: float, dictionary: dict[str, str], fixes: dict[float, str]) -> list[Word]` — words whose midpoint is in `[start, end]`, dictionary then fixes applied. Returns new objects; never mutates the transcript.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_words.py
from clipper.models import Word, Transcript
from clipper.words import apply_dictionary, apply_word_fixes, clip_words

W = lambda s, e, t: Word(start=s, end=e, word=t)

def test_dictionary_multi_word():
    out = apply_dictionary([W(0, .3, "in"), W(.3, .6, "Vice"), W(.6, .9, "Siti.")], {"Vice Siti": "Vice City"})
    assert [(w.word, w.start, w.end) for w in out] == [("in", 0, .3), ("Vice City.", .3, .9)]

def test_dictionary_single_case_insensitive():
    assert apply_dictionary([W(0, 1, "lucya,")], {"Lucya": "Lucia"})[0].word == "Lucia,"

def test_word_fixes_by_start_time():
    out = apply_word_fixes([W(10.0, 10.3, "Lusha"), W(10.3, 10.5, "ran")], {10.005: "Lucia", 99.0: "x"})
    assert [w.word for w in out] == ["Lucia", "ran"]

def test_clip_words_range_and_no_mutation():
    tr = Transcript(backend="t", language="en", duration=10, segments=[],
                    words=[W(0, 1, "a"), W(4.8, 5.4, "b"), W(9, 9.5, "c")])
    out = clip_words(tr, 5.0, 9.0, {}, {4.8: "B"})
    assert [w.word for w in out] == ["B"] and tr.words[1].word == "b"
```

- [ ] **Step 2: Run, expect FAIL. Step 3: implement. Step 4: run, expect PASS.**
- [ ] **Step 5: Commit** — `feat: add clip word selection with dictionary and word fixes`.

---

### Task 8: Cuts and time re-map

**Files:**
- Create: `clipper/edit.py`
- Test: `tests/test_edit.py`

**Interfaces:**
- Consumes: `Word`, `words.norm`.
- Produces:
  - `ALWAYS_FILLERS`, `CONTEXT_FILLERS` (incl. two-word `"you know"`, `"i mean"`), `SILENCE_DEFAULTS = {"talk": 0.5, "stream": 1.5}`, `ISOLATION_GAP = 0.25`, `MIN_REMAINING = 10.0`
  - `@dataclass(frozen=True) Cut(start: float, end: float, kind: Literal["silence", "filler", "manual"], text: str = "")`
  - `cut_list(words: list[Word], start: float, end: float, content: Content, silence_min: float | None = None, keep: list[float] = (), extra_cuts: list[tuple[float, float]] = (), pad: float = 0.08, min_remaining: float = MIN_REMAINING) -> list[Cut]`
  - `keep_ranges(start: float, end: float, cuts: list[Cut]) -> list[tuple[float, float]]`
  - `remap(t: float, start: float, cuts: list[Cut]) -> float | None`

Rules (`cut_list`, in order):
1. `smin = silence_min if not None else SILENCE_DEFAULTS[content]`.
2. Silence: gaps start→first word, between words, last word→end, longer than `smin`, cut with padding on the speech side(s): leading `(start, first.start - pad)`, middle `(prev.end + pad, next.start - pad)`, trailing `(last.end + pad, end)`. No words → no silence cuts.
3. Fillers: `ALWAYS_FILLERS` words always → `(w.start, w.end)`. `CONTEXT_FILLERS` only when `content == "talk"` and isolated: gap to previous **or** next word ≥ `ISOLATION_GAP` (clip edge counts as a gap), or the same filler repeats consecutively; two-word fillers cut as one span.
4. Merge overlapping or touching cuts (gap < 0.05 s); merged kind: `filler` if any part is filler else `silence`; text joined with spaces.
5. **If the remaining (uncut) length < `min_remaining`, drop all silence cuts** (protects no-talk moments) and re-merge.
6. Remove cuts whose `start` is within 0.02 s of a `keep` time.
7. Add `extra_cuts` as `manual`, merge again (manual wins kind), clamp all to `[start, end]`, sort.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_edit.py
import pytest
from clipper.models import Word
from clipper.edit import cut_list, keep_ranges, remap, Cut

W = lambda t, s, e: Word(start=s, end=e, word=t)
WORDS = [W("Okay", 0, .3), W("so", .3, .5), W("uh", 1.0, 1.2), W("the", 1.25, 1.4),
         W("car", 1.4, 1.7), W("exploded", 3.0, 3.5)]

def spans(cuts): return [(round(c.start, 2), round(c.end, 2), c.kind) for c in cuts]

def test_talk_cuts_with_min_remaining_off():
    cuts = cut_list(WORDS + [W("wow", 14.0, 14.5)], 0, 15.0, "talk", min_remaining=0)
    assert spans(cuts)[:3] == [(0.3, 0.5, "filler"), (1.0, 1.2, "filler"), (1.78, 2.92, "silence")]

def test_stream_only_always_fillers_and_long_gaps():
    cuts = cut_list(WORDS + [W("wow", 14.0, 14.5)], 0, 15.0, "stream", min_remaining=0)
    assert spans(cuts) == [(1.0, 1.2, "filler"), (3.58, 13.92, "silence")]

def test_like_as_real_word_kept():
    ws = [W("I", 0, .2), W("like", .2, .5), W("it", .5, .7)]
    assert cut_list(ws, 0, .7, "talk") == []

def test_keep_and_extra_cuts():
    ws = WORDS + [W("wow", 14.0, 14.5)]
    cuts = cut_list(ws, 0, 15.0, "stream", keep=[1.0], extra_cuts=[(14.5, 14.9)], min_remaining=0)
    assert (1.0, 1.2, "filler") not in spans(cuts) and (14.5, 14.9, "manual") in spans(cuts)

def test_mostly_silent_clip_keeps_silence():
    ws = [W("Let's", 0, .3), W("go", .3, .6)]
    assert cut_list(ws, 0, 30.0, "stream") == []
    assert cut_list([], 0, 30.0, "talk") == []

def test_keep_ranges_and_remap():
    cuts = [Cut(1.0, 1.2, "filler"), Cut(1.78, 2.92, "silence")]
    assert keep_ranges(0, 4.0, cuts) == [(0, 1.0), (1.2, 1.78), (2.92, 4.0)]
    assert remap(0.5, 0, cuts) == 0.5
    assert remap(1.1, 0, cuts) is None
    assert remap(1.5, 0, cuts) == pytest.approx(1.3)
    assert remap(3.0, 0, cuts) == pytest.approx(1.66)
    assert remap(12.5, 10.0, []) == 2.5
```

- [ ] **Step 2: Run, expect FAIL. Step 3: implement. Step 4: run, expect PASS.**
- [ ] **Step 5: Commit** — `feat: add silence/filler cut list and time re-map`.

---

### Task 9: Captions (ASS)

**Files:**
- Create: `clipper/captions.py`; add `fonts/Montserrat-ExtraBold.ttf` + `fonts/OFL.txt` (from Google Fonts)
- Test: `tests/test_captions.py`

**Interfaces:**
- Consumes: `Word`, `CaptionCfg`.
- Produces:
  - `ass_color(hex_rgb: str) -> str` — `"#FFE500"` → `"&H0000E5FF"` (`&HAABBGGRR`, alpha 00).
  - `ass_time(t: float) -> str` — `1.234` → `"0:00:01.23"`.
  - `cards(words: list[Word], max_words: int = 3, max_gap: float = 0.6) -> list[list[Word]]` — new card after `max_words`, after a word ending in `. , ? !`, or before a word whose gap from the previous one > `max_gap`.
  - `write_ass(words: list[Word], cfg: CaptionCfg, path: Path, width: int = 1080, height: int = 1920) -> None` — `words` are already in **output** time. One `Default` style (font, size, white primary, black outline `cfg.outline`, bold, `\an5`). One `Dialogue` per word: the whole card's text, the active word wrapped in `{\c<highlight>}…{\c<color>}`, `\pos(width/2, cfg.y*height)`; active from the word's start to the next word's start in the card (last word: to its own end). Empty `words` → valid file with no Dialogue lines.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_captions.py
from clipper.models import Word, CaptionCfg
from clipper.captions import ass_color, ass_time, cards, write_ass

W = lambda t, s, e: Word(start=s, end=e, word=t)

def test_ass_color_and_time():
    assert ass_color("#FFE500") == "&H0000E5FF" and ass_color("#FFFFFF") == "&H00FFFFFF"
    assert ass_time(1.234) == "0:00:01.23" and ass_time(3723.5) == "1:02:03.50"

def test_cards_break_on_punctuation_and_count():
    ws = [W(t, i * .3, i * .3 + .3) for i, t in enumerate("Bro, I did not expect that.".split())]
    assert [[w.word for w in c] for c in cards(ws)] == [["Bro,"], ["I", "did", "not"], ["expect", "that."]]

def test_cards_break_on_gap():
    assert len(cards([W("a", 0, .2), W("b", 1.0, 1.2)])) == 2

def test_write_ass(tmp_path):
    p = tmp_path / "c.ass"
    write_ass([W("I", 0, .3), W("did", .3, .6), W("not", .6, .9)], CaptionCfg(), p)
    lines = [l for l in p.read_text(encoding="utf-8").splitlines() if l.startswith("Dialogue:")]
    assert len(lines) == 3
    assert lines[0].startswith("Dialogue: 0,0:00:00.00,0:00:00.30,Default")
    assert "&H0000E5FF" in lines[1] and "did" in lines[1]
    write_ass([], CaptionCfg(), p)
    assert "Dialogue:" not in p.read_text(encoding="utf-8")
```

- [ ] **Step 2: Run, expect FAIL. Step 3: implement. Step 4: run, expect PASS.**
- [ ] **Step 5: Commit** — `feat: add word-highlight ASS captions and bundled font`.

---

### Task 10: Render (filtergraph, encoder, render_clip)

**Files:**
- Create: `clipper/render.py`
- Test: `tests/test_render.py`

**Interfaces:**
- Consumes: `edit.cut_list/keep_ranges/remap`, `words.clip_words`, `captions.write_ass`, `Job`, `Clip`, `CreatorConfig`, `Transcript`.
- Produces:
  - `OUT_W, OUT_H = 1080, 1920`; `class RenderError(RuntimeError)`
  - `check_boxes(layout: Layout, cfg: LayoutCfg, src_w: int, src_h: int) -> None` — raises `ValueError("layout.<layout>.<name> box [x, y, w, h] exceeds source <W>x<H>")`; also raises `ValueError("layout.<layout> is not configured")` when `stacked`/`split` config is missing.
  - `build_filter(layout: Layout, cfg: LayoutCfg, ranges: list[tuple[float, float]], src_w: int, src_h: int, fps: float, audio_track: int, ass_name: str | None, fontsdir: str, draft: bool = False) -> str` — output labels `[v]` and `[a]`; `ranges` are relative to the input seek point.
  - `pick_encoder(draft: bool) -> list[str]` (`functools.cache` on the QSV probe)
  - `render_clip(job: Job, clip: Clip, timeline: Timeline, creator: CreatorConfig, transcript: Transcript, root: Path, draft: bool = False) -> Path` — writes `clips/<id>.ass` and `clips/<id>.mp4` (draft: `<id>.draft.mp4`); raises `RenderError` with the last 20 lines of FFmpeg stderr on failure.

Filtergraph pieces (exact values):
- Per range `i` (`a`,`b`): `[0:v]trim=start=a:end=b,setpts=PTS-STARTPTS[v{i}]` and `[0:a:{audio_track}]atrim=start=a:end=b,asetpts=PTS-STARTPTS,afade=t=in:d=0.015,afade=t=out:st={b-a-0.015}:d=0.015[a{i}]`, then `concat=n={N}:v=1:a=1[cv][a]`.
- Cover-fit helper for a box into a `W×H` panel: `crop=w:h:x:y,scale=W:H:force_original_aspect_ratio=increase,crop=W:H`.
- `center`: box or default centered `(round(src_h*9/16), src_h)` box → cover-fit 1080×1920.
- `stacked`: `top_h = 2*round(1920*top_ratio/2)` (0.33 → 634), `bottom_h = 1920 - top_h`; `split[s1][s2]`, two cover-fits, `vstack`.
- `split`: same with 960/960.
- `blurfit`: `split[s1][s2];[s1]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:2[bg];[s2]scale=1080:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2`.
- Numbers in the graph are written with `f"{round(x, 3):g}"` (so `4 - 0.015` prints `3.985`).
- Then `fps={min(fps, 60):g}`, then (if `ass_name`) `subtitles={ass_name}:fontsdir={fontsdir}`, then (draft) `scale=540:960`, ending in `[v]`.

`render_clip` steps: `clip_words` (dictionary + word_fixes) → `cut_list` with `clip.content or creator.content`, `creator.cuts` → `keep_ranges` → remap word times into output time (drop `None`) → `write_ass` → `seek = max(0, clip.start - 1.0)`, ranges shifted by `-seek` → `check_boxes` → `build_filter` with `fontsdir = os.path.relpath(root/"fonts", clips_dir).replace("\\", "/")` → `ffmpeg -y -ss seek -i source -filter_complex ... -map [v] -map [a] <encoder> -c:a aac -b:a 160k <id>.mp4` with `cwd=clips_dir`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_render.py
import pytest
from clipper.models import LayoutCfg, StackedCfg, SplitCfg
from clipper.render import build_filter, check_boxes

ST = LayoutCfg(stacked=StackedCfg(top=(1520, 40, 360, 270), bottom=(240, 0, 1440, 1080)),
               split=SplitCfg(top=(100, 140, 800, 800), bottom=(1020, 140, 800, 800)))

def bf(layout, ranges=[(1.0, 21.0)], ass="c01.ass", **kw):
    return build_filter(layout, ST, ranges, 1920, 1080, 60, 0, ass, "../../../fonts", **kw)

def test_concat_count_and_fades():
    g = bf("center", ranges=[(1, 5), (6, 10), (11, 30)])
    assert "concat=n=3:v=1:a=1" in g and "afade=t=out:st=3.985:d=0.015" in g

def test_layouts():
    assert "scale=1080:634" in bf("stacked") and "scale=1080:1286" in bf("stacked") and "vstack" in bf("stacked")
    assert "scale=1080:960" in bf("split")
    assert "boxblur" in bf("blurfit")
    assert "crop=608:1080:656:0" in bf("center")

def test_subtitles_optional_and_draft():
    assert "subtitles=c01.ass:fontsdir=../../../fonts" in bf("center")
    assert "subtitles" not in bf("center", ass=None)
    assert "scale=540:960" in bf("center", draft=True)
    assert "fps=60" in bf("center")

def test_check_boxes_rejects_box_outside_source():
    with pytest.raises(ValueError, match=r"layout\.stacked\.top box .* exceeds source 1280x720"):
        check_boxes("stacked", ST, 1280, 720)
    with pytest.raises(ValueError, match="layout.split is not configured"):
        check_boxes("split", LayoutCfg(), 1920, 1080)
```

- [ ] **Step 2: Run, expect FAIL. Step 3: implement. Step 4: run, expect PASS.**
- [ ] **Step 5: Commit** — `feat: add FFmpeg filtergraph builder and clip renderer`.

---

### Task 11: CLI `render` and `frame` (first real clip)

**Files:**
- Create: `clipper/cli.py`
- Test: `tests/test_cli_render.py`

**Interfaces:**
- Consumes: `load_job`, `load_timeline`, `check_timeline`, `load_creator`, `render_clip`, `grab_frame`, `Transcript`.
- Produces: `main(argv: list[str] | None = None) -> int` with subcommands:
  - `render JOB [--clip ID ...] [--draft]` — loads job, timeline (+ `check_timeline`, print warnings), transcript, creator; renders the given clips or all enabled; prints one line per clip with output path and seconds taken; exit 1 with the `TimelineError`/`ValueError`/`RenderError` message on failure, rendering nothing if validation fails.
  - `frame VIDEO --at HH:MM:SS [--out PATH]` — default out `frame_<HH-MM-SS>.png` next to the video; prints the path and source size.
  - Project root = `Path.cwd()` (folder containing `config.toml`); error if missing.

- [ ] **Step 1: Write the failing test** (`@pytest.mark.ffmpeg`): build a 25 s lavfi video at a path containing a space; create a job folder by hand with `job.json`, a `transcript.json` with words `"This"(1.0–1.3) "is"(1.3–1.5) "uh"(2.0–2.2) "a"(2.3–2.5) "test"(2.5–3.0)`, a `timeline.json` with one enabled clip `c01` 00:00:00.50–00:00:22.00, `center` layout; a `creators/juan.toml` with `name = "Juan"`; copy `config.toml` and `fonts/` into `tmp_path`, `monkeypatch.chdir(tmp_path)`. Assert `main(["render", str(jobdir), "--clip", "c01"]) == 0`, `probe(clips/c01.mp4)` is 1080×1920, and `clips/c01.ass` contains `Dialogue:`. Second test: timeline with `end` before `start` → `main([...]) == 1` and no `clips/c01.mp4`.
- [ ] **Step 2: Run, expect FAIL. Step 3: implement. Step 4: run, expect PASS.**
- [ ] **Step 5: Manual check:** hand-write a timeline for one real sample; render; watch it on your phone; record seconds per clip in `notes/accuracy.md` (render time section). Try `--draft`.
- [ ] **Step 6: Commit** — `feat: add render and frame commands`.

---

### Task 12: Clip picking (one LLM call)

**Files:**
- Create: `clipper/pick.py`, `prompts/pick.md`
- Test: `tests/test_pick.py`

**Interfaces:**
- Consumes: `Transcript`, `Candidates`, `Timeline`, `Clip`, `CreatorConfig`, `AppConfig`, `timecode`, `job.atomic_write_text`, `job.backup_timeline`.
- Produces:
  - `build_prompt(transcript: Transcript, spikes: list[float], template: str) -> str` — fills `{transcript}` with one line per segment `[HH:MM:SS] text` and one line per spike `[HH:MM:SS] (LOUD)`, merged in time order (whole seconds, truncated).
  - `call_llm(prompt: str, model: str, log: logging.Logger) -> str` — `genai.Client().models.generate_content(model=model, contents=prompt, config={"response_mime_type": "application/json", "response_schema": Candidates})`; up to 3 attempts on API errors (429/5xx) or when the text fails `Candidates.model_validate_json`, sleeping 5 s × attempt; logs every attempt as `llm attempt N`; raises after the 3rd. Raises `RuntimeError("GEMINI_API_KEY is not set (see .env.example)")` if missing.
  - `to_timeline(cands: Candidates, transcript: Transcript, duration: float, creator_slug: str, creator: CreatorConfig, source: str) -> tuple[Timeline, list[str]]` — parse times; snap `start` to the nearest word start and `end` to the nearest word end; drop (with a reason string each) candidates outside `[0, duration]`, shorter than 20 s or longer than 60 s after snapping, or overlapping a higher-scored kept clip; ids `c01…` in chronological order; `enabled` = top `creator.clip_count` by score; `default_layout = creator.default_layout`.
  - `pick(job: Job, creator_slug: str, creator: CreatorConfig, app: AppConfig, root: Path, log: logging.Logger, force: bool = False) -> Timeline` — skips and loads the existing timeline if `job.timeline` exists and not `force`; else spikes (`loudness.json`, computed if missing) → prompt → `call_llm` → write `candidates.json` → `to_timeline` → if `job.timeline` exists, `backup_timeline` first → `save_timeline`. Warn when fewer clips than `clip_count`; raise `RuntimeError("LLM returned no usable clips (see candidates.json)")` on zero.
- `prompts/pick.md`: asks for **10–15** candidates of 20–60 s that work standalone with a strong first line, using `(LOUD)` markers as hints; English hook, reason, exactly 3 titles, score 1–10; times as `HH:MM:SS`; transcript at `{transcript}`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_pick.py
from clipper.models import Transcript, Segment, Word, Candidates, Candidate, CreatorConfig
from clipper.pick import build_prompt, to_timeline

def test_build_prompt_orders_spikes():
    tr = Transcript(backend="t", language="en", duration=100, words=[],
                    segments=[Segment(start=0, end=5, text="Hello there"), Segment(start=65, end=70, text="No way!")])
    p = build_prompt(tr, [66.4], "X\n{transcript}\nY")
    assert "[00:00:00] Hello there\n[00:01:05] No way!\n[00:01:06] (LOUD)" in p

def C(s, e, score): return Candidate(start=s, end=e, hook="h", reason="r", titles=["a", "b", "c"], score=score)

def test_to_timeline_validates_snaps_ranks():
    words = [Word(start=k * .5, end=k * .5 + .4, word="w") for k in range(400)]
    tr = Transcript(backend="t", language="en", duration=200, segments=[], words=words)
    cands = Candidates(clips=[C("00:00:10.2", "00:00:40.3", 9), C("00:00:30", "00:01:00", 7),
                              C("00:01:40", "00:01:50", 8), C("00:02:00", "00:02:55", 6),
                              C("00:03:10", "00:04:20", 5)])
    tl, dropped = to_timeline(cands, tr, 200, "juan", CreatorConfig(name="J", clip_count=1), "a.mp4")
    assert [(c.id, c.start, c.end, c.enabled) for c in tl.clips] == [("c01", 10.0, 40.4, True), ("c02", 120.0, 174.9, False)]
    assert len(dropped) == 3
```

Also a test for `pick` with `call_llm` monkeypatched to return a fixed JSON: first call writes `timeline.json`; editing the file then calling `pick` again (no force) leaves it unchanged; `force=True` creates one `*.bak.json` with the edited content.

- [ ] **Step 2: Run, expect FAIL. Step 3: implement. Step 4: run, expect PASS.**
- [ ] **Step 5: Commit** — `feat: add LLM clip picking with validation and safe timeline writes`.

---

### Task 13: Review and titles files

**Files:**
- Create: `clipper/report.py`
- Test: `tests/test_report.py`

**Interfaces:**
- Consumes: `clip_words`, `cut_list`, `Timeline`, `Transcript`, `CreatorConfig`, `atomic_write_text`.
- Produces:
  - `render_review(tl: Timeline, tr: Transcript, creator: CreatorConfig) -> str` — per clip (all clips, enabled first then disabled): heading `## c01 · 00:00:10.00 → 00:00:40.40 · enabled · score 9`, `**Hook:**`, `**Reason:**`, then the transcript paragraph with every word inside a cut shown as `~~word~~`, then `Cuts (copy a start time into "keep" to undo):` and one line per cut: `- 00:00:01.00 → 00:00:01.20 filler "uh"` / `- 00:00:01.78 → 00:00:02.92 silence 1.14s` / `manual`.
  - `render_titles(tl: Timeline) -> str` — enabled clips only: `## c01`, hook, then the 3 titles as bullets.
  - `write_reports(job: Job, tl, tr, creator) -> None` (atomic writes of `review.md`, `titles.md`).

- [ ] **Step 1: Write the failing test** — timeline with one talk clip 0–15 s over the Task 8 `WORDS`, plus `and` words at 4.0, 4.5 … 13.5 (each 0.4 s long) and `wow` 14.0–14.5, so the clip keeps ≥ 10 s and the silence cut survives; assert `"~~uh~~"` and `'- 00:00:01.00 → 00:00:01.20 filler "uh"'` and `"silence 1.14s"` are in `render_review(...)`; `render_titles` contains `"## c01"` and does not contain a disabled clip's id.
- [ ] **Step 2: Run, expect FAIL. Step 3: implement. Step 4: run, expect PASS.**
- [ ] **Step 5: Commit** — `feat: add review and titles reports`.

---

### Task 14: `run` and `pick` commands (whole pipeline, caching, logging)

**Files:**
- Modify: `clipper/cli.py`
- Test: `tests/test_cli_run.py`

**Interfaces:**
- Consumes: everything above.
- Produces subcommands:
  - `run VIDEO --creator SLUG [--force {transcribe,pick,render} ...] [--draft]` — `load_env(root/".env")` → `create_job` → audio from `creator.audio_track` (skip if `audio.wav` exists unless `--force transcribe`) → `transcript.json` (skip if exists unless `--force transcribe`; written atomically) → `pick(force="pick" in force)` → `write_reports` → render all enabled clips (always) → summary.
  - `pick JOB [--force]` — re-runs pick only (backup on force) and rewrites reports.
  - `render` (Task 11) also rewrites `review.md`/`titles.md` before rendering.
- Logging: logger `clipper` with a console handler and a file handler on `job.log` (append); log each step's duration, LLM attempt count, and rate-limit waits.

- [ ] **Step 1: Write the failing test** (`@pytest.mark.ffmpeg`): 70 s lavfi video; monkeypatch `clipper.cli.transcribe` to return a fixed transcript (words every 0.5 s) and `clipper.pick.call_llm` to return JSON with two valid 25 s candidates. Assert `main(["run", video, "--creator", "juan"]) == 0`; `timeline.json`, `review.md`, `titles.md`, `clips/c01.mp4`, `clips/c02.mp4` exist; `log.txt` contains `llm attempt 1` exactly once. Then edit `timeline.json` (disable c02), run again: transcribe/LLM mocks are **not** called (make them raise on a second call), timeline unchanged. Then `run --force pick`: one `.bak.json` exists.
- [ ] **Step 2: Run, expect FAIL. Step 3: implement. Step 4: run, expect PASS.**
- [ ] **Step 5: Real run (manual):** `uv run clipper run <sample> --creator <slug>` on all three samples; iterate `prompts/pick.md` (time-box 2 days total) until ≥ 5 picks per sample are ones you'd post. Record total run time for a 60-min sample.
- [ ] **Step 6: Commit** — `feat: add run and pick commands with step caching and job log`.

---

### Task 15: Local transcription fallback

**Files:**
- Modify: `clipper/transcribe.py`
- Test: `tests/test_transcribe.py`

**Interfaces:**
- Produces:
  - `local_transcribe(wav: Path, model: str, prompt: str) -> tuple[list[Segment], list[Word]]` — lazy `from faster_whisper import WhisperModel`; on ImportError raise `RuntimeError("Local backend needs: uv sync --extra local")`; `WhisperModel(model, device="cpu", compute_type="int8").transcribe(str(wav), language="en", word_timestamps=True, initial_prompt=prompt, vad_filter=True)`.
  - `transcribe` behavior: `creator.transcribe.backend == "local"` → local for the whole file (`backend=f"local:{model}"`). On `RateLimitedError` with `app.fallback_to_local` → keep finished Groq chunks, run local on the remaining chunks (offsets preserved), backend `"groq+local"`, log the switch; without fallback → re-raise with a message suggesting `fallback_to_local = true` or waiting.

- [ ] **Step 1: Write the failing tests** — monkeypatch `groq_chunk` to succeed for chunk 0 and raise `RateLimitedError` after retries for chunk 1, and `local_transcribe` (patched to accept a chunk path) to return one word at 0.0; with `fallback_to_local=True` assert words at `[0, 600]` and `backend == "groq+local"`; with `False` assert `RateLimitedError` raised.
- [ ] **Step 2: Run, expect FAIL. Step 3: implement. Step 4: run, expect PASS.**
- [ ] **Step 5: Manual:** `uv sync --extra local`; set `backend = "local"` in a creator file; run on a 10-min sample with Wi-Fi off after `candidates.json` exists (use `--force transcribe`); confirm it completes.
- [ ] **Step 6: Commit** — `feat: add local faster-whisper fallback`.

---

### Task 16: Portfolio polish + acceptance run

**Files:**
- Create: `README.md`, `samples/README.md` (where to get the CC demo clip, license)
- Modify: `creators/example.toml`, `notes/accuracy.md`

- [ ] **Step 1: README.md:** what it does (one paragraph + demo GIF/video from CC or own footage), architecture diagram (ARCHITECTURE §1 as Mermaid), setup (`winget install Gyan.FFmpeg`, uv, `uv sync`, `.env`), usage (SPEC §7 flow), design decisions (LLM outputs JSON, FFmpeg renders; free-tier stack; layout presets), measured WER and render times from `notes/accuracy.md`, limitations (English only, free-tier limits, data terms).
- [ ] **Step 2: Fresh-clone check:** clone into a new folder, follow README exactly on Windows, run on one sample. Fix any README gap.
- [ ] **Step 3: Acceptance run:** walk SPEC §8 criteria 1–12 on the three samples; tick each in `notes/acceptance.md` with evidence (command, time, file). Criterion 5: turn Wi-Fi off, edit c03 start/end, `clipper render <job> --clip c03`, confirm ≤ 3 min and other clips' modified times unchanged.
- [ ] **Step 4: CI green:** push to GitHub (public repo), confirm Actions pass.
- [ ] **Step 5: Commit** — `docs: add README, acceptance notes`.
