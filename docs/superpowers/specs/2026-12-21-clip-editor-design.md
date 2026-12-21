# Clip editor and Videos page: design

Status: approved (2026-12-21). Date: 2026-12-21.
Extends [2026-12-20-web-ui-design.md](2026-12-20-web-ui-design.md). It replaces that doc's "no cut or caption editing in the browser" non-goal and its clip-card grid. Everything else there still applies: black and grey only, no accent colour, dark only, desktop only, React.

## Why

After the first real run, two things got in the way:

- Finished videos were hard to get. They sit in `jobs/<job>/clips/` and the page offered no way there.
- Clip cards don't feel like editing. You type times, re-render, wait, and only then see the result.

Success: you open a job, fix a clip by watching and dragging, render once, and have the file in hand without looking for a folder.

## What you asked for

- A separate page for saved videos, with a button that opens the video on the laptop in a video player.
- A video-editor layout: preview on top, settings at the side and bottom.
- Editing in the bottom panel: **trim, cut and captions**.
- A carousel you can rotate from one video to the next.

## Not included

Music, extra text, transitions, several tracks, stickers, crop dragging, phone layout, editing two clips at once, deleting videos from the page.

## Approaches for live preview

Today's preview is the finished MP4, so an edit is invisible until it re-renders (16 to 37 s per clip on the test video).

| Approach | Good | Bad |
|---|---|---|
| **A. Small preview copy, played in the browser (picked)** | Edits show instantly. FFmpeg stays the only renderer. | Tiny hitch at cuts in the preview only. Captions are a close copy, not identical. |
| B. Quick draft render after each edit | Preview matches the final | Many seconds per edit. Doesn't feel like editing. |
| C. In-browser video engine | Exact playback, room for effects | A second renderer that can disagree with FFmpeg. Large dependency. |

Measured on `test.mp4`: an 88 s preview copy at 480p is 7 MB and takes 13 to 21 s to make. The cut calculation takes 1 to 6 ms. So previews must be made ahead of time, and cuts can be recalculated on every edit.

## Screens

A clickable mockup with real footage was reviewed with this doc. It is throwaway and is not in the repo.

### Navigation

Top bar: Clipper, **Jobs**, **Videos**, Connection. Jobs keeps today's new-job form and job list. Opening a job opens the editor. The URL keeps the job and the clip, so a refresh returns to the same place.

### Editor

Fills the window with no page scroll. Three areas:

1. **Stage (top left).** The carousel. The current clip is upright in the centre and its neighbours are turned away at the sides. It wraps around. Arrow buttons, clicking a neighbour, and Page Up / Page Down all turn it. Clips that are off are marked "off".
2. **Side panel (right).** Two tabs:
   - **Captions:** the transcript as flowing text. The spoken word is highlighted during playback. Cut words are struck through. Clicking a word jumps to it and opens a small box: change the text, emphasise it, or hide it.
   - **Details:** include on/off, hook, why the AI picked it with its score, titles with copy buttons, Tighten with AI.
3. **Timeline (bottom, full width).** Waveform with 15 s of extra footage each side, and drag handles for start and end. Kept sections are solid; cuts are hatched and labelled Silence, Filler, AI cut or Your cut.

| Action | How |
|---|---|
| Play / pause | Button or Space |
| Trim | Drag a handle. It snaps to the nearest word edge. Arrow keys move a focused handle 0.1 s. |
| Split | Button or S, at the playhead |
| Delete a section | Select it, then Delete |
| Restore a cut | Select the hatched part, then Restore or Delete. Works for every kind of cut. |
| Undo / redo | Buttons, Ctrl+Z, Ctrl+Y. Per clip, until the page closes. |
| Save / Render | Save writes the timeline. Render saves first, then renders this clip. |

The final length after cuts is always shown. A clip outside 20 to 60 s shows a warning but can still be rendered.

### Videos

Every finished clip from all jobs, newest first: thumbnail, first title, source, length. Clicking the thumbnail plays it in the page. Buttons:

- **Open video:** opens the MP4 in the laptop's default player.
- **Show in folder:** opens the clips folder with the file selected.
- **Download:** saves it from the browser, so it works on any device.

If the clip was edited after its last render, the card says "Edited since render", so an old version isn't posted by mistake.

### States

- **Preview not ready:** show the thumbnail and "Preparing preview". Captions, details and the timeline still work.
- **Job running:** show the log as today, with editing locked.
- **Render running:** the button shows progress text. You can move to other clips and keep editing.
- **Backend unreachable:** a message with a Retry button. Unsaved edits stay on screen.
- **Unsaved edits:** leaving the job or closing the tab asks first.
- **No videos yet:** say that finished clips appear here, with a link to Jobs.

