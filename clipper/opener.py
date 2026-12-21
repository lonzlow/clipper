"""Open a rendered clip on the laptop. Windows only; no shell, and only paths the caller checked."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Literal


class NotSupported(RuntimeError):
    pass


def open_clip(path: Path, target: Literal["player", "folder"]) -> None:
    if os.name != "nt":
        raise NotSupported("opening files works only on the Windows laptop running clipper serve")
    if target == "player":
        os.startfile(path)  # noqa: S606 - the path is checked by the caller
    else:
        subprocess.Popen(["explorer.exe", f"/select,{path}"])
