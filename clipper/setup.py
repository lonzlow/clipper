"""First-run setup for `clipper app`: the token, API keys, PATH and the file dialog."""
from __future__ import annotations

import os
import re
import secrets
import subprocess
import sys
from pathlib import Path

from clipper.config import load_env
from clipper.job import atomic_write_text
from clipper.opener import NotSupported

VIDEO_TYPES = (".mp4", ".mkv", ".mov")
KEYS = {"groq": "GROQ_API_KEY", "gemini": "GEMINI_API_KEY"}

_DIALOG = """
import sys, tkinter
from tkinter import filedialog
sys.stdout.reconfigure(encoding="utf-8")
root = tkinter.Tk(); root.withdraw(); root.attributes("-topmost", True)
print(filedialog.askopenfilename(parent=root, title="Choose a video",
      filetypes=[("Videos", "*.mp4 *.mkv *.mov")]), end="")
"""


def save_env(path: Path, updates: dict[str, str]) -> None:
    """Set keys in .env, keep every other line, and use the new values right away."""
    for value in updates.values():
        if not re.fullmatch(r"[\x21-\x7e]+", value) or value[0] in "\"'":
            raise ValueError("a key can't contain spaces, quotes or line breaks")
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    kept = [ln for ln in lines if ln.split("=", 1)[0].strip() not in updates]
    atomic_write_text(path, "\n".join(kept + [f"{k}={v}" for k, v in updates.items()]) + "\n")
    os.environ.update(updates)


def ensure_token(root: Path) -> str:
    load_env(root / ".env")
    if not os.environ.get("CLIPPER_API_TOKEN"):
        save_env(root / ".env", {"CLIPPER_API_TOKEN": secrets.token_urlsafe(32)})
    return os.environ["CLIPPER_API_TOKEN"]


def refresh_path() -> None:
    """Add PATH entries saved since this window opened, so a just-installed FFmpeg is found."""
    if os.name != "nt":
        return
    import winreg

    parts = os.environ.get("PATH", "").split(os.pathsep)
    for hive, name in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                       (winreg.HKEY_CURRENT_USER, "Environment")):
        try:
            with winreg.OpenKey(hive, name) as key:
                saved = os.path.expandvars(winreg.QueryValueEx(key, "Path")[0])
        except OSError:
            continue
        parts += [p for p in saved.split(os.pathsep) if p and p not in parts]
    os.environ["PATH"] = os.pathsep.join(parts)


def check_key(provider: str, key: str) -> None:
    """Ask the provider to list models: free, and it fails on a bad key. Raises ValueError with plain words."""
    name = provider.capitalize()
    try:
        if provider == "groq":
            from groq import Groq
            Groq(api_key=key, timeout=20, max_retries=1).models.list()
        else:
            from google import genai
            from google.genai import types
            next(iter(genai.Client(api_key=key, http_options=types.HttpOptions(timeout=20_000)).models.list()), None)
    except Exception as e:
        status = getattr(e, "status_code", None) or getattr(e, "code", None)
        if status in (400, 401, 403):
            raise ValueError(f"{name} didn't accept this key. Copy it again and paste the whole key.") from e
        raise ValueError(f"Couldn't check the key with {name}. Check your internet and try again.") from e


def pick_video() -> str | None:
    """Show the Windows file dialog. Its own process, because tkinter needs a main thread."""
    if os.name != "nt":
        raise NotSupported("choosing a file works only on Windows")
    done = subprocess.run([sys.executable, "-c", _DIALOG], capture_output=True, encoding="utf-8",
                          creationflags=subprocess.CREATE_NO_WINDOW)
    if done.returncode != 0:
        raise RuntimeError("the file window could not open")
    return done.stdout or None