### Motion

- Carousel turn: 280 ms, transform and opacity only, can be interrupted. Instant when done by keyboard.
- Word box: 150 ms, grows from the word. Buttons: 140 ms press.
- Nothing on the timeline animates. It follows the pointer exactly.
- With reduced motion on, the carousel fades instead of turning.

## Backend

All routes need the token, and job and clip ids are checked as they are today.

| Method | Path | Purpose |
|---|---|---|
| GET | `/videos` | All finished clips: job, source, clip id, title, length, size, render time, `stale` |
| POST | `/jobs/{slug}/clips/{id}/open` | Body `{"target": "player" \| "folder"}`. Opens it on the laptop. |
| GET | `/jobs/{slug}/clips/{id}/thumb.jpg` | One cropped frame, cached |
| POST | `/jobs/{slug}/clips/{id}/view` | Body: the unsaved clip. Returns words, cuts, caption cards, crop boxes and final length. Saves nothing. |
| POST | `/jobs/{slug}/clips/{id}/preview` | Makes the preview copy if missing. Returns a run id. |
| GET | `/jobs/{slug}/clips/{id}/preview.json` | Source range of the preview, plus waveform values |
| GET | `/jobs/{slug}/clips/{id}/preview.mp4` | The preview copy |

- **Cut rules stay in Python.** The page sends the clip to `/view` after each edit and draws the answer. Dragging moves the handle locally and asks once, on release.
- **Restoring needs the original cuts.** The renderer merges cuts that touch. `/view` returns each merged cut with its unmerged, unclamped `parts`. Restore undoes every part: silence and filler starts go into `keep`, AI cuts leave `ai_cuts`, your cuts leave `extra_cuts`.
- **No new timeline fields.** Trim uses `start`/`end`, delete uses `extra_cuts`, word edits use `word_fixes`, emphasis uses `emphasis`. Splits exist only in the page.
- **Hidden words** are saved as an empty `word_fixes` value. The caption writer must skip empty words, which it doesn't do yet.
- **Preview copies:** 480p, a keyframe every 15 frames, clip range plus 15 s each side, in `jobs/<job>/previews/`. Enabled clips are prepared at the end of a run, after all renders. Others are made when first opened. They run one at a time on their own thread, so a long job doesn't block them.
- **Trimming past the 15 s margin:** the handle stops there. After saving, the next preview is centred on the new range.
- **Stale check:** each render also writes the clip's settings to `clips/<id>.json`. `stale` compares that with the timeline. Videos made before this change have no such file and show no label.
- **Saving during a render:** today any activity on a job blocks saving. Only a full pipeline run should block it.

## Security

`/open` starts a program on the laptop, so it takes only a checked job and clip id, never a path, and runs without a shell. It opens only an existing MP4 inside that job's `clips` folder. On anything but Windows it returns 501. Someone with your token could pop up windows on your laptop, but could not choose what opens.

## Known differences between preview and final

- Preview caption edges and line widths are approximate.
- If you change a clip's range, the renderer looks for faces again, so the crop can shift slightly.

## Build order

Each step works on its own.

1. **Videos page:** `/videos`, `/open`, thumbnails, stale label. Solves getting the file.
2. **Editor backend:** `/view`, preview copies, waveform, hidden words, saving during a render.
3. **Editor page:** stage, timeline, captions, details. The old card grid is removed here.

## Done when

1. From Videos, one click plays a finished clip in the laptop's player, and another shows it in its folder.
2. Trim, split, delete, restore and undo change playback at once, with no render.
3. After any of those edits, the rendered file's length matches the length shown in the editor within 0.1 s.
4. A corrected, an emphasised and a hidden word each come out right in the rendered captions.
5. Restoring a cut made of touching silence, filler and AI cuts brings back all of it.
6. An edited but unrendered clip is marked in Videos.
7. `/open` rejects unknown jobs, bad ids and missing files.
8. Every action works by keyboard, and all text meets 4.5:1 contrast.

## Calls I made (check these)

1. The carousel rotates through the **clips of one job**. The job list stays a list.
2. Captions are edited in the **side panel**, not on the timeline. At normal zoom a word is about 9 pixels wide there.
3. **Open video** and **Show in folder** act on the laptop running `clipper serve`, whichever device you click from. Download covers other devices.
4. The **score, reason and hook** move to the Details tab.
5. Clips outside **20 to 60 s** warn instead of blocking Render.
6. The preview copy is per clip, not per video as I first suggested. It is far smaller to send through the tunnel.
