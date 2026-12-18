"""Parse and format timestamps. Files you edit use HH:MM:SS.ss; internals use float seconds."""
import re

_COLON = re.compile(r"^(?:(\d+):)?(\d{1,2}):(\d{1,2}(?:\.\d+)?)$")
_SECONDS = re.compile(r"^\d+(?:\.\d+)?$")


def parse(value) -> float:
    if isinstance(value, bool):
        raise ValueError(f"bad time: {value!r}")
    if isinstance(value, (int, float)):
        if value < 0:
            raise ValueError(f"negative time: {value}")
        return float(value)
    if not isinstance(value, str):
        raise ValueError(f"bad time: {value!r}")
    s = value.strip()
    if _SECONDS.match(s):
        return float(s)
    m = _COLON.match(s)
    if not m:
        raise ValueError(f"bad time: {value!r}")
    hours = int(m.group(1) or 0)
    minutes = int(m.group(2))
    seconds = float(m.group(3))
    if minutes >= 60 or seconds >= 60:
        raise ValueError(f"bad time: {value!r}")
    return hours * 3600 + minutes * 60 + seconds


def fmt(seconds: float) -> str:
    centis = round(seconds * 100)
    hours, rem = divmod(centis, 360000)
    minutes, rem = divmod(rem, 6000)
    return f"{hours:02d}:{minutes:02d}:{rem // 100:02d}.{rem % 100:02d}"
