"""Render one clip with FFmpeg: cut, reframe to 9:16, burn captions, encode."""
from __future__ import annotations

import functools
import os
import subprocess
from pathlib import Path

from clipper.autocrop import PANEL_ASPECT, analyse_clip, box_around, center_box, decide, panel_box
from clipper.captions import write_ass
from clipper.clipstate import write_snapshot
from clipper.edit import cut_list, keep_ranges, remap
from clipper.job import Job
from clipper.models import CenterCfg, Clip, CreatorConfig, Layout, LayoutCfg, SplitCfg, Timeline, Transcript
from clipper.words import clip_words

OUT_W, OUT_H = 1080, 1920
SEEK_LEAD = 1.0


class RenderError(RuntimeError):
    pass


def _n(x: float) -> str:
    return f"{round(x, 3):g}"


def check_boxes(layout: Layout, cfg: LayoutCfg, src_w: int, src_h: int) -> None:
    if layout == "stacked":
        if cfg.stacked is None:
            raise ValueError("layout.stacked is not configured")
        boxes = {"top": cfg.stacked.top, "bottom": cfg.stacked.bottom}
    elif layout == "split":
        if cfg.split is None:
            raise ValueError("layout.split is not configured")
        boxes = {"top": cfg.split.top, "bottom": cfg.split.bottom}
    elif layout == "center" and cfg.center.box:
        boxes = {"box": cfg.center.box}
    else:
        boxes = {}
    for name, (x, y, w, h) in boxes.items():
        if x < 0 or y < 0 or x + w > src_w or y + h > src_h:
            raise ValueError(f"layout.{layout}.{name} box {[x, y, w, h]} exceeds source {src_w}x{src_h}")


def _cover(box: tuple[int, int, int, int], w: int, h: int) -> str:
    x, y, bw, bh = box
    return (f"crop={bw}:{bh}:{x}:{y},scale={w}:{h}:force_original_aspect_ratio=increase,"
            f"crop={w}:{h}")


def _center_box(src_w: int, src_h: int) -> tuple[int, int, int, int]:
    bw = round(src_h * 9 / 16)
    return ((src_w - bw) // 2, 0, bw, src_h)


def build_filter(layout: Layout, cfg: LayoutCfg, ranges: list[tuple[float, float]], src_w: int,
                 src_h: int, fps: float, audio_track: int, ass_name: str | None, fontsdir: str,
                 draft: bool = False) -> str:
    n = len(ranges)
    graph: list[str] = []
    labels = ""
    for i, (a, b) in enumerate(ranges):
        graph.append(f"[0:v]trim=start={_n(a)}:end={_n(b)},setpts=PTS-STARTPTS[v{i}]")
        graph.append(f"[0:a:{audio_track}]atrim=start={_n(a)}:end={_n(b)},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d=0.015,afade=t=out:st={_n(b - a - 0.015)}:d=0.015[a{i}]")
        labels += f"[v{i}][a{i}]"
    graph.append(f"{labels}concat=n={n}:v=1:a=1[cv][a]")

    if layout == "center":
        box = cfg.center.box or _center_box(src_w, src_h)
        graph.append(f"[cv]{_cover(box, OUT_W, OUT_H)}[lv]")
    elif layout in ("stacked", "split"):
        if layout == "stacked":
            top_h = 2 * round(OUT_H * cfg.stacked.top_ratio / 2)
            top_box, bottom_box = cfg.stacked.top, cfg.stacked.bottom
        else:
            top_h = OUT_H // 2
            top_box, bottom_box = cfg.split.top, cfg.split.bottom
        bottom_h = OUT_H - top_h
        graph.append(f"[cv]split[s1][s2]")
        graph.append(f"[s1]{_cover(top_box, OUT_W, top_h)}[t]")
        graph.append(f"[s2]{_cover(bottom_box, OUT_W, bottom_h)}[b]")
        graph.append("[t][b]vstack[lv]")
    elif layout == "blurfit":
        graph.append("[cv]split[s1][s2]")
        graph.append(f"[s1]scale={OUT_W}:{OUT_H}:force_original_aspect_ratio=increase,"
                     f"crop={OUT_W}:{OUT_H},boxblur=20:2[bg]")
        graph.append(f"[s2]scale={OUT_W}:-2[fg]")
        graph.append("[bg][fg]overlay=(W-w)/2:(H-h)/2[lv]")

    tail = [f"fps={min(fps, 60):g}"]
    if ass_name:
        tail.append(f"subtitles={ass_name}:fontsdir={fontsdir}")
    if draft:
        tail.append("scale=540:960")
    graph.append("[lv]" + ",".join(tail) + "[v]")
    return ";".join(graph)


@functools.cache
def _qsv_available() -> bool:
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
           "-i", "nullsrc=s=256x256:d=0.2", "-c:v", "h264_qsv", "-f", "null", "-"]
    return subprocess.run(cmd, capture_output=True).returncode == 0


