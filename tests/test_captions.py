from clipper.captions import ass_color, ass_time, cards, write_ass
from clipper.models import CaptionCfg, Word


def W(t, s, e):
    return Word(start=s, end=e, word=t)


def test_ass_color_and_time():
    assert ass_color("#FFE500") == "&H0000E5FF"
    assert ass_color("#FFFFFF") == "&H00FFFFFF"
    assert ass_time(1.234) == "0:00:01.23"
    assert ass_time(3723.5) == "1:02:03.50"


def test_cards_break_on_punctuation_and_count():
    ws = [W(t, i * .3, i * .3 + .3) for i, t in enumerate("Bro, I did not expect that.".split())]
    assert [[w.word for w in c] for c in cards(ws)] == [["Bro,"], ["I", "did", "not"], ["expect", "that."]]


def test_cards_break_on_gap():
    assert len(cards([W("a", 0, .2), W("b", 1.0, 1.2)])) == 2


def test_write_ass(tmp_path):
    p = tmp_path / "c.ass"
    write_ass([W("I", 0, .3), W("did", .3, .6), W("not", .6, .9)], CaptionCfg(), p)
    lines = [l for l in p.read_text(encoding="utf-8").splitlines() if l.startswith("Dialogue:")]
    assert len(lines) == 3
    assert lines[0].startswith("Dialogue: 0,0:00:00.00,0:00:00.30,Default")
    assert "&H0000E5FF" in lines[1] and "did" in lines[1]
    write_ass([], CaptionCfg(), p)
    assert "Dialogue:" not in p.read_text(encoding="utf-8")


def test_hidden_words_are_not_written(tmp_path):
    words = [Word(start=0, end=0.4, word="keep"), Word(start=0.4, end=0.8, word=""),
             Word(start=0.8, end=1.2, word="this")]
    out = tmp_path / "a.ass"
    write_ass(words, CaptionCfg(), out)
    lines = [l for l in out.read_text(encoding="utf-8").splitlines() if l.startswith("Dialogue")]
    assert len(lines) == 2
    assert "keep" in "".join(lines) and "this" in "".join(lines)
