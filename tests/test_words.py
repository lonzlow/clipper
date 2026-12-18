from clipper.models import Transcript, Word
from clipper.words import apply_dictionary, apply_word_fixes, clip_words


def W(s, e, t):
    return Word(start=s, end=e, word=t)


def test_dictionary_multi_word():
    out = apply_dictionary([W(0, .3, "in"), W(.3, .6, "Vice"), W(.6, .9, "Siti.")],
                           {"Vice Siti": "Vice City"})
    assert [(w.word, w.start, w.end) for w in out] == [("in", 0, .3), ("Vice City.", .3, .9)]


def test_dictionary_single_case_insensitive():
    assert apply_dictionary([W(0, 1, "lucya,")], {"Lucya": "Lucia"})[0].word == "Lucia,"


def test_word_fixes_by_start_time():
    out = apply_word_fixes([W(10.0, 10.3, "Lusha"), W(10.3, 10.5, "ran")], {10.005: "Lucia", 99.0: "x"})
    assert [w.word for w in out] == ["Lucia", "ran"]


def test_clip_words_range_and_no_mutation():
    tr = Transcript(backend="t", language="en", duration=10, segments=[],
                    words=[W(0, 1, "a"), W(4.8, 5.4, "b"), W(9, 9.5, "c")])
    out = clip_words(tr, 5.0, 9.0, {}, {4.8: "B"})
    assert [w.word for w in out] == ["B"]
    assert tr.words[1].word == "b"
