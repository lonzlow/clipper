"""Web API for the clipper page. It runs on your laptop; the page on Vercel reaches it through a tunnel.
Every route except /health needs `Authorization: Bearer <CLIPPER_API_TOKEN>`. Pipeline jobs and
re-renders run one at a time, in a single background worker."""
from __future__ import annotations

import json
import logging
import os
import queue
import re
import secrets
import threading
import uuid
from pathlib import Path
from typing import Callable

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from clipper import timecode
from clipper.config import load_app_config, load_creator
from clipper.fetch import drive_file_id
from clipper.job import atomic_write_text, backup_timeline, load_job
from clipper.models import TimelineError, check_timeline, load_timeline, save_timeline
from clipper.pipeline import load_transcript, render_one, run_job
from clipper.report import write_reports
from clipper.tighten import propose

SLUG = re.compile(r"[A-Za-z0-9._-]+")
CLIP_ID = re.compile(r"c\d{2,}")
CREATOR = re.compile(r"[a-z0-9-]+")
ACTIVE = ("queued", "running")


class Worker:
    """One background thread runs jobs in order. Run status is kept in memory."""

    def __init__(self) -> None:
        self.q: queue.Queue = queue.Queue()
        self.lock = threading.Lock()
        self.runs: dict[str, dict] = {}
        threading.Thread(target=self._loop, daemon=True).start()

    def submit(self, fn: Callable[[Callable[[str], None]], None], job: str | None = None) -> str:
        rid = uuid.uuid4().hex[:12]
        with self.lock:
            self.runs[rid] = {"status": "queued", "error": None, "job": job}
        self.q.put((rid, fn))
        return rid

    def _set(self, rid: str, **fields) -> None:
        with self.lock:
            self.runs[rid].update(fields)

    def _loop(self) -> None:
        while True:
            rid, fn = self.q.get()
            self._set(rid, status="running")
            try:
                fn(lambda slug: self._set(rid, job=slug))
                self._set(rid, status="done")
            except Exception as e:   # shown in the page; the worker keeps going
                self._set(rid, status="failed", error=str(e))

    def job_status(self, slug: str) -> dict | None:
        with self.lock:
            mine = [r for r in self.runs.values() if r["job"] == slug]
        return mine[-1] if mine else None


class NewJob(BaseModel):
    drive_url: str = Field(min_length=10, max_length=500)
    creator: str = Field(pattern=r"^[a-z0-9-]+$", max_length=60)


def _range_body(path: Path, request: Request) -> Response:
    size = path.stat().st_size
    header = request.headers.get("range")
    start, end, status = 0, size - 1, 200
    if header:
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", header.strip())
        if not m:
            raise HTTPException(416, "bad range")
        if m.group(1):
            start = int(m.group(1))
            end = min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
        elif m.group(2):
            start = max(0, size - int(m.group(2)))
        if start > end or start >= size:
            raise HTTPException(416, "range not satisfiable")
        status = 206

    def chunks():
        with path.open("rb") as f:
            f.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                data = f.read(min(1 << 16, remaining))
                if not data:
                    break
                remaining -= len(data)
                yield data

    headers = {"Accept-Ranges": "bytes", "Content-Length": str(end - start + 1)}
    if status == 206:
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    return StreamingResponse(chunks(), status_code=status, media_type="video/mp4", headers=headers)


