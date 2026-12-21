import os

import pytest
from fastapi.testclient import TestClient

from clipper import setup
from clipper.api import create_app
from clipper.config import load_creator
from factories import ROOT

AUTH = {"Authorization": "Bearer tok"}
LOCAL = "http://127.0.0.1:8420"


@pytest.fixture
def root(tmp_path, monkeypatch):
    for k in ("GROQ_API_KEY", "GEMINI_API_KEY", "CLIPPER_WEB_ORIGIN"):
        monkeypatch.setenv(k, "")   # registers the old value for restore; save_env writes os.environ
    monkeypatch.setenv("CLIPPER_API_TOKEN", "tok")
    (tmp_path / "creators").mkdir()
    (tmp_path / "creators" / "talk.toml").write_text('name = "Talk"\n', encoding="utf-8")
    (tmp_path / "creators" / "broken.toml").write_text('name = 5\n', encoding="utf-8")
    return tmp_path


def test_save_env_keeps_other_lines(root):
    env = root / ".env"
    env.write_text("# mine\nGROQ_API_KEY=old\nCLIPPER_WEB_ORIGIN=https://x\n", encoding="utf-8")
    setup.save_env(env, {"GROQ_API_KEY": "new"})
    assert env.read_text(encoding="utf-8").splitlines() == ["# mine", "CLIPPER_WEB_ORIGIN=https://x", "GROQ_API_KEY=new"]
    assert os.environ["GROQ_API_KEY"] == "new"
    with pytest.raises(ValueError):
        setup.save_env(env, {"GROQ_API_KEY": "a\nCLIPPER_API_TOKEN=evil"})


def test_token_is_made_once(root, monkeypatch):
    monkeypatch.setenv("CLIPPER_API_TOKEN", "")
    first = setup.ensure_token(root)
    assert len(first) >= 32 and setup.ensure_token(root) == first
    assert f"CLIPPER_API_TOKEN={first}" in (root / ".env").read_text(encoding="utf-8")


def test_keys_are_checked_then_saved_and_never_returned(root, monkeypatch):
    c = TestClient(create_app(root), base_url=LOCAL)

    def check(provider, key):
        if key == "bad":
            raise ValueError("didn't accept this key")
    monkeypatch.setattr(setup, "check_key", check)
    assert c.post("/setup/keys", headers=AUTH, json={"groq": "bad"}).status_code == 400
    assert not (root / ".env").exists()
    assert c.post("/setup/keys", headers=AUTH, json={"groq": " gsk_good "}).json() == {"ok": True}
    body = c.get("/setup", headers=AUTH)
    assert body.json()["groq"] is True and body.json()["gemini"] is False and body.json()["local"] is True
    assert "gsk_good" not in body.text


@pytest.mark.parametrize("base,extra", [("https://abc.trycloudflare.com", {}), (LOCAL, {"Cf-Connecting-Ip": "1.2.3.4"})])
def test_tunnel_requests_cannot_touch_keys_or_files(root, base, extra):
    video = root / "a.mp4"
    video.write_bytes(b"x")
    c = TestClient(create_app(root), base_url=base)
    h = {**AUTH, **extra}
    assert c.get("/setup", headers=h).json()["local"] is False
    assert c.post("/setup/keys", headers=h, json={"groq": "k"}).status_code == 403
    assert c.post("/pick-video", headers=h).status_code == 403
    assert c.post("/jobs", headers=h, json={"path": str(video), "creator": "talk"}).status_code == 403


def test_job_from_a_local_file(root, monkeypatch):
    seen = []
    monkeypatch.setattr("clipper.api.run_job", lambda src, *a, **k: seen.append(src) or 1 / 0)
    c = TestClient(create_app(root), base_url=LOCAL)
    video = root / "a.MP4"
    video.write_bytes(b"x")
    (root / "notes.txt").write_text("x")
    for bad in (str(root / "gone.mp4"), str(root / "notes.txt"), str(root)):
        assert c.post("/jobs", headers=AUTH, json={"path": bad, "creator": "talk"}).status_code == 400
    assert c.post("/jobs", headers=AUTH, json={"creator": "talk"}).status_code == 422
    rid = c.post("/jobs", headers=AUTH, json={"path": str(video), "creator": "talk"}).json()["id"]
    for _ in range(100):
        if c.get(f"/runs/{rid}", headers=AUTH).json()["status"] == "failed":
            break
    assert seen == [str(video)]


def test_creators_skips_broken_files_and_needs_token(root):
    c = TestClient(create_app(root), base_url=LOCAL)
    assert c.get("/creators").status_code == 401
    assert c.get("/creators", headers=AUTH).json() == [{"slug": "talk", "name": "Talk"}]


def test_page_is_served_and_api_routes_win(root):
    dist = root / "web" / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<title>Clipper</title>", encoding="utf-8")
    c = TestClient(create_app(root), base_url=LOCAL)
    assert "Clipper" in c.get("/").text
    assert c.get("/jobs").status_code == 401


def test_built_in_styles_load():
    assert load_creator("talk", ROOT).content == "talk"
    assert load_creator("stream", ROOT).content == "stream"
