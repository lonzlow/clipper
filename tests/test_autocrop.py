import pytest

from clipper.autocrop import (
    PANEL_ASPECT, box_around, center_box, decide, panel_box, sample_frames,
)

SRC_W, SRC_H = 1920, 1080


def face(cx, cy=0.4, w=0.2):
    return (cx, cy, w)


def test_no_frames_gives_none():
    assert decide([]).mode == "none"


def test_one_face_in_most_frames_is_center():
    p = decide([[face(0.3)], [face(0.31)], [face(0.29)], []])
    assert p.mode == "center" and p.faces[0][0] == pytest.approx(0.3)


def test_largest_face_is_the_speaker_when_faces_are_close():
    p = decide([[face(0.45, w=0.05), face(0.55, w=0.25)]] * 4)
    assert p.mode == "center" and p.faces[0][0] == pytest.approx(0.55)


def test_two_people_far_apart_is_split():
    frames = [[face(0.2), face(0.8)] for _ in range(5)]
    p = decide(frames)
    assert p.mode == "split"
    assert p.faces[0][0] == pytest.approx(0.2) and p.faces[1][0] == pytest.approx(0.8)


def test_two_faces_close_together_is_not_split():
    frames = [[face(0.45), face(0.55)] for _ in range(5)]
    assert decide(frames).mode == "center"


def test_few_faces_is_none():
    assert decide([[], [], [], [face(0.5)], []]).mode == "none"


def test_center_box_is_9x16_and_inside_the_frame():
    x, y, w, h = center_box(face(0.99), SRC_W, SRC_H)
    assert h == SRC_H and w == round(SRC_H * 9 / 16)
    assert 0 <= x and x + w <= SRC_W


def test_boxes_stay_inside_frame_when_face_is_at_edge():
    for f in (face(0.0, 0.0), face(1.0, 1.0)):
        for box in (box_around(f, SRC_W, SRC_H, 600, 400), panel_box(f, SRC_W, SRC_H, PANEL_ASPECT)):
            x, y, w, h = box
            assert x >= 0 and y >= 0 and x + w <= SRC_W and y + h <= SRC_H


def test_panel_box_has_panel_aspect():
    x, y, w, h = panel_box(face(0.5, 0.5), SRC_W, SRC_H, PANEL_ASPECT)
    assert abs(w / h - PANEL_ASPECT) < 0.01


def test_sample_frames_reads_real_video(lavfi_video):
    video = lavfi_video("sample.mp4", seconds=3)
    frames = sample_frames(video, 0.0, 3.0, 640, 360)
    assert frames.ndim == 3 and frames.shape[0] >= 2 and frames.shape[2] == 480
