import os
from pathlib import Path

import pytest

from clipper import opener


def test_refuses_off_windows(monkeypatch, tmp_path):
    monkeypatch.setattr(opener.os, "name", "posix")
    with pytest.raises(opener.NotSupported):
        opener.open_clip(tmp_path / "c01.mp4", "player")


def test_player_and_folder_use_fixed_argv(monkeypatch, tmp_path):
    monkeypatch.setattr(opener.os, "name", "nt")
    started, popened = [], []
    monkeypatch.setattr(opener.os, "startfile", lambda p: started.append(p), raising=False)
    monkeypatch.setattr(opener.subprocess, "Popen", lambda argv: popened.append(argv))
    p = tmp_path / "c01.mp4"
    opener.open_clip(p, "player")
    opener.open_clip(p, "folder")
    assert started == [p]
    assert popened == [["explorer.exe", f"/select,{p}"]]
