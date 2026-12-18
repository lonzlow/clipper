"""Small builders shared by tests."""
from pathlib import Path

from clipper.job import Job
from clipper.models import AppConfig, CreatorConfig
from clipper.probe import SourceInfo


def make_job(root: Path, duration: float = 60.0) -> Job:
    d = root / "job"
    d.mkdir(parents=True, exist_ok=True)
    return Job(dir=d, source=root / "raw.mp4", creator="juan",
               info=SourceInfo(duration=duration, width=1920, height=1080, fps=30.0, audio_tracks=1))


def default_creator() -> CreatorConfig:
    return CreatorConfig(name="Test")


def default_app() -> AppConfig:
    return AppConfig(llm_model="test-model")
