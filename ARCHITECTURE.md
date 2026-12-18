# Clipper — Architecture (Phase 1)

Companion to `SPEC.md`. Status: draft for approval · 2026-12-18

## 1. Shape

A Python CLI that runs a straight pipeline. Each step reads files from the job folder and writes one file back. No database, no server, no background workers.

```
 raw.mp4
    │
    ▼
 [probe] ──► job.json (source info, creator)
    │
    ▼
 [audio] ──► audio.wav (16 kHz mono) ──► loudness.json (spikes)
    │
    ▼
 [transcribe] ──► transcript.json (segments + words)      ◄── Groq Whisper | local faster-whisper
    │
    ▼
 [pick] ──► candidates.json (raw LLM reply) ──► timeline.json   ◄── Gemini, 1 call
    │                                              ▲
    │                                    you edit this by hand
    ▼                                              │
 [render, per enabled clip]                        │
    ├─ cuts      = transcript + clip range + preset rules + keep/extra_cuts
    ├─ captions  = words in kept ranges, re-mapped to output time ──► clips/c01.ass
    └─ ffmpeg    = seek → trim/concat kept ranges → layout → subtitles → encode ──► clips/c01.mp4
    │
    ▼
 [report] ──► review.md, titles.md
```

**Core rule:** the LLM only produces data (`candidates.json`). `timeline.json` is the only input to rendering besides the transcript and creator config. Anything derived (cuts, caption timings) is recomputed deterministically at render time, so editing start/end never leaves stale data behind.

## 2. Modules

One package, `clipper/`, one module per job. No classes beyond the data models.

| Module | Responsibility | Key functions |
|---|---|---|
| `cli.py` | argparse commands: `run`, `render`, `pick`, `frame`; wires the steps; `--force <step>` | `main()` |
| `config.py` | Load `creators/<slug>.toml` (stdlib `tomllib`) and `.env` API keys; merge with defaults | `load_creator()`, `load_env()` |
| `timecode.py` | `"00:12:34.5"` ↔ seconds; accepts floats too | `parse()`, `fmt()` |
| `models.py` | Pydantic models for transcript, candidates, timeline, creator config; validation with readable errors | `Timeline`, `Clip`, … |
| `probe.py` | `ffprobe` → duration, size, fps, audio present | `probe()` |
| `audio.py` | Extract wav, split into chunks, compute loudness spikes (numpy RMS over 0.5 s windows, peaks above median + k·MAD) | `extract()`, `chunks()`, `loudness_spikes()` |
| `transcribe.py` | Two backends behind one function; chunk stitching with offsets; hallucination filter. Writes the raw transcript | `transcribe(audio, cfg) -> Transcript` |
| `words.py` | Load transcript words for a clip with `dictionary` + `word_fixes` applied (used by pick, report, captions) | `clip_words()` |
| `pick.py` | Build compact prompt (`prompts/pick.md` + `[hh:mm:ss] text` lines + `(LOUD)` markers), one Gemini call with JSON-schema output, validate, snap to word boundaries, drop overlaps, rank, write timeline | `pick()` |
| `edit.py` | Cut list for a clip (silence + two-tier fillers by `content` type + keep + extra_cuts), padding, and the **time re-map** source→output | `cut_list()`, `keep_ranges()`, `remap()` |
| `captions.py` | Group words into 1–3 word cards; ASS file with active-word highlight; style from config | `write_ass()` |
| `render.py` | Build the FFmpeg filtergraph per layout; pick encoder (QSV probe, x264 fallback); run with cwd = clips dir | `render_clip()` |
| `report.py` | `review.md` (per clip: hook, reason, transcript with cut words ~~struck~~ and their times) and `titles.md` | `write_review()`, `write_titles()` |

The heavy logic worth testing lives in `edit.py`, `captions.py`, `timecode.py`, `models.py`, and the filtergraph string builder in `render.py`. All are pure functions, testable without FFmpeg or network.

## 3. Data formats

Times: **in files you edit** (`timeline.json`), human strings `HH:MM:SS.s` (floats are also accepted). **In generated files** (`transcript.json`, etc.), float seconds. All times are absolute positions in the source video.

### 3.1 `transcript.json` (generated)

```json
{
  "backend": "groq:whisper-large-v3",
  "language": "en",
  "duration": 3612.4,
  "segments": [
    {"start": 754.20, "end": 760.90, "text": "Bro, I did not expect that at all", "no_speech_prob": 0.02}
  ],
  "words": [
    {"start": 754.20, "end": 754.52, "word": "Bro,"},
    {"start": 754.52, "end": 754.70, "word": "I"}
  ]
}
```

