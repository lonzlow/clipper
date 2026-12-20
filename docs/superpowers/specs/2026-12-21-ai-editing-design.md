# Clipper AI Editing: Design (AI edit pass, auto crop, tighten)

**Status:** approved by you on 2026-12-21 ("Add all three"; crop: "fixed per clip").

## Intent

You want AI to do more of the editing, not just pick clips. The three additions below put AI where it does better than rules: catching speech mistakes, fixing caption words, choosing emphasis, finding faces, and tightening a clip on request. Silence cutting and rendering stay as code, because measured timings and FFmpeg do those exactly.

The original core rule still holds: **the AI never touches video.** Every AI decision lands in `timeline.json` as data, shows up in `review.md`, and can be undone.

## Goals

1. **AI edit pass:** one extra Gemini call per video. For every enabled clip it returns:
   - cuts for false starts, repeated words, and rambling, each with a reason;
   - caption word fixes (misheard names, gamertags, slang);
   - emphasis words, which the captions draw slightly larger.
2. **Auto crop:** local face detection on your laptop (free, offline) places the crop for each clip.
3. **Tighten this clip:** on request, one Gemini call proposes a tighter start, end and extra cuts for one clip. You accept or reject it.

## Non-goals

- AI-measured silence. Word timings already give exact gaps.
- AI rendering, AI-generated footage, or AI effects. FFmpeg renders.
- Sending video frames to Gemini.
- Smooth camera following that moves during a clip (unless you choose it below).
- Active-speaker detection (knowing which of two people is talking).

## Constraints

- Still ₱0: Gemini and Groq free tiers, and a local face detector.
- **AI calls per video: 2** (pick + edit pass), plus 1 per "tighten" click.
- Runs on your laptop: i5-1135G7, 8 GB RAM, no usable GPU for this.
- A failed or rate-limited AI edit pass never blocks a run. The clips render without AI edits and the log says so.

## Approaches

- **Per-clip AI calls** (one call for each clip's edits). Simplest prompts, but 8–10 calls per video burns the free quota. Rejected.
- **Fold edits into the pick call.** One call total, but the model would have to pick clips and edit them in the same answer, over the whole 2-hour transcript. Quality drops and the answer gets long and fragile. Rejected.
- **One batched edit call after picking (chosen).** The model sees only the chosen clips' words, which is short and focused, and returns all edits in one answer.

For face detection: **MediaPipe** (model bundled with the package, no separate download) is my pick, with **OpenCV's bundled face detector** as a fallback if MediaPipe doesn't install on Python 3.12. The plan's first crop task checks this.

## Design

### 1. AI edit pass (`clipper/aiedit.py`)

- Runs automatically in `clipper run`, right after picking. Also `clipper edit <job>` on its own, and `--force edit` to redo it.
- Input: each enabled clip's words, as `[index] time word` lines. Output: JSON checked against a schema, the same way picks are.
- Result is cached in `edits.json` in the job folder, then merged into `timeline.json`.
- New clip fields in `timeline.json` (all optional, so old timelines still load):
  - `ai_cuts`: list of `{start, end, reason}`, where reason is `false_start`, `repeat` or `ramble`;
  - `emphasis`: list of word start times;
  - caption fixes go into the existing `word_fixes`.
- Safety checks before anything is saved:
  - cuts are snapped to word boundaries and must sit inside the clip;
  - AI cuts may remove at most **20%** of a clip; extra cuts beyond that are dropped and logged;
  - the existing 10-second minimum length still applies;
  - a word fix must replace a word that exists at that time.
- In the cut list, priority is: manual > AI > filler > silence. Adding a cut's start time to `keep` undoes an AI cut, the same as other cuts.
- `review.md` lists AI cuts with their reason, and words with fixes.
- Re-running the pass does not overwrite clips you've already edited by hand: a clip is skipped if its `ai_cuts`, `emphasis` or `word_fixes` were changed since the last pass. (Tracked by a hash in `edits.json`.)

### 2. Captions with emphasis (`clipper/captions.py`)

- Emphasised words render at **115% size** (new caption setting `emphasis_scale`, default 1.15). Colour rules stay as they are in the creator file.

### 3. Auto crop (`clipper/autocrop.py`)

- For each clip, FFmpeg pulls small frames (about 1 per second, 320 px wide) from the clip's range. The face detector runs on each frame.
- Results are cached in `faces.json` in the job folder.
- **Center layout:** if the creator file has no fixed `center.box`, the crop box is placed from the detected face (see open question for how).
- **Two faces far apart** (typical two-person podcast): the clip switches to the `split` layout automatically, with one box per face.
- **Stacked layout (streams):** the facecam box is placed around the detected face. The gameplay box stays as configured.
- **No face found:** fall back to the configured box, or a plain center crop. Logged, never an error.
- Manual boxes in the creator file always win over automatic ones.
- New creator setting: `auto_crop = true` (default on).

### 4. Tighten (`clipper/tighten.py`)

- CLI: `clipper tighten <job> --clip c03` prints the proposal (new start/end, extra cuts, one-line reason). Add `--apply` to save it, with a backup first.
- Web UI (later): a "Tighten with AI" button on each clip card shows the proposal as a before/after, with Accept and Dismiss. Accept saves and re-renders that clip.
- Same safety checks as the edit pass. The proposal must stay within 20–60 seconds.

## Build order

1. AI edit pass, with captions emphasis.
2. Tighten (reuses the edit pass's prompt and call code).
3. Auto crop.
4. Web UI (backend API, then the React frontend), per the web UI design doc.

## Crop behaviour (decided: fixed per clip)

**How should the crop follow the face?** You chose fixed per clip.
- **Fixed per clip (my pick):** one crop position per clip, placed where the face is most of the time. Stable, simple, renders at normal speed. If someone leans far out of frame, they're partly cut off.
- **Smooth follow:** the crop pans gently to keep the face centred throughout the clip. Looks more professional when people move a lot, but renders slower, and it can look jittery if the detector flickers.

## Acceptance (done when)

- A run makes exactly 2 Gemini calls (pick + edit), checked in tests with the AI mocked.
- AI cuts, word fixes and emphasis appear in `timeline.json` and `review.md`, and putting a cut's start in `keep` restores it.
- An AI answer that would cut more than 20% of a clip is trimmed to the limit, never applied in full.
- A failed edit pass still produces rendered clips, with a warning in the log.
- On a test video with a face off-centre, the auto crop centres the face (within 10% of frame width).
- On a test video with two faces far apart, the clip renders in split layout.
- `clipper tighten --apply` changes only that clip and makes a backup.
