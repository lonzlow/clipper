"""Job folder: paths, atomic writes, and timeline backups."""
from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from clipper.probe import SourceInfo, probe


def job_slug(creator: str, video: Path) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", video.stem.lower()).strip("-")
    return f"{creator}-{base}" if base else creator


def atomic_write_text(path: Path, text: str) -> None:
    """Write via a temp file so an interrupted write never leaves a half-written file."""
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def backup_timeline(path: Path) -> Path:
    stamp = datetime.now().strftime("%Y-%m-%dT%H-%M")
    target = path.with_name(f"{path.stem}.{stamp}.bak.json")
    n = 2
    while target.exists():
        target = path.with_name(f"{path.stem}.{stamp}-{n}.bak.json")
        n += 1
    shutil.copy2(path, target)
    return target


@dataclass
class Job:
    dir: Path
    source: Path
    creator: str
    info: SourceInfo

    @property
    def audio(self) -> Path:
        return self.dir / "audio.wav"

    @property
    def chunks_dir(self) -> Path:
        return self.dir / "chunks"

    @property
    def loudness(self) -> Path:
        return self.dir / "loudness.json"

    @property
    def transcript(self) -> Path:
        return self.dir / "transcript.json"

    @property
    def candidates(self) -> Path:
        return self.dir / "candidates.json"

    @property
    def timeline(self) -> Path:
        return self.dir / "timeline.json"

    @property
    def review(self) -> Path:
        return self.dir / "review.md"

    @property
    def titles(self) -> Path:
        return self.dir / "titles.md"

    @property
    def clips_dir(self) -> Path:
        return self.dir / "clips"

    @property
    def log(self) -> Path:
        return self.dir / "log.txt"


def load_job(d: Path) -> Job:
    data = json.loads((d / "job.json").read_text(encoding="utf-8"))
    return Job(dir=d, source=Path(data["source"]), creator=data["creator"],
               info=SourceInfo(**data["info"]))


def create_job(video: Path, creator: str, root: Path) -> Job:
    d = root / "jobs" / job_slug(creator, video)
    d.mkdir(parents=True, exist_ok=True)
    if (d / "job.json").exists():
        return load_job(d)
    info = probe(video)
    payload = {"source": str(video.resolve()), "creator": creator, "info": asdict(info)}
    atomic_write_text(d / "job.json", json.dumps(payload, indent=2))
    return load_job(d)
