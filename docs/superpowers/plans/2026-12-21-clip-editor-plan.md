# Clip editor and Videos page: implementation plan

> **For agentic workers:** Execution is native (one session, tasks in order). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a Videos page (finished clips, open in the laptop's player, folder, download) and a clip editor (preview on top, captions/details panel, timeline with trim, cut and caption edits, carousel) on top of the existing clipper web app.

**Architecture:** Backend adds pure, tested modules for cut bands (`edit.py`), the per-clip view (`view.py`), the video library (`library.py`), preview copies (`preview.py`), and Windows open (`opener.py`), wired into `api.py`. The page plays a small preview copy, skips cuts in playback, and redraws captions from `/view`. FFmpeg still renders the final clips. The page keeps all edit rules in `web/src/editState.ts`, which is pure and unit-tested.

**Tech Stack:** Python 3.11+, FastAPI, pydantic v2, FFmpeg, pytest. React 19, Vite, TypeScript, vitest.

**Spec:** `docs/superpowers/specs/2026-12-21-clip-editor-design.md`

## Global Constraints

- Black and grey only, no accent colour, dark only, desktop only (spec, from the 2026-12-20 doc).
- Every backend route except `/health` needs the bearer token (existing `auth` dependency).
- No commits or pushes in this run. The user's rule: commit only when asked.
- Keys and tokens never printed. The `.env` is not read into chat.

## Decisions made while planning (the spec's "calls" stay as approved; these are mine)

1. **Preview has no burned captions.** The page draws captions live from `/view`, so caption edits show at once and need no new preview. Burned captions still come from the final render only. The spec's "close copy" approach is replaced by this. Caption accuracy in the final MP4 is unchanged.
2. **Preview size is 540×960** (the renderer's draft size, real layout and crop), not 480p. Clips are vertical. Encoder: the draft settings (libx264 ultrafast, crf 28).
3. **Crop boxes are not returned by `/view`.** The page doesn't need them; the preview already shows the real crop.
4. **Splits live only in page state** (per clip, not saved), as the spec says. A "section" is the stretch between clip start, splits, and clip end.
5. **Restore works on raw cut parts**, returned by `/view` as `parts` with a `ref`. Silence/filler refs add to `keep`; AI refs remove an `ai_cuts` entry; manual refs remove an `extra_cuts` entry.
6. **Thumbnails** are one frame at 1 s of the rendered MP4, 270 px wide, cached in `jobs/<slug>/thumbs/`.
7. **Preview copies are made** for enabled clips when a pipeline run finishes (web runs only), and on first open otherwise.

---

## Part A: Backend

### Task A1: Raw cut parts (`clipper/edit.py`)

**Files:**
- Modify: `clipper/edit.py` (add `raw_cuts`, make `cut_list` use it)
- Test: `tests/test_edit.py`

**Interfaces:**
- Produces: `raw_cuts(words: list[Word], start: float, end: float, content: Content, silence_min: float | None = None, keep: list[float] = (), pad: float = 0.08, min_remaining: float = MIN_REMAINING, ai_cuts: list[tuple[float, float, str]] = ()) -> list[Cut]` — unmerged, unclamped silence + filler + AI cuts after the keep filter and the mostly-silent fallback, sorted by start.
- `cut_list` keeps its exact signature and output.

- [ ] **Step 1: Write the failing test** in `tests/test_edit.py`:

```python
def test_raw_cuts_keeps_parts_unmerged_and_cut_list_matches():
    from clipper.edit import cut_list, raw_cuts
    words = [Word(start=0, end=1, word="hi"), Word(start=4, end=5, word="there")]
    raw = raw_cuts(words, 0, 10, "talk", ai_cuts=[(3.0, 4.2, "repeat")])
    # The clip is mostly silent (1.96 s left of 10 s), so the mostly-silent fallback drops silence.
    assert [(round(c.start, 2), c.kind) for c in raw] == [(3.0, "ai")]
    merged = cut_list(words, 0, 10, "talk", ai_cuts=[(3.0, 4.2, "repeat")])
    assert all(c.end > c.start for c in merged)
    assert merged == sorted(merged, key=lambda c: c.start)
```

The expected parts are exact: the fallback keeps only the AI cut at 3.0 s. Run the test against the implementation and confirm it matches.

- [ ] **Step 2: Run the test to verify it fails.** `uv run pytest tests/test_edit.py::test_raw_cuts_keeps_parts_unmerged_and_cut_list_matches -q` → FAIL, "cannot import name raw_cuts".
- [ ] **Step 3: Implement.** Move the body of `cut_list` up to the fallback into `raw_cuts`. It returns `sorted(silence + fillers + ai)` after the fallback, where the fallback drops silence. Keep the remaining-length check on the merged list. `cut_list` then does `merged = _merge(raw_cuts(...) + manual)`, clamps, drops empties, and sorts, exactly as it does now.
- [ ] **Step 4: Run the whole edit test file.** `uv run pytest tests/test_edit.py -q` → all PASS (existing tests prove the refactor is unchanged).

### Task A2: Hidden words do not caption (`clipper/captions.py`)

**Files:**
- Modify: `clipper/captions.py` (`write_ass`)
- Test: `tests/test_captions.py`

- [ ] **Step 1: Failing test:**

```python
def test_hidden_words_are_not_written(tmp_path):
    from clipper.captions import write_ass
    from clipper.models import CaptionCfg, Word
    words = [Word(start=0, end=0.4, word="keep"), Word(start=0.4, end=0.8, word=""),
             Word(start=0.8, end=1.2, word="this")]
    out = tmp_path / "a.ass"
    write_ass(words, CaptionCfg(), out)
    text = out.read_text(encoding="utf-8")
    assert "keep" in text and "this" in text
    assert "{\\c" not in "".join(l for l in text.splitlines() if "Dialogue" in l and l.split(",")[-1].strip() == "")
    assert sum(1 for l in text.splitlines() if l.startswith("Dialogue")) == 2
```

- [ ] **Step 2: Run, expect FAIL** (three Dialogue lines today).
- [ ] **Step 3: Implement.** First line of `write_ass`: `words = [w for w in words if w.word.strip()]`.
- [ ] **Step 4: Run** `uv run pytest tests/test_captions.py -q` → PASS.

### Task A3: Stale check (`clipper/clipstate.py`, `clipper/render.py`)

**Files:**
- Create: `clipper/clipstate.py`
- Modify: `clipper/render.py` (write the snapshot after a non-draft render)
- Test: `tests/test_clipstate.py`

**Interfaces:**
- Produces: `fingerprint(clip: Clip) -> str`; `write_snapshot(job: Job, clip: Clip) -> None` writes `clips/<id>.json` as `{"fingerprint": ...}`; `is_stale(job: Job, clip: Clip) -> bool | None` (None when no snapshot exists).
- `FIELDS = ("start", "end", "layout", "content", "keep", "extra_cuts", "word_fixes", "ai_cuts", "emphasis")`. `fingerprint` hashes `clip.model_dump(mode="json", include=set(FIELDS))` with `sort_keys=True`, sha256 hex.

- [ ] **Step 1: Failing tests** (`tests/test_clipstate.py`):
  - `fingerprint` ignores `enabled`, `hook`, `titles`, `score`, and changes when `end` changes.
  - `is_stale` returns `None` with no snapshot; after `write_snapshot`, `False`; after changing `end` on the clip object, `True`.
- [ ] **Step 2: Run, FAIL** (module missing).
- [ ] **Step 3: Implement** the three functions. In `render_clip`, after `res.returncode` check, add: `if not draft: write_snapshot(job, clip)`.
- [ ] **Step 4: Run** `uv run pytest tests/test_clipstate.py -q` → PASS.

### Task A4: Clip view (`clipper/view.py`)

**Files:**
- Create: `clipper/view.py`
- Test: `tests/test_view.py`

**Interfaces:**
- Consumes: `raw_cuts`, `cut_list`, `keep_ranges` (A1); `clip_words` and `apply_word_fixes` (`clipper/words.py`).
- Produces: `clip_view(job: Job, clip: Clip, creator: CreatorConfig, transcript: Transcript) -> dict` returning, in seconds (floats rounded to 3 places):
  - `words`: `[{start, end, text, original, cut, hidden}]`. `text` is after word fixes; `original` is after the dictionary only; `cut` is true if the word's midpoint is in a cut band; `hidden` is `text == ""`.
  - `cuts`: merged bands `[{start, end, kind, text, parts: [{kind, start, end, ref}]}]`. `ref` is `{"type": "keep", "value": s}` for silence/filler, `{"type": "ai", "start": s, "end": e}` for AI, `{"type": "manual", "start": s, "end": e}` for `extra_cuts`. A part belongs to the band whose `start <= part.start < end`.
  - `final_length`: total kept seconds.

- [ ] **Step 1: Failing test** with a hand-built `Transcript` (words "a" at 0–0.4, "um" at 2–2.3, "b" at 2.4–2.8, end 5; a clip 0–5; `CreatorConfig(name="t")`), asserting: the "um" word is `cut` and `hidden` False; a `word_fixes` entry `{2.4: ""}` makes "b" hidden; `cuts` has one filler band with a part of `ref.type == "keep"`; `final_length` equals `5 - sum(band lengths)` within 0.01. Use `make_job` from `factories`.
- [ ] **Step 2: FAIL.**
- [ ] **Step 3: Implement** using `clip_words(transcript, clip.start, clip.end, creator.dictionary, {})` for `original`, `apply_word_fixes` for `text`, `cut_list(..., ai_cuts=..., extra_cuts=clip.extra_cuts)` for bands, and `raw_cuts` plus manual `Cut`s for parts.
- [ ] **Step 4: PASS.**

### Task A5: Video library (`clipper/library.py`)

**Files:**
- Create: `clipper/library.py`
- Test: `tests/test_library.py`

**Interfaces:**
- Consumes: `load_job`, `load_timeline`, `load_creator`, `load_transcript`, `clip_view`, `is_stale`.
- Produces: `list_videos(root: Path) -> list[dict]` with `{job, clip, source, title, length, size, rendered_at, stale}`; `title` is `titles[0]`, else `hook`, else the clip id; `stale` is `bool | None`; sorted newest render first (by mtime). Jobs with no timeline or unreadable JSON are skipped.
- `thumb_path(job: Job, clip_id: str) -> Path` returns `jobs/<slug>/thumbs/<id>.jpg`. `make_thumb(job: Job, clip_id: str) -> Path` runs `ffmpeg -ss 1 -i clips/<id>.mp4 -frames:v 1 -vf scale=270:-2 -y <out>`, returns the path, and raises `RuntimeError` if the mp4 is missing or FFmpeg fails. Cache: if the thumb exists and is newer than the mp4, return it.

- [ ] **Step 1: Failing tests:** `list_videos` on a tmp root with one job (`write_job`), one rendered clip, asserts the entry's `title`, `stale is None` (no snapshot), `length` ≈ clip length. `make_thumb` test marked `@pytest.mark.ffmpeg` writes a jpg from `lavfi_video`.
- [ ] **Step 2: FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: PASS** (ffmpeg tests run when FFmpeg is on PATH).

### Task A6: Preview copies and waveform (`clipper/preview.py`)

**Files:**
- Create: `clipper/preview.py`
- Test: `tests/test_preview.py`

**Interfaces:**
- Consumes: `_layout_for_clip` and `build_filter`, `pick_encoder`, `check_boxes` from `render.py`; `Job`, `Timeline`, `Clip`, `CreatorConfig`.
- Produces:
  - `PAD = 15.0`; `preview_window(clip_start: float, clip_end: float, duration: float) -> tuple[float, float]` returns `(max(0, s - PAD), min(duration, e + PAD))`.
  - `waveform_peaks(audio: Path, start: float, end: float, bins: int = 1600) -> list[float]` reads the WAV with the stdlib `wave` module (16-bit, first channel), returns per-bin max abs / 32768 rounded to 3 places; returns `[]` if the file is missing or not 16-bit.
  - `make_preview(job: Job, timeline: Timeline, clip: Clip, creator: CreatorConfig, root: Path) -> Path` writes `previews/<id>.mp4` (540×960 draft, real layout, audio) and `previews/<id>.json` = `{"clip_start", "clip_end", "start", "end", "peaks"}`. Seek is `max(0, start - 1)`; the filter range is `(start - seek, end - seek)`; no subtitles.
  - `preview_meta(job: Job, clip_id: str) -> dict | None`.

- [ ] **Step 1: Failing tests:** `preview_window` edge cases (start 3 → 0; end at duration → duration); `waveform_peaks` on a WAV written with the `wave` module (two bins of known amplitudes → `[0.5, 0.25]`-style values, asserted exactly); `make_preview` marked ffmpeg: produces the mp4 and json with `clip_start`, `start <= clip_start`.
- [ ] **Step 2: FAIL.**
- [ ] **Step 3: Implement.** `make_preview` writes to a temp name then `os.replace`.
- [ ] **Step 4: PASS.**

### Task A7: Open on the laptop (`clipper/opener.py`)

**Files:**
- Create: `clipper/opener.py`
- Test: `tests/test_opener.py`

**Interfaces:**
- Produces: `class NotSupported(RuntimeError)`; `open_clip(path: Path, target: Literal["player", "folder"]) -> None`. On non-Windows raises `NotSupported("opening files works only on the Windows laptop running clipper serve")`. Player: `os.startfile(path)`. Folder: `subprocess.Popen(["explorer.exe", f"/select,{path}"])` (no shell).

- [ ] **Step 1: Failing test** monkeypatching `os.name` to `"posix"` → `NotSupported`; monkeypatching `os.name = "nt"` and `os.startfile` with a recorder → the path is recorded for `player`; `subprocess.Popen` recorder for `folder` with the exact argv list.
- [ ] **Step 2: FAIL.** **Step 3: Implement.** **Step 4: PASS.**

### Task A8: Worker kinds and new routes (`clipper/api.py`)

**Files:**
- Modify: `clipper/api.py`
- Test: `tests/test_api.py` (add tests; existing ones must still pass)

**Interfaces:**
- `Worker.submit(fn, job=None, kind="pipeline") -> str`; runs record `kind`. `Worker.job_status(slug)` considers only `kind == "pipeline"`.
- Module-level in `create_app`: `previews = Worker()`; `run_status` looks in `worker.runs` then `previews.runs`.
- `put_timeline` keeps blocking only on an active pipeline run (via `job_status`). Renders no longer block saves.
- Routes:
  - `GET /videos` → `list_videos(root)`.
  - `POST /jobs/{slug}/clips/{id}/open` body `{"target": "player"|"folder"}` → `{"ok": true}`; 404 if the mp4 is missing; 501 on `NotSupported`; 400 for a bad target.
  - `GET /jobs/{slug}/clips/{id}/thumb.jpg` → `image/jpeg` from `make_thumb`; 404 if no mp4.
  - `POST /jobs/{slug}/clips/{id}/view` body: a clip object. 400 if the body id differs from the URL id or the clip is invalid (`ValueError` text in detail). Returns `clip_view`.
  - `POST /jobs/{slug}/clips/{id}/preview` → 202 `{"id": rid}`; queued on `previews` with `kind="preview"`; 404 if the clip is not in the saved timeline. The job runs `make_preview` from the saved timeline.
  - `GET /jobs/{slug}/clips/{id}/preview.json` → JSON; 404 if absent.
  - `GET /jobs/{slug}/clips/{id}/preview.mp4` → range body, `video/mp4`; 404 if absent.
- After a pipeline run finishes, enqueue a preview for each enabled clip on `previews` (`kind="preview"`).

- [ ] **Step 1: Failing API tests** (use the existing `client` fixture; monkeypatch `api_mod.make_thumb`, `api_mod.make_preview`, `api_mod.open_clip`):
  - `/videos` lists `c01` with the right `title`.
  - `open` with `target: "player"` calls `open_clip` with the mp4 path; `"bogus"` → 400; a missing clip → 404; `NotSupported` → 501.
  - `view` with the saved clip returns `words` and `final_length`; a mismatched id → 400.
  - `preview` returns an id; poll `/runs/{rid}` to `done`; `preview.json` 404 before and 200 after the fake writes it.
  - A pending render run does not block `PUT /timeline` (monkeypatch `render_one` to sleep, then save → 200).
- [ ] **Step 2: FAIL.**
- [ ] **Step 3: Implement** the routes and worker changes. `_range_body` is reused for `preview.mp4`.
- [ ] **Step 4: Run the whole API test file** → PASS.

### Task A9: Full backend verification

- [ ] **Step 1:** `uv run pytest -q` → all pass. Previously 114 tests passed; record the new count.
- [ ] **Step 2:** `uv run ruff check clipper tests` if ruff is configured; otherwise skip and say so.

---

## Part B: Web app

### Task B1: Pure edit logic (`web/src/editState.ts`) and time helpers

**Files:**
- Create: `web/src/editState.ts`, `web/src/editState.test.ts`
- Modify: `web/src/types.ts` (add `View`, `ViewWord`, `ViewCut`, `ViewPart`, `Preview`, `Video`, `Ref`)

**Interfaces (all pure, all in seconds):**
- `type Ref = {type: "keep"; value: number} | {type: "ai"; start: number; end: number} | {type: "manual"; start: number; end: number}`
- `deleteSection(clip: Clip, from: number, to: number): Clip` → adds `[from, to]` to `extra_cuts`, clamped to the clip range, as `timecode` strings; no change if `to - from < 0.05`.
- `restoreParts(clip: Clip, parts: ViewPart[]): Clip` → for each part's `ref`: `keep` adds `value` (formatted, deduped within 0.02); `ai` removes the `ai_cuts` entry whose start and end are within 0.02; `manual` removes the `extra_cuts` entry within 0.02.
- `setWordText(clip: Clip, wordStart: number, original: string, text: string): Clip` → if `text === original` delete the key, else set it. `hideWord` = `setWordText(..., "")`.
- `toggleEmphasis(clip, wordStart): Clip`.
- `trimStart(clip, t, previewStart): Clip` and `trimEnd(clip, t, previewEnd): Clip`: clamp to preview window and to a minimum length of 1 s.
- `snapToWord(t: number, words: ViewWord[], edge: "start" | "end", radius = 0.3): number`.
- `sectionsFrom(clip: Clip, splits: number[]): {start, end}[]`: boundaries are `[clip.start, ...sorted splits in range, clip.end]`.
- `bandAt(cuts: ViewCut[], t: number): ViewCut | null`.
- `nextKept(cuts, t, clipEnd): number | null`: if `t` is in a band, the band's end; else `t`.
- `timeToX(t, from, to, width)` and `xToTime(x, from, to, width)` linear.
- `History`: `{past: Clip[]; future: Clip[]}` with `push(h, clip)`, `undo(h, current): {h, clip}`, `redo(h, current)`.
- `carouselIndex(i, delta, count)`: wraps.

- [ ] **Step 1: Write failing vitest tests** covering each function above with exact values. Example:

```ts
import { describe, expect, it } from "vitest";
import { deleteSection, restoreParts, snapToWord, timeToX, xToTime, carouselIndex } from "./editState";
// base clip: start 10, end 40, no cuts
it("deleteSection adds a manual cut and clamps to the clip", () => {
  const c = deleteSection(base, 5, 15);
  expect(c.extra_cuts).toEqual([["00:00:10.00", "00:00:15.00"]]);
});
it("carouselIndex wraps both ways", () => {
  expect(carouselIndex(0, -1, 3)).toBe(2);
  expect(carouselIndex(2, 1, 3)).toBe(0);
});
```

Write the rest the same way before implementing.

- [ ] **Step 2: Run** `cd web && npx vitest run src/editState.test.ts` → FAIL.
- [ ] **Step 3: Implement `editState.ts`** using `formatTime`/`parseTime` from `time.ts` for timeline strings.
- [ ] **Step 4: PASS.**

### Task B2: API client (`web/src/api.ts`)

**Files:** Modify `web/src/api.ts`.

- [ ] Add: `videos()`, `openClip(slug, id, target)`, `thumbUrl(slug, id)` (authed blob → object URL), `view(slug, id, clip)` (POST body clip), `preparePreview(slug, id)` → `{id}`, `previewMeta(slug, id)` → `Preview | null` (404 → null), `previewUrl(slug, id)` (authed blob), `downloadClip(slug, id)` (authed blob, returns Blob).
- [ ] `request` already attaches the token; new functions use it. `ApiError.status` is available for 404/501 checks.
- [ ] Verify with `npx tsc -b` at the end of B5.

### Task B3: App shell and Videos page

**Files:** Modify `web/src/App.tsx`; create `web/src/Videos.tsx`.

- [ ] App keeps `?job=` and adds `?view=videos`. Topbar: Clipper (home), Jobs, Videos, Connection. Shell state: `{view: "jobs"} | {view: "videos"} | {view: "job", slug}`, mirrored to the URL.
- [ ] `Videos.tsx`: fetch `api.videos()`; empty state text: "Finished clips appear here. Start with a job on the Jobs page."; each card: thumbnail (`thumbUrl`, revoked on unmount), `title`, `source` and `length` (`m:ss`), size in MB, "Edited since render" when `stale === true`. Buttons: **Play** (plays the mp4 in a `<video>` in a panel above the grid, via `clipUrl`), **Open video**, **Show in folder**, **Download**. Open and folder show the server's message on error (501 → "Opening files works only on the Windows laptop running clipper serve."). Download creates `<job>-<clip>.mp4`.
- [ ] Tests: `Videos.test.tsx` with testing-library: stubs `api.videos` and renders the title, the stale label, and the empty state.

### Task B4: Editor (player, stage, carousel, timeline, panels)

**Files:** Create `web/src/Editor.tsx`, `web/src/Timeline.tsx`, `web/src/SidePanel.tsx`; delete `web/src/JobView.tsx` and `web/src/ClipCard.tsx` (the old grid goes away in this task); modify `web/src/styles.css`.

**Behaviour:**
- Load: job detail (poll 3 s while running, as today), saved timeline, the current clip's `view` (re-fetched 150 ms after each draft change), `previewMeta` (if missing or its `clip_start`/`clip_end` differ from the saved clip, call `preparePreview` and poll the run, then reload meta).
- **Stage:** centre card is the 9:16 `<video>` (preview blob). Neighbours (prev, next) are turned-away thumbnails from `thumbUrl` (or a "not rendered" label). Arrow buttons, a click on a neighbour, and PageUp/PageDown all turn it. Wrap-around via `carouselIndex`. The current clip is switched by the carousel only (no clip-card grid). CSS transition: 280 ms transform and opacity, `prefers-reduced-motion` → opacity only.
- **Playback:** the `<video>` time maps to source time as `previewStart + currentTime`. On `timeupdate`, if `bandAt` is not null, seek to the band's end (converted to preview time); stop at clip end. Space toggles play. The caption list highlights the word where source time is in `[start, end)`.
- **Timeline (bottom, full width):** a `<canvas>` waveform from `peaks` for the preview window, the clip range with handles (drag, snap on release via `snapToWord`), hatched cut bands (labelled by kind, a tooltip shows the text), a playhead. Click seeks. Selection: click on a cut → selected cut, click on a kept section → selected section. Delete key: a section → `deleteSection`; a cut → `restoreParts`. Buttons: **Split** (S), **Restore**, **Undo**, **Redo** (Ctrl+Z / Ctrl+Y). Splits are page state only.
- **Length:** final length from `view.final_length`; a warning text if outside 20–60 s, the Render button stays enabled.
- **Header:** Back (Jobs), job title, status pill, **Save changes** (enabled when dirty), **Render clip** (saves first if dirty, then `api.render`, waits, reloads the preview meta and the thumb). Render shows progress text; editing stays enabled while a render runs. A running pipeline locks editing and shows the log, as today.
- **Unsaved edits:** Back and tab close ask first (`beforeunload` plus a confirm on Back).
- **Keyboard:** Space, S, Delete, Ctrl+Z, Ctrl+Y, PageUp/PageDown. Handles are focusable; arrow keys move 0.1 s.

**Side panel:** two tabs.
- **Captions:** the transcript as flowing text from `view.words`. Cut words are struck through; hidden words are faded. Click a word → popover with a text input (edit), **Emphasise** toggle, **Hide word** / **Show word**, **Done**. Save changes writes `word_fixes` and `emphasis`.
- **Details:** an **Include in output** checkbox (`clip.enabled`), hook, reason with score ("7 of 10"), titles with **Copy** buttons, **Tighten with AI** (calls `api.tighten`; shows the proposal with **Accept** (applies start, end and `ai_cuts`) and **Dismiss**).

- [ ] Tests: `Editor.test.tsx` renders a stub editor with a fake view: the caption word count, a cut word struck, the length text, and that Save is disabled when clean.
- [ ] `npx tsc -b && npx vite build` passes.

### Task B5: Web verification

- [ ] `cd web && npx vitest run` → all pass.
- [ ] `cd web && npx tsc -b && npx vite build` → passes.
- [ ] Run the backend locally with `CLIPPER_WEB_ORIGIN=http://localhost:5173` in the environment for this run only (a second server on port 8001 so the laptop's Vercel server is not touched), start `vite` on 5173, open the page with localStorage set to `http://127.0.0.1:8001` and the token, and check on `demo-test`: Videos shows the 4 clips; Open is blocked in the browser (no Windows open in the test) — check it shows the error or the success message path only via the API test; editor loads; trimming changes `final_length`; Save enables; Render clip renders; no console errors.

### Task B6: Hand-off

- [ ] Summarise what is verified and what is not (open in player is only tested with a stub; the final MP4 caption fixes were not visually checked in this run unless done).
- [ ] Stop the throwaway mockup server (port 4180) that this session started.
- [ ] Restart the `clipper serve` on port 8000 so the Vercel page gets the new API; the cloudflared tunnel keeps running.

---

## Self-review (writing-plans step 5)

1. **Spec coverage:** Videos page (A5, A7, A8, B3); open/folder/download (A7, B3); editor layout (B4); trim, split, delete, restore, undo (B1, B4); captions edit/emphasise/hide (A2, B1, B4); Details and Tighten (B4); preview copies and waveform (A6, A8, B4); stale label (A3, A5, B3); saving during render (A8); keyboard (B4); security limits on open (A7, A8). Done-when criteria 1–8 are tested in A/B tasks or in B5 checks; criterion 3 (rendered length within 0.1 s of editor length) is checked in B5 by rendering one edited clip and comparing `ffprobe` duration with `view.final_length`.
2. **Type consistency:** `raw_cuts`, `cut_list`, `clip_view`, `list_videos`, `make_preview`, `open_clip`, `Worker.submit(kind=...)` names match across tasks.
3. **Placeholders:** the one `or True` line in A1 step 1 is an instruction to replace it with the exact pair before running; that is resolved in the step.
4. **Proportion:** the plan is shorter than the spec plus the design it implements.