def create_app(root: Path) -> FastAPI:
    app = FastAPI(title="clipper", version="0.1.0")
    origin = os.environ.get("CLIPPER_WEB_ORIGIN", "")
    app.add_middleware(CORSMiddleware, allow_origins=[origin] if origin else [],
                       allow_methods=["GET", "POST", "PUT", "OPTIONS"],
                       allow_headers=["Authorization", "Content-Type", "Range"])
    worker = Worker()
    jobs_dir = root / "jobs"

    def auth(authorization: str | None = Header(default=None)) -> None:
        expected = os.environ.get("CLIPPER_API_TOKEN", "")
        if not expected:
            raise HTTPException(500, "CLIPPER_API_TOKEN is not set in .env")
        given = (authorization or "").removeprefix("Bearer ").strip()
        if not secrets.compare_digest(given, expected):
            raise HTTPException(401, "wrong or missing token")

    def job_dir(slug: str) -> Path:
        if not SLUG.fullmatch(slug) or not (jobs_dir / slug / "job.json").exists():
            raise HTTPException(404, "no such job")
        return jobs_dir / slug

    def summary(d: Path) -> dict:
        data = json.loads((d / "job.json").read_text(encoding="utf-8"))
        run = worker.job_status(d.name)
        clips = sorted(p.stem for p in (d / "clips").glob("c*.mp4")) if (d / "clips").exists() else []
        if run:
            status = run["status"]
        else:
            status = "done" if clips else "incomplete"
        return {"slug": d.name, "source": Path(data["source"]).name, "creator": data["creator"],
                "status": status, "error": run["error"] if run else None, "clips": clips}

    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    @app.post("/jobs", status_code=202, dependencies=[Depends(auth)])
    def new_job(body: NewJob) -> dict:
        try:
            drive_file_id(body.drive_url)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        if not (root / "creators" / f"{body.creator}.toml").exists():
            raise HTTPException(400, f"no creator file creators/{body.creator}.toml")
        rid = worker.submit(lambda report: run_job(body.drive_url, body.creator, root, on_job=report))
        return {"id": rid}

    @app.get("/runs/{rid}", dependencies=[Depends(auth)])
    def run_status(rid: str) -> dict:
        with worker.lock:
            r = worker.runs.get(rid)
        if r is None:
            raise HTTPException(404, "no such run")
        return dict(r)

    @app.get("/jobs", dependencies=[Depends(auth)])
    def list_jobs() -> list[dict]:
        if not jobs_dir.exists():
            return []
        dirs = [d for d in jobs_dir.iterdir() if (d / "job.json").exists()]
        return sorted((summary(d) for d in dirs), key=lambda j: j["slug"], reverse=True)

    @app.get("/jobs/{slug}", dependencies=[Depends(auth)])
    def get_job(slug: str) -> dict:
        d = job_dir(slug)
        info = summary(d)
        log_path = d / "log.txt"
        lines = log_path.read_text(encoding="utf-8").splitlines() if log_path.exists() else []
        info["log"] = lines[-60:]
        return info

    @app.get("/jobs/{slug}/review", dependencies=[Depends(auth)])
    def get_review(slug: str) -> PlainTextResponse:
        path = job_dir(slug) / "review.md"
        if not path.exists():
            raise HTTPException(404, "no review yet")
        return PlainTextResponse(path.read_text(encoding="utf-8"), media_type="text/markdown")

    @app.get("/jobs/{slug}/timeline", dependencies=[Depends(auth)])
    def get_timeline(slug: str) -> dict:
        path = job_dir(slug) / "timeline.json"
        if not path.exists():
            raise HTTPException(404, "no timeline yet")
        return json.loads(path.read_text(encoding="utf-8"))

    @app.put("/jobs/{slug}/timeline", dependencies=[Depends(auth)])
    def put_timeline(slug: str, body: dict) -> dict:
        d = job_dir(slug)
        run = worker.job_status(slug)
        if run and run["status"] in ACTIVE:
            raise HTTPException(409, "this job is still running; try again when it finishes")
        incoming = d / "timeline.incoming.json"
        atomic_write_text(incoming, json.dumps(body, ensure_ascii=False))
        try:
            tl = load_timeline(incoming)
        except TimelineError as e:
            incoming.unlink(missing_ok=True)
            raise HTTPException(400, str(e)) from e
        incoming.unlink(missing_ok=True)
        data = json.loads((d / "job.json").read_text(encoding="utf-8"))
        warnings = check_timeline(tl, data["info"]["duration"])
        if (d / "timeline.json").exists():
            backup_timeline(d / "timeline.json")
        save_timeline(tl, d / "timeline.json")
        job = load_job(d)
        creator = load_creator(job.creator, root)
        write_reports(job, tl, load_transcript(job), creator)
        return {"ok": True, "warnings": warnings}

    @app.post("/jobs/{slug}/clips/{clip_id}/render", status_code=202, dependencies=[Depends(auth)])
    def rerender(slug: str, clip_id: str) -> dict:
        d = job_dir(slug)
        if not CLIP_ID.fullmatch(clip_id):
            raise HTTPException(400, "bad clip id")
        run = worker.job_status(slug)
        if run and run["status"] in ACTIVE:
            raise HTTPException(409, "this job is still running; try again when it finishes")
        rid = worker.submit(lambda report: render_one(d, clip_id, root), job=slug)
        return {"id": rid}

    @app.post("/jobs/{slug}/clips/{clip_id}/tighten", dependencies=[Depends(auth)])
    def tighten(slug: str, clip_id: str) -> dict:
        """One AI call. Returns the proposal only; the page saves it with PUT /timeline when you accept."""
        d = job_dir(slug)
        if not CLIP_ID.fullmatch(clip_id):
            raise HTTPException(400, "bad clip id")
        run = worker.job_status(slug)
        if run and run["status"] in ACTIVE:
            raise HTTPException(409, "this job is still running; try again when it finishes")
        job = load_job(d)
        tl = load_timeline(job.timeline)
        clip = next((c for c in tl.clips if c.id == clip_id), None)
        if clip is None:
            raise HTTPException(404, "no such clip")
        app_cfg = load_app_config(root)
        try:
            new, reason = propose(clip, load_transcript(job), app_cfg, root, logging.getLogger("clipper"))
        except ValueError as e:
            raise HTTPException(400, f"proposal rejected: {e}") from e
        except RuntimeError as e:
            raise HTTPException(502, f"AI call failed: {e}") from e
        return {"id": clip.id, "start": timecode.fmt(new.start), "end": timecode.fmt(new.end),
                "ai_cuts": [{"start": timecode.fmt(c.start), "end": timecode.fmt(c.end), "reason": c.reason}
                            for c in new.ai_cuts], "reason": reason}

    @app.get("/jobs/{slug}/clips/{clip_id}.mp4", dependencies=[Depends(auth)])
    def get_clip(slug: str, clip_id: str, request: Request) -> Response:
        d = job_dir(slug)
        if not CLIP_ID.fullmatch(clip_id):
            raise HTTPException(400, "bad clip id")
        path = d / "clips" / f"{clip_id}.mp4"
        if not path.exists():
            raise HTTPException(404, "clip not rendered yet")
        return _range_body(path, request)

    return app
