"""Command line: clipper run | pick | render | frame."""
from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from pathlib import Path

from clipper import timecode
from clipper.audio import extract_audio
from clipper.config import load_app_config, load_creator, load_env
from clipper.aiedit import ai_edit
from clipper.pipeline import job_logger, load_transcript as _load_transcript, run_job
from clipper.fetch import download_drive, drive_file_id, is_url
from clipper.job import Job, atomic_write_text, backup_timeline, create_job, load_job
from clipper.models import Timeline, Transcript, TimelineError, check_timeline, load_timeline, save_timeline
from clipper.probe import grab_frame, probe
from clipper.render import RenderError, render_clip
from clipper.report import write_reports
from clipper.tighten import propose
from clipper.transcribe import RateLimitedError
from clipper.transcribe import transcribe as transcribe_step

STEPS = ("transcribe", "pick", "edit", "render")


def project_root() -> Path:
    root = Path.cwd()
    if not (root / "config.toml").exists():
        raise RuntimeError("run clipper from the project folder (the one containing config.toml)")
    return root


def job_logger(job: Job) -> logging.Logger:
    """Console plus a per-job log.txt. Handlers from a previous job are closed first."""
    log = logging.getLogger("clipper")
    log.setLevel(logging.INFO)
    log.propagate = False
    for h in list(log.handlers):
        log.removeHandler(h)
        h.close()
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(logging.Formatter("%(message)s"))
    file_handler = logging.FileHandler(job.log, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(console)
    log.addHandler(file_handler)
    return log


def _load_transcript(job: Job) -> Transcript:
    return Transcript.model_validate_json(job.transcript.read_text(encoding="utf-8"))


def _render_all(job: Job, tl: Timeline, creator, transcript: Transcript, root: Path,
                clips, draft: bool, log: logging.Logger) -> None:
    for clip in clips:
        started = time.time()
        out = render_clip(job, clip, tl, creator, transcript, root, draft=draft)
        log.info("rendered %s in %.0fs -> %s", clip.id, time.time() - started, out.name)


def cmd_run(args: argparse.Namespace) -> int:
    root = project_root()
    run_job(args.video, args.creator, root, force=set(args.force or []), draft=args.draft)
    return 0


def cmd_pick(args: argparse.Namespace) -> int:
    root = project_root()
    job = load_job(Path(args.job))
    creator = load_creator(job.creator, root)
    app = load_app_config(root)
    log = job_logger(job)
    tl = pick_step(job, job.creator, creator, app, root, log, force=args.force)
    write_reports(job, tl, _load_transcript(job), creator)
    log.info("timeline and reports written to %s", job.dir)
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from clipper.api import create_app

    root = project_root()
    load_env(root / ".env")
    if not os.environ.get("CLIPPER_API_TOKEN"):
        raise RuntimeError("set CLIPPER_API_TOKEN in .env first (see .env.example)")
    uvicorn.run(create_app(root), host="127.0.0.1", port=args.port, log_level="warning")
    return 0


def _is_clipper(url: str) -> bool:
    import urllib.request

    try:
        with urllib.request.urlopen(f"{url}/health", timeout=1) as r:
            return r.read() == b'{"ok":true}'
    except (OSError, ValueError):
        return False


def cmd_app(args: argparse.Namespace) -> int:
    """Everything on this computer: the page and the API together, opened already connected."""
    import socket
    import threading
    import webbrowser

    import uvicorn

    from clipper.api import create_app
    from clipper.setup import ensure_token, refresh_path

    root = project_root()
    refresh_path()
    url = f"http://127.0.0.1:{args.port}"
    page = f"{url}/app/#token={ensure_token(root)}"
    if _is_clipper(url):
        print("Clipper is already running. Opening it.")
        webbrowser.open(page)
        return 0
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", args.port)) == 0:
            raise RuntimeError(f"another program is using port {args.port}; close it or add --port 8421")
    if not (root / "web" / "dist" / "index.html").exists():
        raise RuntimeError("the web page is not built: run `npm run build` in web/")

    def open_when_ready() -> None:
        for _ in range(120):
            if _is_clipper(url):
                webbrowser.open(page)
                return
            time.sleep(0.25)

    if not args.no_browser:
        threading.Thread(target=open_when_ready, daemon=True).start()
    print(f"Clipper is running at {url}\nKeep this window open while you use it. Close it to stop Clipper.")
    uvicorn.run(create_app(root), host="127.0.0.1", port=args.port, log_level="warning")
    return 0


def cmd_edit(args: argparse.Namespace) -> int:
    root = project_root()
    load_env(root / ".env")
    job = load_job(Path(args.job))
    creator = load_creator(job.creator, root)
    app = load_app_config(root)
    log = job_logger(job)
    tl = load_timeline(job.timeline)
    transcript = _load_transcript(job)
    tl = ai_edit(job, tl, transcript, app, root, log, force=args.force)
    write_reports(job, tl, transcript, creator)
    log.info("AI edits written to %s and the review", job.timeline.name)
    return 0


def cmd_tighten(args: argparse.Namespace) -> int:
    root = project_root()
    load_env(root / ".env")
    job = load_job(Path(args.job))
    creator = load_creator(job.creator, root)
    app = load_app_config(root)
    log = job_logger(job)
    tl = load_timeline(job.timeline)
    idx = next((i for i, c in enumerate(tl.clips) if c.id == args.clip), None)
    if idx is None:
        raise RuntimeError(f"no such clip id: {args.clip}")
    old = tl.clips[idx]
    transcript = _load_transcript(job)
    try:
        new, reason = propose(old, transcript, app, root, log)
    except ValueError as e:
        raise RuntimeError(f"AI tighten proposal rejected: {e}") from e
    print(f"{old.id}: {timecode.fmt(old.start)} → {timecode.fmt(old.end)}  ==>  "
          f"{timecode.fmt(new.start)} → {timecode.fmt(new.end)}")
    for c in new.ai_cuts:
        print(f"  cut {timecode.fmt(c.start)} → {timecode.fmt(c.end)} ({c.reason})")
    print(f"  reason: {reason}")
    if not args.apply:
        print("not saved. Run again with --apply to keep it, then render the clip.")
        return 0
    tl.clips[idx] = new
    if job.timeline.exists():
        backup_timeline(job.timeline)
    save_timeline(tl, job.timeline)
    write_reports(job, tl, transcript, creator)
    print(f"saved. Render it with: clipper render {job.dir} --clip {old.id}")
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    root = project_root()
    job = load_job(Path(args.job))
    creator = load_creator(job.creator, root)
    tl = load_timeline(job.timeline)
    for warning in check_timeline(tl, job.info.duration):
        print(f"warning: {warning}")
    wanted = set(args.clip) if args.clip else None
    if wanted:
        unknown = wanted - {c.id for c in tl.clips}
        if unknown:
            raise RuntimeError(f"no such clip id: {', '.join(sorted(unknown))}")
    clips = [c for c in tl.clips if (c.id in wanted if wanted else c.enabled)]
    if not clips:
        raise RuntimeError("no clips to render (none enabled, or --clip ids not found)")
    transcript = _load_transcript(job)
    write_reports(job, tl, transcript, creator)
    for clip in clips:
        started = time.time()
        out = render_clip(job, clip, tl, creator, transcript, root, draft=args.draft)
        print(f"{clip.id}: {out} ({time.time() - started:.0f}s)")
    return 0


def cmd_frame(args: argparse.Namespace) -> int:
    video = Path(args.video)
    at = timecode.parse(args.at)
    out = Path(args.out) if args.out else video.with_name(f"frame_{args.at.replace(':', '-')}.png")
    grab_frame(video, at, out)
    info = probe(video)
    print(f"{out} (source {info.width}x{info.height})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="clipper", description="Long video to vertical clips.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("run", help="full pipeline: audio, transcript, clip picks, render enabled clips")
    p.add_argument("video", help="local video file (MP4/MKV/MOV) or a Google Drive link")
    p.add_argument("--creator", required=True, help="creator slug (creators/<slug>.toml)")
    p.add_argument("--force", action="append", choices=STEPS,
                   help="redo a step even if its output exists (repeatable)")
    p.add_argument("--draft", action="store_true", help="fast low-res previews")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("pick", help="re-run clip picking for a job (keeps edits unless --force)")
    p.add_argument("job")
    p.add_argument("--force", action="store_true", help="replace timeline.json (a backup is kept)")
    p.set_defaults(func=cmd_pick)

    p = sub.add_parser("edit", help="run the AI edit pass again (cuts, word fixes, emphasis)")
    p.add_argument("job")
    p.add_argument("--force", action="store_true", help="redo the AI edits (hand edits are kept)")
    p.set_defaults(func=cmd_edit)

    p = sub.add_parser("tighten", help="ask AI for a tighter start, end and cuts for one clip")
    p.add_argument("job")
    p.add_argument("--clip", required=True, help="clip id, e.g. c03")
    p.add_argument("--apply", action="store_true", help="save the proposal (a backup is kept)")
    p.set_defaults(func=cmd_tighten)

    p = sub.add_parser("serve", help="run the web API on this laptop (for the Vercel page via a tunnel)")
    p.add_argument("--port", type=int, default=8000)
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("app", help="open Clipper in your browser, all on this computer (no tunnel)")
    p.add_argument("--port", type=int, default=8420)
    p.add_argument("--no-browser", action="store_true", help="start without opening the browser")
    p.set_defaults(func=cmd_app)

    p = sub.add_parser("render", help="render clips from a job's timeline.json (no network)")
    p.add_argument("job", help="job folder, e.g. jobs/juan-raw")
    p.add_argument("--clip", action="append", help="clip id to render (repeatable); default: enabled clips")
    p.add_argument("--draft", action="store_true", help="fast low-res preview")
    p.set_defaults(func=cmd_render)

    p = sub.add_parser("frame", help="save one frame as PNG to read crop boxes")
    p.add_argument("video")
    p.add_argument("--at", required=True, help="HH:MM:SS")
    p.add_argument("--out", help="output PNG path")
    p.set_defaults(func=cmd_frame)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles default to cp1252
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (TimelineError, ValueError, RuntimeError, RenderError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
