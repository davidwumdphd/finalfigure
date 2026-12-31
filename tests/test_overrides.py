"""Legacy label adjustment files."""

import json

import pytest

from finalfigure.labels.overrides import LabelOverride, load_overrides


def test_load_overrides_ignores_m2_sections(tmp_path):
    """params/props are ignored silently; defaults filled for dx/dy/pin."""
    path = tmp_path / "overrides.json"
    path.write_text(
        json.dumps({
            "params": {"theme": "x"},
            "props": {"y": 1},
            "labels": {"k": {"dx": 2.0}},
        }),
        encoding="utf-8",
    )
    out = load_overrides(str(path))
    assert out == {"k": LabelOverride(dx=2.0, dy=0.0, pin=False)}


@pytest.mark.parametrize(
    ("labels", "problem"),
    [
        ('{"a": {"pin": "false"}}', "pin must be true or false, got 'false'"),
        ('{"a": {"dx": "3"}}', "dx must be a finite number"),
        ('{"a": {"dx": NaN}}', "NaN"),
        ('{"a": {"dx": 1}, "a": {"dx": 2}}', "duplicate JSON key 'a'"),
    ],
)
def test_damaged_label_file_is_rejected(tmp_path, labels, problem) -> None:
    path = tmp_path / "labels.json"
    path.write_text('{"labels": %s}' % labels)
    with pytest.raises(ValueError, match=problem):
        load_overrides(str(path))
