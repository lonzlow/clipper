import pytest

from clipper.timecode import fmt, parse


def test_parse_formats():
    assert parse("00:12:34.5") == 754.5
    assert parse("12:34") == 754.0
    assert parse("1:02:03") == 3723.0
    assert parse("34.25") == 34.25
    assert parse(754.5) == 754.5
    assert parse(10) == 10.0


@pytest.mark.parametrize("bad", ["abc", "00:61:00", "-5", "1:2:3:4", "", True])
def test_parse_rejects(bad):
    with pytest.raises(ValueError):
        parse(bad)


def test_fmt():
    assert fmt(754.5) == "00:12:34.50"
    assert fmt(3723) == "01:02:03.00"
    assert fmt(59.999) == "00:01:00.00"
    assert parse(fmt(5423.37)) == pytest.approx(5423.37)
