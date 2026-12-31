"""Review command startup and resource confinement."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

import finalfigure as ff
from _server_cases import _state
from finalfigure import reviewserver
from finalfigure.cli import main


def _write_spec(directory: Path) -> Path:
    return (
        ff.Figure(
            {
                "model": ["model-a", "model-b", "Solo/0.810"],
                "org": ["Acme", "Beacon", "Cedar"],
                "precision": [0.1, 0.5, 0.9],
                "recall": [0.2, 0.7, 0.4],
            },
            id="cli-review-demo",
        )
        .size(6.5, 4.5, unit="in")
        .add(ff.point(), key="model", x="precision", y="recall", color="org")
        .scale(color=ff.categorical("org"))
        .guide(legend="color")
        .annotate(ff.direct_labels(text="model", id="model-labels"))
        .annotation_overrides("annotations.json")
        .save_spec(directory)
    )


@pytest.fixture
def no_bind(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail loudly instead of binding a socket when a rejection is expected."""

    def _refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("the review server bound a socket after a rejection")

    monkeypatch.setattr(reviewserver, "make_server", _refuse)


def test_review_rejects_a_symlinked_override_escape(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    no_bind: None,
) -> None:
    spec = _write_spec(tmp_path / "project")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "annotations.json").write_text("{}", encoding="utf-8")
    (spec.parent / "annotations.json").symlink_to(outside / "annotations.json")

    assert main(["review", str(spec)]) == 1

    error = capsys.readouterr().err
    assert error.startswith("finalfigure: could not review ")
    assert "Annotation overrides" in error


def test_python_dash_m_review_serves_and_stops(tmp_path: Path) -> None:
    spec = _write_spec(tmp_path)

    process = subprocess.Popen(
        [sys.executable, "-m", "finalfigure", "review", str(spec), "--port", "0"],
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert process.stderr is not None
        banner = process.stderr.readline()
        assert "finalfigure review: http://127.0.0.1:" in banner, banner
        base = banner.split()[2].rstrip("/")

        state = _state(base)
        assert {item["item_key"] for item in state["items"]} == {
            "model-a",
            "model-b",
            "Solo/0.810",
        }
    finally:
        process.terminate()
        process.wait(timeout=30)