def pick_encoder(draft: bool) -> list[str]:
    if draft:
        return ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "28"]
    if _qsv_available():
        return ["-c:v", "h264_qsv", "-global_quality", "23"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]


def _layout_for_clip(job: Job, clip: Clip, timeline: Timeline, creator: CreatorConfig) -> tuple[Layout, LayoutCfg]:
    """Pick the layout and crop boxes for one clip. Auto crop only moves boxes when faces are found;
    with no faces the configured boxes are used. Set auto_crop = false to always use your boxes."""
    layout = clip.layout or timeline.default_layout
    cfg = creator.layout
    if not creator.auto_crop:
        return layout, cfg
    try:
        per_frame = analyse_clip(job, clip.id, clip.start, clip.end)
    except RuntimeError:
        return layout, cfg
    p = decide(per_frame)
    w, h = job.info.width, job.info.height
    if p.mode == "none":
        return layout, cfg
    cfg = cfg.model_copy(deep=True)
    if p.mode == "split":
        # Two people far apart in a single-camera talk: split screen. Stream layouts are never
        # switched, because faces inside a game would trigger it.
        if clip.layout is None and timeline.default_layout == "center" and cfg.split is not None:
            layout = "split"
        if layout == "split" and cfg.split is not None:
            cfg.split = SplitCfg(top=panel_box(p.faces[0], w, h, PANEL_ASPECT),
                                 bottom=panel_box(p.faces[1], w, h, PANEL_ASPECT))
    elif layout == "center" and cfg.center.box is None:
        cfg.center = CenterCfg(box=center_box(p.faces[0], w, h))
    elif layout == "stacked" and cfg.stacked is not None:
        tx, ty, tw, th = cfg.stacked.top
        cfg.stacked = cfg.stacked.model_copy(update={"top": box_around(p.faces[0], w, h, tw, th)})
    return layout, cfg


def render_clip(job: Job, clip: Clip, timeline: Timeline, creator: CreatorConfig,
                transcript: Transcript, root: Path, draft: bool = False) -> Path:
    words = clip_words(transcript, clip.start, clip.end, creator.dictionary, clip.word_fixes)
    content = clip.content or creator.content
    cuts = cut_list(words, clip.start, clip.end, content, silence_min=creator.cuts.silence_min,
                    keep=clip.keep, extra_cuts=clip.extra_cuts, pad=creator.cuts.pad,
                    ai_cuts=[(c.start, c.end, c.reason) for c in clip.ai_cuts])
    ranges = keep_ranges(clip.start, clip.end, cuts)
    if not ranges:
        raise RenderError(f"clip {clip.id} has nothing left after cuts")
    total = sum(b - a for a, b in ranges)

    caption_words = []
    emphasis_out: set[float] = set()
    for w in words:
        s = remap(w.start, clip.start, cuts)
        if s is None:
            continue
        e = min(s + (w.end - w.start), total)
        caption_words.append(w.model_copy(update={"start": s, "end": e}))
        if any(abs(w.start - t) <= 0.02 for t in clip.emphasis):
            emphasis_out.add(s)

    job.clips_dir.mkdir(parents=True, exist_ok=True)
    ass_path = job.clips_dir / f"{clip.id}.ass"
    write_ass(caption_words, creator.captions, ass_path, emphasis=frozenset(emphasis_out))

    layout, layout_cfg = _layout_for_clip(job, clip, timeline, creator)
    check_boxes(layout, layout_cfg, job.info.width, job.info.height)
    seek = max(0.0, clip.start - SEEK_LEAD)
    shifted = [(a - seek, b - seek) for a, b in ranges]
    fontsdir = os.path.relpath(root / "fonts", job.clips_dir).replace("\\", "/")
    graph = build_filter(layout, layout_cfg, shifted, job.info.width, job.info.height,
                         job.info.fps, creator.render_audio_track, ass_path.name, fontsdir, draft)

    out = job.clips_dir / (f"{clip.id}.draft.mp4" if draft else f"{clip.id}.mp4")
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", _n(seek),
           "-i", str(job.source), "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
           *pick_encoder(draft), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", out.name]
    res = subprocess.run(cmd, cwd=job.clips_dir, capture_output=True, text=True)
    if res.returncode != 0:
        tail = "\n".join(res.stderr.splitlines()[-20:])
        raise RenderError(f"ffmpeg failed for clip {clip.id}:\n{tail}")
    if not draft:
        write_snapshot(job, clip)
    return out
