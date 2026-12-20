# Clipper

Turns one long English video (podcast, stream, vlog) into 5–10 vertical clips with word-by-word captions, plus suggested titles and hooks.

It's a free, local-first pipeline: free-tier AI for transcription and clip picking, FFmpeg for rendering, and a plain JSON timeline you edit by hand before re-rendering.

## How it works

```mermaid
flowchart LR
    V[raw video] --> A[audio + loudness spikes]
    A --> T[transcript<br/>Groq Whisper, local fallback]
    T --> P[clip picks<br/>one Gemini call]
    P --> J[(timeline.json<br/>you edit this)]
    J --> R[FFmpeg render<br/>cuts + 9:16 layout + ASS captions]
    R --> C[clips/*.mp4]
    P --> REV[review.md / titles.md]
```

**Key design decision:** the LLM never touches video. It returns data (clip ranges, hooks, titles), and FFmpeg renders from a JSON timeline. Changing one clip's start or end re-renders only that clip, with no API calls and no network.

Each pipeline step writes its output into a job folder. Re-running a command skips the steps that already finished, so a timeline edit never repeats a transcription or an LLM call.

## Setup (Windows)

```powershell
winget install Gyan.FFmpeg
```

Install [uv](https://docs.astral.sh/uv/), then from the project folder:

```powershell
uv sync
Copy-Item .env.example .env
```

Add `GROQ_API_KEY` and `GEMINI_API_KEY` to `.env`. Both free tiers work without a credit card. Then create a creator file:

```powershell
Copy-Item creators\example.toml creators\mycreator.toml
```

## Usage

```powershell
uv run clipper frame path\to\video.mp4 --at 00:10:00    # save a frame to read crop boxes
uv run clipper run path\to\video.mp4 --creator mycreator  # full pipeline
uv run clipper run "https://drive.google.com/file/d/<id>/view" --creator mycreator  # Drive link
```

A Drive link must be shared as "Anyone with the link". YouTube links are refused.

Then open `jobs\<job>\review.md` to read each clip's transcript, cuts and hook. Edit `jobs\<job>\timeline.json` (start, end, enabled, `keep`, `extra_cuts`, `word_fixes`) and re-render just the clip you changed:

```powershell
uv run clipper render jobs\<job> --clip c03
```

## Design choices

- **Presets instead of face tracking.** Each creator's crop boxes are set once in a TOML file. This suits gaming streams (facecam + gameplay) and two-person podcasts, where center-cropping fails.
- **Two cut strengths.** Talk content cuts silences over 0.5 s and filler words. Gameplay only cuts dead air over 1.5 s, so action doesn't jump. Mostly-silent clips keep their silence.
- **Filler words are cut only when they're clearly fillers.** "uh" and "um" are always cut. "like" and "so" are cut only when they stand alone, because they're often real words.
- **Safe re-runs.** `timeline.json` is never overwritten silently. Re-picking clips makes a timestamped backup first.

## Tests

```powershell
uv run pytest
```

The suite has unit tests for the cut rules, time re-mapping, caption timing, and FFmpeg filter graphs. It also has end-to-end scenarios that run the real `clipper` commands and FFmpeg on generated video. Only the two AI API calls are replaced with fixed answers. A GitHub Actions workflow (`.github/workflows/ci.yml`) runs the same suite once the repo is on GitHub.

## Status

- Verified: full pipeline on generated video (transcription and LLM mocked), including re-renders, caching, failure messages and a rendered 1080×1920 H.264/AAC clip.
- Not yet measured: transcription accuracy on real creator audio, render time on the target laptop, and live API runs. Results will go in `notes/accuracy.md`.

## Limitations

- English only.
- No face tracking. Layouts depend on crop boxes set per creator.
- Free-tier rate limits. Very long streams may need splitting, or a fallback to local transcription (slower).
- Whisper often drops filler words from the transcript, so filler removal is best-effort.
- Local transcription needs the optional extra: `uv sync --extra local`.
- Captions use the font named in the creator file; the bundled font isn't included yet.
