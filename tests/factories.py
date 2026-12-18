"""Small builders shared by tests."""
import json
import shutil
from pathlib import Path

from clipper.job import Job, create_job
from clipper.models import AppConfig, CreatorConfig, Transcript, Word
from clipper.probe import SourceInfo

ROOT = Path(__file__).resolve().parents[1]


def make_job(root: Path, duration: float = 60.0) -> Job:
    d = root / "job"
    d.mkdir(parents=True, exist_ok=True)
    return Job(dir=d, source=root / "raw.mp4", creator="juan",
               info=SourceInfo(duration=duration, width=1920, height=1080, fps=30.0, audio_tracks=1))


def default_creator() -> CreatorConfig:
    return CreatorConfig(name="Test")


def default_app() -> AppConfig:
    return AppConfig(llm_model="test-model")


def setup_project(root: Path, creator_toml: str = 'name = "Juan"\n') -> None:
    """A project folder with config, one creator, fonts folder, and the real pick prompt."""
    shutil.copy(ROOT / "config.toml", root / "config.toml")
    (root / "creators").mkdir(exist_ok=True)
    (root / "creators" / "juan.toml").write_text(creator_toml, encoding="utf-8")
    (root / "fonts").mkdir(exist_ok=True)
    (root / "prompts").mkdir(exist_ok=True)
    shutil.copy(ROOT / "prompts" / "pick.md", root / "prompts" / "pick.md")


def words_every(duration: float, step: float = 0.5, text: str = "word") -> Transcript:
    words = [Word(start=k * step, end=k * step + step * 0.8, word=text)
             for k in range(int(duration / step))]
    return Transcript(backend="fake", language="en", duration=duration, segments=[], words=words)


def write_job(root: Path, video: Path, clips: list[dict], transcript: Transcript) -> Job:
    """Create a real job folder (probes the video), then write a transcript and a timeline by hand."""
    job = create_job(video, "juan", root)
    job.transcript.write_text(transcript.model_dump_json(), encoding="utf-8")
    timeline = {"schema_version": 1, "source": str(video), "creator": "juan",
                "default_layout": "center", "clips": clips}
    job.timeline.write_text(json.dumps(timeline), encoding="utf-8")
    return job
