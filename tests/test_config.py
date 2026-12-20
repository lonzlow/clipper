import os

from clipper.config import load_creator, load_env


def test_load_creator_defaults(tmp_path):
    (tmp_path / "creators").mkdir()
    (tmp_path / "creators/juan.toml").write_text(
        'name = "Juan"\ncontent = "stream"\n[dictionary]\n"Vice Siti" = "Vice City"\n'
        '[layout.stacked]\ntop = [1520, 40, 360, 270]\nbottom = [240, 0, 1440, 1080]\n',
        encoding="utf-8")
    c = load_creator("juan", tmp_path)
    assert c.clip_count == 8 and c.captions.size == 80 and c.captions.highlight == "#FFE500"
    assert c.dictionary == {"Vice Siti": "Vice City"}
    assert c.layout.stacked.top_ratio == 0.33 and c.cuts.silence_min is None


def test_load_env_does_not_override(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "keep")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    (tmp_path / ".env").write_text("# c\nGROQ_API_KEY=new\n\nGEMINI_API_KEY=abc\n", encoding="utf-8")
    load_env(tmp_path / ".env")
    assert os.environ["GROQ_API_KEY"] == "keep"
    assert os.environ["GEMINI_API_KEY"] == "abc"


def test_load_env_strips_quotes_and_bom(tmp_path, monkeypatch):
    for k in ("A_KEY", "B_KEY", "C_KEY"):
        monkeypatch.delenv(k, raising=False)
    (tmp_path / ".env").write_text('\ufeffA_KEY="gsk_1"\nB_KEY=\'x y\'\nC_KEY="unbalanced\n', encoding="utf-8")
    load_env(tmp_path / ".env")
    assert os.environ["A_KEY"] == "gsk_1"
    assert os.environ["B_KEY"] == "x y"
    assert os.environ["C_KEY"] == '"unbalanced'
