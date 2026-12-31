"""Packaged and custom font faces, and the errors when one is missing."""

from __future__ import annotations

from importlib.resources import files

import pytest

from finalfigure.fonts import FaceSet, ValidatedFace, inter_static


def _custom_faces() -> FaceSet:
    return FaceSet("Review Sans", {
        weight: ValidatedFace("Review Sans", weight, f"ReviewSans-{name}", "", inter_static(weight))
        for weight, name in ((400, "Regular"), (700, "Bold"))
    })


def test_packaged_inter_has_four_weights_and_its_license() -> None:
    assert inter_static() == inter_static(400)
    assert len({inter_static(weight) for weight in (400, 500, 600, 700)}) == 4
    with pytest.raises(ValueError, match="unsupported Inter weight"):
        inter_static(450)
    terms = files("finalfigure").joinpath("assets", "fonts", "OFL.txt").read_text(encoding="utf-8")
    assert "Copyright (c) 2016 The Inter Project Authors" in terms
    assert "SIL OPEN FONT LICENSE Version 1.1" in terms


def test_custom_face_set_selects_bytes_and_names_by_weight() -> None:
    faces = _custom_faces()
    assert faces.weights() == (400, 700)
    assert faces.regular == inter_static()
    assert faces.at(700) == inter_static(700)
    assert faces.ps_name(700) == "ReviewSans-Bold"
    with pytest.raises(ValueError, match=r"declared weights: \[400, 700\]"):
        faces.at(600)
