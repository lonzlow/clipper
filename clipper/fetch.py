"""Fetch a video from a Google Drive link. YouTube links are refused on purpose (see SPEC §4)."""
from __future__ import annotations

import os
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DRIVE_DOWNLOAD = "https://drive.usercontent.google.com/download"
_FILE_ID = re.compile(r"^[\w-]{10,}$")
_YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}


def is_url(value: str) -> bool:
    return value.startswith(("http://", "https://"))


def drive_file_id(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    if host in _YOUTUBE_HOSTS:
        raise ValueError("YouTube links aren't supported. Ask the creator to download the video from "
                         "YouTube Studio and share it through Google Drive.")
    if host != "drive.google.com":
        raise ValueError(f"unsupported link ({host or url}). Only Google Drive links are supported.")
    match = re.search(r"/file/d/([\w-]+)", parts.path)
    file_id = match.group(1) if match else (urllib.parse.parse_qs(parts.query).get("id") or [None])[0]
    if not file_id or not _FILE_ID.match(file_id):
        raise ValueError("couldn't find a file ID in this Google Drive link")
    return file_id


def _filename(disposition: str | None) -> str | None:
    if not disposition:
        return None
    match = re.search(r'filename="?([^";]+)"?', disposition)
    return Path(match.group(1)).name if match else None


def download_drive(file_id: str, dest_dir: Path, base_url: str = DRIVE_DOWNLOAD) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    query = urllib.parse.urlencode({"id": file_id, "export": "download", "confirm": "t"})
    try:
        with urllib.request.urlopen(f"{base_url}?{query}", timeout=60) as resp:
            if resp.headers.get("Content-Type", "").startswith("text/html"):
                raise ValueError("Google Drive returned a web page instead of the video. Set the file's "
                                 "sharing to 'Anyone with the link' and try again.")
            name = _filename(resp.headers.get("Content-Disposition")) or f"{file_id}.mp4"
            out = dest_dir / name
            tmp = out.with_name(out.name + ".part")
            with tmp.open("wb") as f:
                shutil.copyfileobj(resp, f)
            os.replace(tmp, out)
            return out
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Google Drive refused the download (HTTP {e.code}). Set the file's sharing "
                           "to 'Anyone with the link' and try again.") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"download failed: {e.reason}") from e
