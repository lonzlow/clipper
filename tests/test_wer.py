import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from wer import wer  # noqa: E402


def test_wer():
    assert wer("The car exploded.", "the car exploded") == 0
    assert wer("the red car", "the car") == pytest.approx(1 / 3)
    assert wer("a b", "a b c d") == pytest.approx(1.0)
