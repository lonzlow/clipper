# Clipper — Roadmap

Each milestone is 1–3 days of focused work and ends with something you can run or see. Order is chosen so the risky parts (transcription accuracy on noisy streams, FFmpeg rendering) are proven before the parts that depend on them.

## Phase 1 — Auto-clipper MVP

### M0 · Setup (1 day)
- Check the current free-tier limits and data terms in the Groq and Gemini consoles; update SPEC risk 6 if they changed.
- Install FFmpeg (`winget install Gyan.FFmpeg`), uv, Python 3.12. Create free Groq and Gemini API keys (no card).
- Repo skeleton (ARCHITECTURE §7), `.gitignore`, `.env.example`, `pyproject.toml`.
- `timecode.py` + tests. GitHub Actions running pytest.
- Collect 3 legal sample videos (gaming stream w/ facecam, 2-person podcast, single face-cam), plus a 5-min hand-corrected English transcript excerpt for measuring accuracy.
- **Done when:** `uv sync && uv run pytest` passes locally and in CI.

### M1 · Transcription + accuracy check (2 days)
- `probe.py`, `audio.py` (extract, chunk), `transcribe.py` with Groq backend, word timestamps, chunk stitching, hallucination filter, dictionary.
- Accuracy check on the 5-min excerpt: with vs without vocabulary prompt, mixed vs mic-only track (if available), large-v3 vs large-v3-turbo. Compute word error rate (small script).
- **Done when:** `transcript.json` exists for all 3 samples; WER per setting recorded in a notes file; default settings chosen. **Decision gate:** if WER is far above 15%, first try `whisper-large-v3-turbo`, the vocabulary prompt and the mic-only track. If it's still bad, continue anyway and treat captions as needing manual fixes (`word_fixes` + dictionary), and record the result honestly in the README. Don't stall the project on it.

### M2 · First render from a hand-written timeline (2 days)
- `models.py` (timeline + creator config), `render.py` with `center` layout only, encoder probe (QSV → x264).
- Write a `timeline.json` by hand, render one clip, no captions, no cuts.
- Measure render time per clip on the laptop.
- **Done when:** `clipper render <job> --clip c01` produces a correct 1080×1920 MP4; time recorded.

### M3 · Captions (2–3 days)
- `captions.py`: 1–3 word cards, active-word highlight, style from creator config, bundled font. Burn in via `subtitles=` with cwd trick.
- Check vocabulary names/game terms render with correct spelling.
- **Done when:** a rendered clip has synced word-by-word captions; `test_captions.py` passes.

### M4 · Layout presets (2 days)
- `stacked`, `split`, `blurfit` filtergraphs; per-clip layout override; `clipper frame` helper.
- `test_render_graph.py` for each layout's filter string.
- **Done when:** each sample renders with the layout that fits it.

### M5 · Clip picking (2–3 days)
- `loudness_spikes()`, compact prompt builder, `prompts/pick.md`, one Gemini call with structured output, validation, snap to words, overlap removal, ranking, top-N enabled.
- Writes `candidates.json`, `timeline.json`, `titles.md`. Logs request count.
- Iterate the prompt on all 3 samples until most picks are ones you'd actually post.
- **Done when:** `clipper run` goes from raw video to rendered clips (no cuts yet); you'd post at least 5 of the picks per sample.

### M6 · Silence and filler cuts (2–3 days)
- `edit.py`: silence gaps, two-tier filler list, padding, `keep`, `extra_cuts`, re-map; captions use re-mapped times; short audio fades at joins.
- `review.md` with struck-through cut words and their times.
- Heavy unit tests on `remap()` and filler rules (including "I like it" keeping "like").
- **Done when:** clips are tighter, no audible clicks, no caption appears over cut audio, no meaningful word cut in the samples.

### M7 · Review loop polish (1–2 days)
- Step caching + `--force`, timeline backup on `--force pick`, validation errors naming clip + field, `--draft`, `log.txt` with timings and rate-limit waits.
- **Done when:** acceptance criteria 5, 6, 7 pass (re-render offline, edits safe, clear errors).

### M8 · Local fallback (1 day)
- faster-whisper backend (`small.en`, int8, CPU) as optional extra; auto-fallback on Groq rate limit if enabled.
- **Done when:** a full run works with Wi-Fi off after the LLM step has been cached.

### M9 · Portfolio polish (2 days)
- README: what it does, demo video/GIF (CC footage), architecture diagram, setup, usage, WER result, design decisions ("LLM outputs JSON, FFmpeg renders").
- Fresh-clone test on Windows, tiny sample in `samples/` for a demo run.
- **Done when:** all SPEC §8 acceptance criteria pass.

**Rough total:** 17–24 working days. M1 and M5 are the most likely to run over, because the bake-off and prompt tuning have no fixed end. Timebox them.

### Later ideas (not MVP)
- Face tracking for `center` (OpenCV/MediaPipe), speaker-aware switching in `split`.
- Paid providers for client work (config switch) + per-video cost in `log.txt`.
- Hook text overlay at clip start, emoji/zoom effects.
- Long VOD support (pre-split by hour).

## Phase 2 — Client portal (outline only)

Goal: clients see job status, review drafts, comment at exact timestamps, approve, and pay. Kept at ₱0 for the portfolio version.

| Part | Free-plan choice | Note |
|---|---|---|
| Web app | Next.js on **Vercel Hobby** | Fine for a non-commercial demo. Commercial use needs Vercel Pro (~$20/mo) or another host |
| Auth + DB | **Supabase free** (Postgres, auth, row-level security) | Tables: clients, jobs, drafts (versions), comments (`at_seconds`), approvals, payments |
| Video files | **Supabase Storage free (1 GB, 50 MB/file)** for rendered drafts only | Raw footage (GBs) does **not** go through the portal: clients share a Google Drive link. R2 needs a card on file to enable |
| Payments | **PayMongo test mode** (GCash flow demo) | Real payments later; PayMongo takes a per-transaction fee |
| Link to clipper | `clipper publish <job>` uploads enabled clips as a new draft version | Comments → timeline edits stays manual at first |

Phase 2 milestones (to be specced after Phase 1 ships):
1. Auth + clients/jobs tables + job status page.
2. Draft upload from CLI (`clipper publish`) + versioned draft viewer.
3. Timestamp-pinned comments on the video player.
4. Approve version → mark job delivered.
5. PayMongo test-mode checkout (GCash) + payment status webhook.
