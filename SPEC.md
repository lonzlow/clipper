# Clipper — Phase 1 Spec (Auto-clipper MVP)

Status: draft for approval · 2026-12-18

## 1. Why this exists

Two goals, equal weight:

1. **A tool for a freelance clipping service** aimed at **English-speaking** creators (podcasters, streamers, GTA VI / gaming streams), Filipino or international. It turns one long video into ready-to-post vertical clips quickly enough that a solo clipper can serve several clients.
2. **A portfolio project.** A recruiter should be able to see the idea in 30 seconds (README + demo video) and see engineering quality in 5 minutes: clean pipeline, tests, a clear data format, one-command setup.

Hard constraint: **₱0 to build and run.** Every dependency is free or open source. The paid services we'd move to later are a config change, not a rewrite.

## 2. Users

- **Operator (me):** runs the CLI on a Windows laptop, reviews clips, adjusts them by editing a JSON file, re-renders, delivers MP4s to the client.
- **Client (creator):** never touches Phase 1. Receives MP4s plus a titles/hooks file.

Target laptop (the minimum this must work on): i5-1135G7, 8 GB RAM, Intel Iris Xe + GeForce MX330 (2 GB VRAM, no NVENC), Windows 11.

## 3. Goals (Phase 1 MVP)

- Input: one local video file (MP4 / MKV / MOV), 30–120 min, 16:9.
- Output: 5–10 vertical **1080×1920** MP4 clips (H.264 + AAC) with burned-in word-by-word captions, plus `titles.md` (title ideas, hook, reason for each clip).
- Works for the three content types we target: **gaming streams with a facecam, two-person podcasts, single-face-cam talk**.
- **English speech only.** Transcribed with `language=en` and captioned as spoken.
- Removes silences and English fillers without cutting real words (§6.3).
- Fast review loop: edit one clip's start/end, re-render **only that clip**, with no API calls.
- One LLM call per video for clip selection. Transcript text only, never video frames.

## 4. Non-goals (Phase 1)

