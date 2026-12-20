# Clipper Web UI: Design (Vercel page + laptop backend)

**Status:** approved by you on 2026-12-21, with the UI choices below. No code written yet.

## UI choices (yours, 2026-12-21)

- Frontend in **React** (you want it more interactive). Replaces "plain HTML, no build step" below.
- **Dark theme only, black and grey. No accent colour.**
- Clip start/end edited with **time fields plus −0.5s / +0.5s nudge buttons**. No drag-to-trim bar yet.
- **Desktop only.** No phone layout.
- Look: modern, sleek, premium, minimalist, following the design-engineering rules (custom ease-out curves, press feedback, short animations, reduced motion respected, no animation on frequent updates like the log).

## Intent

You want to start jobs, watch them run, preview each clip, and fix a clip's start and end, from a web page you can open anywhere. The heavy work stays on your laptop, because that's the only machine that can run the pipeline for free. The page is hosted on Vercel and reaches the laptop through a tunnel.

## Goals

- Start a job from a Google Drive link.
- See job status and a live log while it runs.
- Read `review.md` for a job.
- Preview each rendered clip in the browser.
- Edit a clip's `start`, `end`, `enabled`, and `keep` (undo a cut) in the browser, then re-render just that clip.
- Work from any browser, with one shared token to protect the backend.

## Non-goals

- Uploading video through the browser. Drive links only from the web. Local file paths stay CLI-only.
- Multiple user accounts, sign-up, or per-client access.
- Editing silence and filler cuts, crop boxes, or captions in the browser. Those stay in JSON and creator files.
- Hosting the backend on Render or any other cloud host.
- Running more than one pipeline job at a time.
- A stable public URL (see Tunnel below).

## Approach (chosen by you)

- **Frontend:** a React app built to static files and hosted on Vercel. (Originally plain HTML; changed to React by you.)
- **Backend:** a small FastAPI app on your laptop, started with `uv run clipper serve`. It calls the existing pipeline functions and adds no new pipeline logic.
- **Tunnel:** Cloudflare Quick Tunnel (`cloudflared`), which gives a free HTTPS URL with no account. The URL changes each time the tunnel starts, so the page has a field for it.

## Architecture

```
Browser ──HTTPS──> Vercel (static page)
   │
   └──HTTPS + token──> Cloudflare Tunnel ──> laptop: clipper serve (FastAPI)
                                                  │
                                                  └── existing pipeline (jobs/, clips/, FFmpeg, Groq, Gemini)
```

The page never talks to Groq or Gemini and never sees the API keys. They stay in `.env` on your laptop.

## Backend API

All endpoints except `GET /health` require `Authorization: Bearer <CLIPPER_API_TOKEN>`. The token lives in `.env`. Requests with a missing or wrong token get `401`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness check. No token. Returns `{"ok": true}`. |
| POST | `/jobs` | Body: `{"drive_url": str, "creator": str}`. Starts a run and returns `{"id": str}`. Drive links only. |
| GET | `/jobs` | List jobs with id, title, status, and created time. |
| GET | `/jobs/{id}` | Status (`queued`, `running`, `done`, `failed`), current step, and the last 50 log lines. |
| GET | `/jobs/{id}/review` | `review.md` as text. |
| GET | `/jobs/{id}/timeline` | `timeline.json` as JSON. |
| PUT | `/jobs/{id}/timeline` | Replace `timeline.json`. Runs the same validation as `load_timeline`, and returns `400` with the existing error messages if it fails. Writes atomically and makes a backup first. |
| POST | `/jobs/{id}/clips/{clip_id}/render` | Re-render one clip. Returns `202` and runs in the background. |
| GET | `/jobs/{id}/clips/{clip_id}.mp4` | Stream the rendered clip, with range requests so the browser can seek. |

Jobs run one at a time, in a single background worker. A second `POST /jobs` while one is running is queued, not run in parallel. This protects your RAM and the free API limits.

## Frontend pages

Two views in one static page:

1. **Jobs list.** A form for a Drive link and creator name, and a table of jobs with status. Each row links to its job.
2. **Job view.** Status and log (refreshed every 3 seconds while running), the `review.md` text, and one card per clip:
   - video preview from the clip endpoint;
   - `start`, `end`, and `enabled` fields in the `HH:MM:SS.ss` format from the timeline;
   - the cut list, with a checkbox to restore a cut (adds its start to `keep`);
   - "Save" (PUT the timeline) and "Re-render this clip" buttons.

On first load, the page asks for the tunnel URL and the token. Both are stored in `localStorage` on your browser. Nothing is stored on Vercel.

## Data and files

- The backend uses the existing `jobs/` folder layout and does not change file formats.
- No database. The job list comes from the folders in `jobs/`, plus an in-memory list of the jobs running now. After a restart, a job that was running is shown as `failed` with the message "backend restarted".

## Calls I made (check these)

1. **Drive links only from the web.** Local paths would expose your laptop's files to anyone with the token.
2. **One token, not accounts.** It's a single bearer token in `.env`, enough for a portfolio demo and for you. It isn't a substitute for real login if clients use the portal later.
3. **CORS is limited to your Vercel domain** (set as `CLIPPER_WEB_ORIGIN` in `.env`). Other sites can't call the API from a browser.
4. **One job at a time.** Simplest and safest on an 8 GB laptop.
5. **Quick Tunnel for now.** Its URL changes on every start, so you paste the new one into the page. A named tunnel needs a domain and an account, which can come later.
6. ~~No Node or build tools on Vercel.~~ Replaced: React needs a build step, which Vercel runs on deploy.

## Risks

- **Token leak:** anyone with the URL and token can start jobs and spend your Groq and Gemini quota. Mitigations: long random token, HTTPS only (the tunnel gives that), a rotate step in the README, and the job queue limits runaway use.
- **Laptop sleep or Wi-Fi drops:** a running job stops, and the job is marked `failed` after a restart. Mitigation: turn off sleep while processing, and note this in the README.
- **Tunnel URL changes:** the page needs the new URL after every restart. Mitigation: the URL field is saved in `localStorage`, and the README shows how to start the tunnel.
- **Large responses:** the review and timeline are small, but a clip file can be large. Range requests cover this.

## Setup (what you'll do)

1. `winget install Cloudflare.cloudflared`
2. Add `CLIPPER_API_TOKEN=<long random string>` and `CLIPPER_WEB_ORIGIN=https://<your-app>.vercel.app` to `.env`.
3. `uv run clipper serve` in one terminal, and `cloudflared tunnel --url http://localhost:8000` in another.
4. Open the Vercel page, paste the tunnel URL and token.

## Acceptance (done when)

- From the Vercel page, a Drive link starts a job, the status moves from `queued` to `done`, and the log updates on screen.
- A clip plays in the browser.
- Changing a clip's `end` and clicking "Re-render this clip" produces a new `c03.mp4` with the change, and the other clips are untouched.
- A request without the token gets `401`.
- A request from a different origin is blocked by CORS.
- Tests: API tests with the pipeline mocked (auth, validation errors, queueing, restart handling), and one end-to-end test on generated video.
