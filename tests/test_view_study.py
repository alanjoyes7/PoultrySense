"""Small regression checks for the validation-only model14 view study."""

from vision.view_study import fuse


def candidate(view, score, egg=False):
    return {
        "view": view,
        "score": score,
        "egg": egg,
        "x": 0.25,
        "y": 0.25,
        "w": 0.5,
        "h": 0.5,
        "cx": 0.5,
        "cy": 0.5,
    }


def test_support_must_come_from_distinct_views_of_same_class():
    proposals = [candidate(0, 0.91), candidate(0, 0.81), candidate(1, 0.8, True)]
    assert fuse(proposals, 2, 2, 0.5) == []
    proposals.append(candidate(1, 0.9))
    result = fuse(proposals, 2, 2, 0.5)
    assert len(result) == 1 and not result[0]["egg"]


def test_baseline_uses_original_view_and_camera_cutoffs():
    assert not fuse([candidate(0, 0.35), candidate(1, 0.9)], 1, 1, 1)
    assert not fuse([candidate(0, 0.24, True)], 1, 1, 1)
    result = fuse([candidate(0, 0.25, True), candidate(0, 0.36)], 1, 1, 1)
    assert [item["egg"] for item in result] == [False, True]
