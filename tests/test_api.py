import json
import shutil

import pytest
from fastapi.testclient import TestClient

from clipper import api as api_mod
from clipper.api import create_app
from clipper.job import create_job
from clipper.models import Clip, Segment, Timeline, Transcript, Word, save_timeline
from clipper.probe import SourceInfo
from factories import ROOT

TOKEN = "test-token-123"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPPER_API_TOKEN", TOKEN)
    monkeypatch.setenv("CLIPPER_WEB_ORIGIN", "https://clipper.example.vercel.app")
    shutil.copy(ROOT / "config.toml", tmp_path / "config.toml")
    (tmp_path / "creators").mkdir()
    (tmp_path / "creators" / "juan.toml").write_text('name = "Juan"\n', encoding="utf-8")
    (tmp_path / "prompts").mkdir()
    shutil.copy(ROOT / "prompts" / "edit.md", tmp_path / "prompts" / "edit.md")
    monkeypatch.setattr("clipper.job.probe", lambda p: SourceInfo(duration=60.0, width=1920, height=1080,
                                                                  fps=30.0, audio_tracks=1))
    video = tmp_path / "raw.mp4"
    video.write_bytes(b"x")
    job = create_job(video, "juan", tmp_path)
    job.transcript.write_text(Transcript(backend="t", language="en", duration=60.0,
                                         segments=[Segment(start=0, end=60, text="x")],
                                         words=[Word(start=i, end=i + .4, word="w") for i in range(60)]
                                         ).model_dump_json(), encoding="utf-8")
    save_timeline(Timeline(source=str(video), creator="juan", default_layout="center",
                           clips=[Clip(id="c01", start=0, end=30)]), job.timeline)
    (job.clips_dir).mkdir(parents=True, exist_ok=True)
    (job.clips_dir / "c01.mp4").write_bytes(bytes(range(256)) * 4)
    return TestClient(create_app(tmp_path)), job.dir.name, tmp_path


def test_health_needs_no_token(client):
    c, _, _ = client
    assert c.get("/health").json() == {"ok": True}


def test_wrong_or_missing_token_is_401(client):
    c, slug, _ = client
    assert c.get("/jobs").status_code == 401
    assert c.get("/jobs", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_list_and_get_job(client):
    c, slug, _ = client
    jobs = c.get("/jobs", headers=AUTH).json()
    assert jobs[0]["slug"] == slug and jobs[0]["clips"] == ["c01"] and jobs[0]["status"] == "done"
    assert c.get(f"/jobs/{slug}", headers=AUTH).json()["creator"] == "juan"


def test_bad_job_names_are_404(client):
    c, _, _ = client
    assert c.get("/jobs/..%2Fsecret", headers=AUTH).status_code == 404
    assert c.get("/jobs/nope", headers=AUTH).status_code == 404


def test_put_timeline_rejects_invalid_and_saves_valid(client):
    c, slug, root = client
    tl = c.get(f"/jobs/{slug}/timeline", headers=AUTH).json()
    bad = json.loads(json.dumps(tl))
    bad["clips"][0]["start"] = "00:00:10.00"          # end is now before start
    bad["clips"][0]["end"] = "00:00:05.00"
    r = c.put(f"/jobs/{slug}/timeline", headers=AUTH, json=bad)
    assert r.status_code == 400 and "clip c01" in r.json()["detail"]

    good = json.loads(json.dumps(tl))
    good["clips"][0]["end"] = "00:00:25.00"
    r = c.put(f"/jobs/{slug}/timeline", headers=AUTH, json=good)
    assert r.status_code == 200
    assert c.get(f"/jobs/{slug}/timeline", headers=AUTH).json()["clips"][0]["end"] == "00:00:25.00"
    assert list((root / "jobs" / slug).glob("timeline.*.bak.json"))


def test_clip_serves_ranges_for_seeking(client):
    c, slug, _ = client
    full = c.get(f"/jobs/{slug}/clips/c01.mp4", headers=AUTH)
    assert full.status_code == 200 and len(full.content) == 1024
    part = c.get(f"/jobs/{slug}/clips/c01.mp4", headers={**AUTH, "Range": "bytes=10-19"})
    assert part.status_code == 206 and part.content == full.content[10:20]
    assert part.headers["content-range"] == "bytes 10-19/1024"
    assert c.get(f"/jobs/{slug}/clips/c09.mp4", headers=AUTH).status_code == 404


def test_new_job_rejects_youtube_and_unknown_creator(client):
    c, _, _ = client
    r = c.post("/jobs", headers=AUTH, json={"drive_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                                            "creator": "juan"})
    assert r.status_code == 400 and "YouTube" in r.json()["detail"]
    r = c.post("/jobs", headers=AUTH, json={"drive_url": "https://drive.google.com/file/d/1AbCdEfGhIjK/view",
                                            "creator": "nobody"})
    assert r.status_code == 400


def test_rerender_is_queued_and_runs_in_worker(client, monkeypatch):
    c, slug, _ = client
    calls = []
    monkeypatch.setattr(api_mod, "render_one", lambda d, cid, root: calls.append(cid))
    r = c.post(f"/jobs/{slug}/clips/c01/render", headers=AUTH)
    assert r.status_code == 202
    rid = r.json()["id"]
    import time
    for _ in range(100):
        status = c.get(f"/runs/{rid}", headers=AUTH).json()["status"]
        if status in ("done", "failed"):
            break
        time.sleep(0.05)
    assert status == "done" and calls == ["c01"]


def test_tighten_returns_proposal_without_saving(client, monkeypatch):
    from clipper.models import Clip as ClipModel
    c, slug, root = client
    before = c.get(f"/jobs/{slug}/timeline", headers=AUTH).json()

    def fake_propose(clip, transcript, app, root, log):
        return ClipModel(id=clip.id, start=clip.start + 2, end=clip.end - 3), "drops the slow intro"
    monkeypatch.setattr(api_mod, "propose", fake_propose)

    r = c.post(f"/jobs/{slug}/clips/c01/tighten", headers=AUTH)
    assert r.status_code == 200
    body = r.json()
    assert body["start"] == "00:00:02.00" and body["end"] == "00:00:27.00" and body["reason"] == "drops the slow intro"
    assert c.get(f"/jobs/{slug}/timeline", headers=AUTH).json() == before


def test_tighten_surfaces_rejected_proposal_as_400(client, monkeypatch):
    c, slug, _ = client

    def bad(clip, transcript, app, root, log):
        raise ValueError("proposed clip is 5 s long; must be 20-60 s")
    monkeypatch.setattr(api_mod, "propose", bad)
    r = c.post(f"/jobs/{slug}/clips/c01/tighten", headers=AUTH)
    assert r.status_code == 400 and "20-60" in r.json()["detail"]