### 3.2 `candidates.json` (raw LLM reply, kept for debugging and prompt tuning)

The LLM is asked for exactly this shape (enforced via Gemini structured output):

```json
{
  "clips": [
    {
      "start": "00:12:34",
      "end": "00:13:20",
      "hook": "He did NOT expect the car to explode",
      "reason": "Sudden loud reaction + clear payoff in under 45s",
      "titles": ["...", "...", "..."],
      "score": 8
    }
  ]
}
```

### 3.3 `timeline.json` (the edit decision list, which you edit)

```json
{
  "schema_version": 1,
  "source": "C:/Videos/raw.mp4",
  "creator": "juan",
  "default_layout": "stacked",
  "clips": [
    {
      "id": "c03",
      "enabled": true,
      "start": "00:12:34.2",
      "end": "00:13:20.0",
      "layout": null,
      "content": null,
      "hook": "He did NOT expect the car to explode",
      "reason": "Sudden loud reaction + clear payoff in under 45s",
      "titles": ["...", "...", "..."],
      "score": 8,
      "keep": ["00:12:40.10"],
      "extra_cuts": [["00:13:02.0", "00:13:04.5"]],
      "word_fixes": {"00:12:50.32": "Lucia"}
    }
  ]
}
```

| Field | Meaning |
|---|---|
| `id` | Stable clip id; output file name `clips/<id>.mp4` |
| `enabled` | Rendered only if `true`. Top-N by score start enabled |
| `start` / `end` | Source range before cuts. Must be inside video, `end > start` |
| `layout` | `null` = use `default_layout`; else `stacked` / `split` / `center` / `blurfit` |
| `content` | `null` = creator's `content`; else `talk` / `stream` (picks the cut rules) |
| `hook`, `reason`, `titles`, `score` | From the LLM, editable; go to `titles.md` |
| `keep` | Start times of auto-cuts to cancel (copied from `review.md`) |
| `extra_cuts` | Manual `[start, end]` ranges to remove |
| `word_fixes` | Caption text replacement, keyed by the word's start time |

Validation (pydantic) runs on every load. Errors name the clip id and field. Nothing renders if any enabled clip is invalid. Length outside 20–60 s is a warning for hand edits, not an error.

### 3.4 `creators/<slug>.toml` (per creator config)

```toml
name = "Juan Plays"
default_layout = "stacked"
content = "stream"           # "talk" | "stream": picks the cut rules
clip_count = 8               # how many candidates start enabled
audio_track = 0              # track to transcribe (point at the mic track if the recording has one)
render_audio_track = 0       # track kept in the clips

[transcribe]
backend = "groq"             # "groq" | "local"
language = "en"
vocabulary = "Juan, GTA VI, Vice City, Lucia, Jason"

[dictionary]                 # applied to all transcripts for this creator
"Vice Siti" = "Vice City"

[layout.stacked]             # source-pixel boxes: [x, y, width, height]; each is cover-scaled into its panel
top_ratio = 0.33
top    = [1520, 40, 360, 270]     # facecam
bottom = [240, 0, 1440, 1080]     # gameplay

[layout.split]
top    = [100, 140, 800, 800]
bottom = [1020, 140, 800, 800]

[layout.center]
box = [656, 0, 608, 1080]

[cuts]                       # optional; overrides the content-type defaults (talk: 0.5 s, stream: 1.5 s)
# silence_min = 1.5
pad = 0.08

[captions]
font = "Montserrat ExtraBold"
size = 80
color = "#FFFFFF"
highlight = "#FFE500"
outline = 6
max_words = 3
y = 0.62                     # vertical position as a fraction of height
```

LLM/transcription provider and model names live in a top-level `config.toml` (shared by all creators). API keys live in `.env` (gitignored).

## 4. Job folder and step caching

```
jobs/juan-raw/
├── job.json            source path, creator, probe info
├── audio.wav
├── chunks/             000.mp3, 001.mp3 … (Groq upload size)
├── loudness.json
├── transcript.json
├── candidates.json
├── timeline.json       ← edit this
├── timeline.2026-12-20T14-03.bak.json   (only on --force pick)
├── review.md           ← read this
├── titles.md           ← deliver this
├── clips/
│   ├── c01.mp4
│   └── c01.ass
└── log.txt             step timings, API request count, rate-limit waits
```

- A step is skipped when its output file exists. `--force transcribe|pick|render` re-runs it.
- `--force pick` backs up `timeline.json` first. It's the only step that writes a file you edit.
- `render` always re-runs for the clips requested (`--clip c03`, or all enabled clips).
- Commands: `clipper run <video> --creator <slug>`, `clipper render <job> [--clip ID] [--draft]`, `clipper pick <job> [--force]`, `clipper frame <video> --at HH:MM:SS`.

