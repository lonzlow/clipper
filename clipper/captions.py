"""ASS subtitle file: word cards with the spoken word highlighted. Times are in output time."""
from __future__ import annotations

from pathlib import Path

from clipper.models import CaptionCfg, Word


def ass_color(hex_rgb: str) -> str:
    h = hex_rgb.lstrip("#").upper()
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H00{b}{g}{r}"


def ass_time(t: float) -> str:
    centis = round(t * 100)
    hours, rem = divmod(centis, 360000)
    minutes, rem = divmod(rem, 6000)
    seconds, cs = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{seconds:02d}.{cs:02d}"


def cards(words: list[Word], max_words: int = 3, max_gap: float = 0.6) -> list[list[Word]]:
    out: list[list[Word]] = []
    cur: list[Word] = []
    for w in words:
        if cur:
            last_char = cur[-1].word.strip()[-1:]
            ends_sentence = bool(last_char) and last_char in ".,?!"
            if len(cur) >= max_words or w.start - cur[-1].end > max_gap or ends_sentence:
                out.append(cur)
                cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    return out


def _clean(text: str) -> str:
    return text.replace("{", "").replace("}", "").replace("\\", "")


def write_ass(words: list[Word], cfg: CaptionCfg, path: Path,
              width: int = 1080, height: int = 1920, emphasis: frozenset[float] = frozenset()) -> None:
    words = [w for w in words if w.word.strip()]  # hidden words (edited to "") are not captioned
    base = ass_color(cfg.color)
    hi = ass_color(cfg.highlight)
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,{cfg.font},{cfg.size},{base},&H000000FF,&H00000000,&H80000000,"
        f"-1,0,0,0,100,100,0,0,1,{cfg.outline},0,5,40,40,40,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    pos = f"{{\\pos({width // 2},{int(cfg.y * height)})}}"
    for card in cards(words, cfg.max_words):
        for k, active in enumerate(card):
            end = card[k + 1].start if k + 1 < len(card) else active.end
            parts = []
            for j, w in enumerate(card):
                text = _clean(w.word)
                if w.start in emphasis:
                    s = cfg.emphasis_scale
                    text = f"{{\\fscx{s}\\fscy{s}}}{text}{{\\fscx100\\fscy100}}"
                parts.append(f"{{\\c{hi}}}{text}{{\\c{base}}}" if j == k else text)
            lines.append(f"Dialogue: 0,{ass_time(active.start)},{ass_time(end)},Default,,0,0,0,,"
                         f"{pos}{' '.join(parts)}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