- No GUI and no web review page. The CLI and a JSON file are the interface.
- No face or speaker tracking. Fixed layout presets with crop boxes set per creator (§6.4). Face tracking is a later idea.
- Input is a local file or a Google Drive link to a file shared as "Anyone with the link". YouTube, Twitch and other links are refused (downloading them breaks their terms).
- No auto-posting to TikTok, Reels or Shorts.
- No speaker diarization, B-roll, zooms, emojis, sound effects or music.
- No batch queue or parallel jobs. One video at a time.
- Inputs over 2 h: allowed, but neither tuned nor guaranteed within free-tier limits.
- No languages besides English. Tagalog/Taglish videos are out of scope (they'd transcribe poorly with `language=en`).

## 5. Anti-goals (would make it a failure even if it "works")

- **Overwriting my hand edits.** Re-running any step must never silently replace an edited `timeline.json`.
- **Shipping wrong captions with no chance to catch them.** Every word that will be burned in must be visible in `review.md` before rendering.
- **Cutting real words.** A filler cut that eats meaning (e.g. "I *like* that car") is worse than leaving a filler in.
- **Any required paid service or credit card.**
- **A render that needs more RAM than the laptop has** (no loading full videos into Python memory).

## 6. Pipeline (what happens, in order)

Every step writes its output into the job folder. A step whose output already exists is skipped unless forced (see ARCHITECTURE §4).

### 6.1 Transcribe
- Extract mono 16 kHz audio with FFmpeg. Which audio track to transcribe is set per creator (`audio_track`, default: the first track). OBS recordings with a separate mic track should point it at the mic for much better accuracy. Rendered clips keep the full mixed audio (`render_audio_track`, default: the first track).
- **Default backend: Groq Whisper large-v3 (free tier)** with word-level timestamps. The audio is split into ~10-minute chunks to stay under the free tier's 25 MB file limit, then stitched back together with time offsets.
- A per-creator **vocabulary prompt** (names, slang, game terms) is sent to Whisper to improve spelling.
- **Fallback backend: local faster-whisper** (`small.en`, int8, CPU; English-only models are faster and more accurate than the multilingual ones), chosen in config or used automatically when Groq's limits are hit. Slower and less accurate, but offline and free.
- Segments that look like Whisper hallucinations (high no-speech probability or repeated text, common over game music or silence) are dropped.

### 6.2 Pick clips (one LLM call)
- Before the call, compute **loudness spikes** locally from the audio (shouting, laughing, hype moments) and mark them in the transcript as `(LOUD)`. This helps the LLM find moments that are funny or exciting but have few words.
- **Default LLM: Google Gemini Flash (free tier, current model name set in config).** It's chosen because its free tier accepts a full 2-hour transcript (~40k tokens) in one call. Groq's free tier caps tokens per minute too low for that.
- The LLM returns **10–15 candidates**, more than needed, each with start, end, hook line, reason, 3 title ideas (English, matching the creator's tone) and a 1–10 score.
- **Failure handling:** "one call" means one *successful* call. Transport errors (rate limit, server error, invalid JSON) are retried up to 3 times with backoff, and every attempt is logged. If fewer valid clips survive than `clip_count`, the job continues with what it has and prints a warning. It only fails if zero clips survive.
- The output is validated: 20–60 s long, inside the video, no overlaps, start/end snapped to word boundaries. The top 8 (configurable) are `enabled`, and the rest stay in the timeline disabled so I can switch them on.

### 6.3 Cut silences and fillers (inside each clip)
- Computed **at render time** from the transcript plus the clip's start/end, so changing start/end just works.
- Rules come from the **content type** (`content = "talk" | "stream"` in the creator config, overridable per clip), not from the layout. An explicit `[cuts]` value in the creator config overrides the content-type default:
  - Podcast / talk: cut gaps > 0.5 s (configurable) and fillers.
  - Stream / gameplay: cut only dead air > 1.5 s, and only fillers that are clearly fillers. Cutting gameplay causes visible jumps.
- Fillers are split into two lists:
  - **Always cut:** `uh, um, uhm, ah, eh, er, hmm`.
  - **Cut only when isolated** (a pause before or after it, or repeated like "like, like"): `like, so, basically, you know, I mean, actually, right`. These are often real words ("I like it", "so good", "you know him?").
- Every cut is listed with its timestamp in `review.md`. I can undo one by adding its time to the clip's `keep` list, or add my own cuts with `extra_cuts`.
- Known limit: Whisper often leaves fillers out of the transcript entirely, so filler removal is best-effort (see Risks).

### 6.4 Reframe to vertical (layout presets)
Crop boxes are set once per creator in `creators/<slug>.toml`. One layout per clip, overridable per clip. Panels have fixed heights (`stacked`: top panel = `top_ratio`, default 0.33. `split`: 0.5/0.5). Each crop box is scaled to **cover** its panel and center-cropped, so pick boxes roughly the panel's shape to avoid losing edges.

| Preset | Use | Result |
|---|---|---|
| `stacked` | stream with facecam | facecam box on top (~1/3), gameplay box below (~2/3) |
| `split` | 2-person podcast wide shot | person A box on top half, person B box on bottom half |
| `center` | single face-cam | one crop box (default: centered) scaled to fill |
| `blurfit` | anything / fallback | full 16:9 frame centered over a blurred, zoomed copy of itself |

A helper (`clipper frame`) saves a still frame as PNG so I can read pixel coordinates in Paint.

### 6.5 Captions
- Default style, customisable per creator: bold sans-serif font (free OFL font bundled in the repo), white with a thick black outline, 1–3 words on screen, the spoken word highlighted yellow, lower-middle of the frame. In `stacked`, captions sit on the line between facecam and gameplay.
- Caption times are re-mapped to the cut timeline, so no caption appears during removed audio.
- Text fixes: a creator-level `dictionary` (common mis-hearings → correct spelling), and per-clip `word_fixes` keyed by word start time. Both are applied **when the transcript is read** (for the prompt, review and captions). `transcript.json` itself is never rewritten, so adding a dictionary entry needs no new API call and never shifts the timestamps that `keep` / `word_fixes` refer to.

### 6.6 Render
- One FFmpeg run per clip: seek → keep the non-cut ranges → layout → burn captions → encode.
- Encoder: Intel QuickSync (`h264_qsv`) if available, else `libx264 -preset veryfast`. Keep source fps up to 60 (gameplay stays smooth).
- `--draft` renders 540×960, ultrafast, for quick review.
- Outputs: `clips/c01.mp4 …`, `titles.md`, `review.md`.

## 7. User flow

```
1. clipper frame raw.mp4 --at 00:10:00          # first time per creator: grab a frame, read crop boxes
   (edit creators/juan.toml: layout boxes, vocabulary, caption style)
2. clipper run raw.mp4 --creator juan            # transcribe → pick → render all enabled clips
3. open jobs/juan-raw/review.md                  # read each clip's transcript, cuts, hook
4. watch jobs/juan-raw/clips/*.mp4
5. edit jobs/juan-raw/timeline.json              # move start/end, enable/disable, fix words, keep a cut
6. clipper render jobs/juan-raw --clip c03       # re-render one clip, no API calls
7. deliver clips/*.mp4 + titles.md
```

## 8. Acceptance criteria (Phase 1 is done when)

Tested on three sample videos I'm allowed to use (own footage / with permission / Creative Commons): one gaming stream with facecam, one 2-person podcast, one single-face-cam talk. Each 30–120 min.

1. **End to end:** `clipper run` on each sample produces ≥ 5 enabled clips, each 1080×1920, H.264/AAC, playable on a phone, with no manual steps besides setup.
2. **Cost:** zero money spent. Only free tiers and local tools.
3. **One LLM call:** the job log shows exactly one LLM request per `run`, and the request contains no images or video.
4. **Speed:** a 60-min video goes from `run` to all clips rendered in ≤ 60 min on the target laptop, not counting time spent waiting on free-tier rate limits (logged separately).
5. **Re-render:** after editing one clip's start/end, `clipper render --clip` finishes in ≤ 3 min for a 60 s clip, makes **no network calls** (works with Wi-Fi off), and leaves other clips untouched.
6. **Edits are safe:** re-running `clipper run` on an existing job never overwrites an edited `timeline.json` (it skips the step, or with `--force` writes a timestamped backup first).
7. **Bad edits fail clearly:** an invalid `timeline.json` (bad time, end before start, outside the video, unknown layout) stops before rendering, with a message naming the clip and field. The 20–60 s rule is enforced on LLM picks only. A hand-edited clip outside 20–60 s (measured on the source range, before cuts) renders with a warning, because it's your call.
8. **Transcription accuracy (measured):** on a 5-minute hand-corrected English podcast excerpt, word error rate ≤ 15% with the default backend. The result is written in the README either way.
9. **Captions:** on one clip per sample, checked by eye: words appear in sync, the highlight follows speech, nothing shows during cut parts, and names/game terms from the vocabulary are spelled right.
10. **Filler safety:** across the three samples, no clip has a cut that removes a meaningful word (checked from the cut list in `review.md`).
11. **Layouts:** `stacked`, `split`, `center` and `blurfit` each render correctly on a sample where they fit.
12. **Portfolio:** fresh clone → README setup → first run works on Windows. README includes a demo video/GIF and an architecture diagram, and tests pass in CI (GitHub Actions, free for public repos).

## 9. Risks and things that are easy to underestimate

| # | Risk | Why it bites | Mitigation |
|---|---|---|---|
| 1 | **Accuracy on noisy streams** | Game audio, music and crosstalk lower accuracy; names, slang and game terms (GTA VI places, gamertags) get misspelled; accented English can drop accuracy too. | Milestone M1 measures before building on it: compare with/without vocabulary prompt and mic-only track on real samples. Creator vocabulary + dictionary, and every word visible in `review.md` before rendering. |
| 2 | **Whisper drops fillers** | Whisper tends to "clean up" speech, so many "uh / um" never appear in the transcript and can't be cut by text. | Prompt with disfluent example text to encourage keeping fillers, and gap-based silence cutting catches the rest. Filler removal is best-effort, so set expectations accordingly. |
| 3 | **"like" / "so" are real words** | Blind removal changes meaning. | Two-tier filler list (§6.3) + cut list in `review.md` + `keep`. |
| 4 | **Hallucinations over game audio/music** | Whisper invents text over music or silence (e.g. "Thanks for watching!", repeated lines). | Drop segments with high no-speech probability or repeated text. Captions only come from kept words. |
| 5 | **Word timestamps are approximate (±0.1–0.3 s)** | Tight cuts clip syllables. | Pad every cut (~80 ms), plus short audio fades at each join to avoid clicks. |
| 6 | **Free tiers change or run out** | Groq free Whisper ≈ 2 h of audio per hour and 8 h per day, 25 MB per file (checked 2026-12; verify in console). Gemini free limits are low, change often, and model names get retired. **Gemini's free tier can use your data for training.** | Providers and model names live in config. Local faster-whisper fallback. Back off and retry on rate limits. **Before taking paid client work, switch the LLM to a paid no-training plan** (a few pesos per video). |
| 7 | **LLM picks dull or mistimed clips** | It only sees text, and LLMs get timestamps slightly wrong. | Loudness markers, 10–15 candidates for 8 slots, snapping to word boundaries, and human review. **Budget real time for prompt iteration.** It's the part that most affects clip quality. |
| 8 | **The hard part is FFmpeg, not AI** | Filtergraphs for layouts + many trim segments + caption time re-mapping are where bugs hide. **Windows paths inside FFmpeg's `subtitles=` filter (the `C:` colon) are notoriously painful to escape.** | Build render before the LLM (M2–M4). Run FFmpeg with the clip folder as working directory and a relative `.ass` filename. Unit-test the time re-mapping. |
| 9 | **Layouts change mid-stream** | Streamers switch scenes (just chatting ↔ gameplay) or move the facecam. | Per-clip `layout` override, and `blurfit` always works as a fallback. |
| 10 | **Render time and heat on the laptop** | 60 fps 1080×1920 + blur is heavy. Expect very roughly 30–90 s per clip (estimate, measured in M2). | QuickSync, `--draft` previews, never run local Whisper and rendering at the same time on 8 GB. |
| 11 | **Copyright** | Public demo clips of real creators' content can get taken down, and streams often contain copyrighted music. | Portfolio demo uses own or Creative Commons footage only. For client work, the client owns the content. |
| 12 | **Client audio privacy** | Groq and Gemini receive the audio and transcript. Free tiers may keep or use that data, and clients may not expect their unreleased footage to leave your laptop. | Fine for portfolio/CC samples. Before client work: read each provider's current data terms, move to plans that don't train on your data, and tell clients which services process their audio (or use local transcription for sensitive jobs). |
| 13 | **Long VODs** | Streams are often 3–8 h, which is beyond the free Whisper hourly and daily limits. | Out of MVP scope. Pre-trim, or accept waiting across hours. |

## 10. Decisions log

| Decision | Choice | Decided by |
|---|---|---|
| Goal | Freelance tool **and** portfolio | You |
| Budget | ₱0, free tiers + open source; paid later via config | You |
| Build approach | CLI pipeline, each step cached to disk, raw FFmpeg rendering (approach A) | You (from 3 options) |
| Review method | Edit `timeline.json` + re-render one clip by command | You |
| Target content | Gaming streams (incl. GTA VI), podcasts | You |
| Transcription | Groq Whisper large-v3 free, local faster-whisper fallback | Claude (you agreed) |
| LLM | Gemini Flash free tier (fits a full transcript in one call) | Claude |
| Reframing | Layout presets with per-creator crop boxes instead of center-crop + tracking | Claude (you agreed) |
| No-talk moments | Loudness spike markers in the prompt | Claude (you agreed) |
| Silence cutting | Per preset: aggressive for talk, gentle for gameplay | Claude (you agreed) |
| Input | Local files or Google Drive links (Drive only, your choice) | You |
| Language | English-speaking videos only (Taglish dropped) | You |
| Hooks/titles language | English, matching the creator's tone | Claude |
| LLM failure | Retry transport errors ≤3×; continue with fewer clips; fail only on zero | Claude |
| Cut rules | From `content` type (talk/stream), not layout | Claude |
| Clip length on hand edits | Warn, don't block | Claude |
| Audio tracks | Configurable per creator; default first track | Claude |
| Panel fit | Fixed panel heights, boxes cover-scaled | Claude |
| Dictionary | Applied when reading, never rewrites transcript | Claude |
| M1 gate if WER > 20% | Try turbo/other settings first, then continue with heavier manual fixes | Claude |
| Caption default style | White + black outline, yellow active word, 1–3 words | Claude (you had no reference) |