## 5. Render details (where the bugs will be)

Per clip, one FFmpeg process:

1. `-ss <start - 1s>` input seek (fast), then trim exactly in the filtergraph.
2. Kept ranges → `trim`/`atrim` + `setpts`/`asetpts` per range → `concat`. Each join gets a ~15 ms audio fade to avoid clicks.
3. Layout (panels have fixed heights; each crop box is scaled to cover its panel, then center-cropped):
   - `stacked` / `split`: `split` → two `crop` + `scale` → `vstack`.
   - `center`: `crop` + `scale`.
   - `blurfit`: `split` → (scale to cover + `boxblur`) and (scale to fit) → `overlay`.
4. `subtitles=c03.ass:fontsdir=fonts` with **cwd set to the clips folder** (avoids escaping `C:` in paths).
5. Encode: `h264_qsv` if a one-second probe encode works at startup, else `libx264 -preset veryfast -crf 20`. AAC 160k. fps = min(source, 60).

The time re-map (`edit.remap`) turns a source timestamp into an output timestamp by subtracting the total length of cuts before it. Words inside a cut are dropped from captions. That one function is shared by captions and the review file, and gets the most tests.

## 6. Tech choices

| Choice | Why |
|---|---|
| **Python 3.12** in a venv | Matches your skills. 3.12 rather than 3.13 because ML libraries (faster-whisper/ctranslate2) support it best |
| **uv** for setup (`uv sync`) | Free, fast, lockfile → reliable "one command setup" for recruiters |
| **FFmpeg (Gyan.dev build, `winget install Gyan.FFmpeg`)** | Includes libass (captions) and QuickSync. Called via `subprocess`, no wrapper library |
| **ASS subtitles** | libass draws styled, per-word highlighted text in the same FFmpeg pass. Far faster than drawing frames in Python |
| **groq** SDK | Free Whisper large-v3 with word timestamps |
| **google-genai** SDK | Gemini free tier, structured JSON output, large context |
| **faster-whisper** (optional extra) | Offline fallback, runs on CPU in int8 within 8 GB RAM |
| **pydantic** | One set of models for LLM output schema, validation of hand-edited JSON, and clear error messages |
| **numpy** | Loudness spikes from the wav |
| **argparse, tomllib, json, subprocess** (stdlib) | No CLI framework or config library needed |
| **pytest** + GitHub Actions | Tests for pure logic run in CI without FFmpeg/network; free for public repos |
| Bundled **OFL font** (e.g. Montserrat) | Same look on any machine; supports accents in names |

Deliberately not used: MoviePy (slow, RAM-heavy), WhisperX/pyannote (heavy, GPU-oriented), OpenCV (not needed until face tracking), LangChain (one API call doesn't need a framework).

## 7. Folder structure

```
clipper/
├── README.md               demo GIF, setup, usage, architecture diagram, WER result
├── SPEC.md
├── ARCHITECTURE.md
├── ROADMAP.md
├── pyproject.toml          deps; [project.optional-dependencies] local = ["faster-whisper"]
├── uv.lock
├── config.toml             providers + model names
├── .env.example            GROQ_API_KEY=, GEMINI_API_KEY=
├── .gitignore              .env, jobs/, *.mp4
├── clipper/
│   ├── __main__.py
│   ├── cli.py
│   ├── config.py
│   ├── timecode.py
│   ├── models.py
│   ├── probe.py
│   ├── audio.py
│   ├── transcribe.py
│   ├── words.py
│   ├── pick.py
│   ├── edit.py
│   ├── captions.py
│   ├── render.py
│   └── report.py
├── prompts/
│   └── pick.md
├── creators/
│   └── example.toml
├── fonts/
│   └── Montserrat-ExtraBold.ttf  (+ OFL license)
├── tests/
│   ├── test_timecode.py
│   ├── test_edit.py        cuts, fillers, remap
│   ├── test_captions.py
│   ├── test_models.py      timeline validation errors
│   ├── test_pick.py        snapping/overlap with a recorded LLM reply
│   └── test_render_graph.py  filtergraph strings per layout
├── samples/                tiny CC clip for CI/demo (few seconds)
└── jobs/                   gitignored
```

## 8. Left to the builder

- Exact loudness spike threshold and minimum spacing between markers.
- ASS styling details (fade-in of cards, outline vs box background).
- Retry/backoff timing for rate limits.
- Exact prompt wording in `prompts/pick.md` (iterated in M5).
- Whether chunk boundaries overlap slightly and how duplicate words are removed during stitching.
