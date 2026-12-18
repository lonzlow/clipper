import pytest

from clipper.models import LayoutCfg, SplitCfg, StackedCfg
from clipper.render import build_filter, check_boxes

ST = LayoutCfg(stacked=StackedCfg(top=(1520, 40, 360, 270), bottom=(240, 0, 1440, 1080)),
               split=SplitCfg(top=(100, 140, 800, 800), bottom=(1020, 140, 800, 800)))


def bf(layout, ranges=((1.0, 21.0),), ass="c01.ass", **kw):
    return build_filter(layout, ST, list(ranges), 1920, 1080, 60, 0, ass, "../../../fonts", **kw)


def test_concat_count_and_fades():
    g = bf("center", ranges=[(1, 5), (6, 10), (11, 30)])
    assert "concat=n=3:v=1:a=1" in g
    assert "afade=t=out:st=3.985:d=0.015" in g


def test_layouts():
    assert "scale=1080:634" in bf("stacked")
    assert "scale=1080:1286" in bf("stacked")
    assert "vstack" in bf("stacked")
    assert "scale=1080:960" in bf("split")
    assert "boxblur" in bf("blurfit")
    assert "crop=608:1080:656:0" in bf("center")


def test_subtitles_optional_and_draft():
    assert "subtitles=c01.ass:fontsdir=../../../fonts" in bf("center")
    assert "subtitles" not in bf("center", ass=None)
    assert "scale=540:960" in bf("center", draft=True)
    assert "fps=60" in bf("center")


def test_check_boxes_rejects_box_outside_source():
    with pytest.raises(ValueError, match=r"layout\.stacked\.top box .* exceeds source 1280x720"):
        check_boxes("stacked", ST, 1280, 720)
    with pytest.raises(ValueError, match="layout.split is not configured"):
        check_boxes("split", LayoutCfg(), 1920, 1080)
