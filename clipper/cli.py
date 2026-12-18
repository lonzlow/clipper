"""Command line: clipper render | frame (run and pick are added in later steps)."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from clipper import timecode
from clipper.config import load_creator
from clipper.job import load_job
from clipper.models import Transcript, check_timeline, load_timeline
from clipper.probe import grab_frame, probe
from clipper.render import RenderError, render_clip


def project_root() -> Path:
    root = Path.cwd()
    if not (root / "config.toml").exists():
        raise RuntimeError("run clipper from the project folder (the one containing config.toml)")
    return root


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
    transcript = Transcript.model_validate_json(job.transcript.read_text(encoding="utf-8"))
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
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, RuntimeError, RenderError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
