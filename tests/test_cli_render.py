"""Installed-safe CLI rendering from persisted JSON specs."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

import finalfigure as ff
import finalfigure.cli as cli_module
from finalfigure import _atomic
from _fontfactory import build_test_font
from finalfigure.cli import main
from finalfigure.resolve import ResolveError
from finalfigure.resolve.direct_labels import _load_pins


_CSV = b"x,y,series\n0,1,A\n1,2.5,A\n2,2,A\n"


def _plot(data: ff.RefData | None = None) -> ff.FigureBuilder:
    source = data or {"x": [0, 1, 2], "y": [1, 2.5, 2], "series": ["A"] * 3}
    return ff.Figure(source, id="cli-plot").add(ff.point(), x="x", y="y", color="series")


def _referenced(path: str = "data.csv") -> ff.FigureBuilder:
    return _plot(ff.RefData(
        path=path, sha256=hashlib.sha256(_CSV).hexdigest(), format="csv",
        dtypes={"x": "f64", "y": "f64", "series": "str"},
    ))


def _page(plot: ff.FigureBuilder) -> ff.PageBuilder:
    return ff.page(size="letter", margins=0.75, unit="in").row(
        [plot], widths=["half-width"], height=3.0
    )


@pytest.mark.parametrize("suffix, page", [
    ("svg", False), ("pdf", True), ("png", False), ("html", True),
])
def test_render_matches_public_export_from_another_working_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    suffix: str, page: bool,
) -> None:
    plot = _page(_referenced()) if page else _plot()
    spec_path = plot.save_spec(tmp_path / "specs")
    root = spec_path.parent
    if page:
        (root / "data.csv").write_bytes(_CSV)
    monkeypatch.chdir(tmp_path)
    output = tmp_path / f"rendered.{suffix}"
    options = ["--dpi", "72"] if suffix == "png" else []
    assert main(["render", str(spec_path), "-o", str(output), *options]) == 0
    captured = capsys.readouterr()
    assert captured.out == f"{output}\n" and not captured.err
    export = {"svg": plot.to_svg, "pdf": plot.to_pdf, "html": plot.to_html}
    expected = plot.to_png(root=root, dpi=72) if suffix == "png" else export[suffix](root=root)
    assert output.read_bytes() == (expected.encode() if isinstance(expected, str) else expected)


def test_render_rejects_dpi_for_vector_output(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    spec_path = _plot().save_spec(tmp_path / "specs")
    output = tmp_path / "rendered.svg"

    assert main(
        ["render", str(spec_path), "-o", str(output), "--dpi", "144"]
    ) == 1

    assert "--dpi is only supported for .png" in capsys.readouterr().err
    assert not output.exists()


def test_explicit_refdata_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    plot = _referenced()
    spec_path = plot.save_spec(tmp_path / "specs")
    root = tmp_path / "data-root"
    root.mkdir(exist_ok=True)
    (root / "data.csv").write_bytes(_CSV)
    monkeypatch.chdir(tmp_path)
    output = tmp_path / "out.svg"
    options = ["--root", str(root)]
    assert main(["render", str(spec_path), "-o", str(output), *options]) == 0
    assert output.read_text(encoding="utf-8") == plot.to_svg(root=root)


def test_hash_mismatch_reports_cause_and_writes_no_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    spec_path = _referenced().save_spec(tmp_path / "specs")
    (spec_path.parent / "data.csv").write_bytes(_CSV + b"3,3,B\n")
    output = tmp_path / "mismatch.svg"
    output.write_bytes(b"existing-output")

    assert main(["render", str(spec_path), "-o", str(output)]) == 1

    stderr = capsys.readouterr().err
    assert "while building tables" in stderr
    assert "declared sha256" in stderr
    assert "Traceback" not in stderr
    assert output.read_bytes() == b"existing-output"


@pytest.mark.parametrize(("filename", "content", "message"), [
    ("spec.json", "{", "Expecting property name"),
    ("spec.json", '{"version": 999}', "spec.json version 999"),
])
def test_invalid_specs_fail_cleanly(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    filename: str,
    content: str,
    message: str,
) -> None:
    spec_path = tmp_path / filename
    spec_path.write_text(content, encoding="utf-8")
    output = tmp_path / "invalid.svg"

    assert main(["render", str(spec_path), "-o", str(output)]) == 1

    stderr = capsys.readouterr().err
    assert message in stderr
    assert "Traceback" not in stderr
    assert not output.exists()


def test_unsupported_output_suffix_writes_no_file(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    spec_path = _plot().save_spec(tmp_path / "specs")
    output = tmp_path / "figure.webp"

    assert main(["render", str(spec_path), "-o", str(output)]) == 1

    stderr = capsys.readouterr().err
    assert "expected .svg, .pdf, .png, or .html" in stderr
    assert not output.exists()


@pytest.mark.parametrize("escape_kind", ["parent", "absolute", "symlink"])
def test_refdata_cannot_escape_resource_root(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    escape_kind: str,
) -> None:
    spec_root = tmp_path / "specs" / "cli-plot"
    spec_root.mkdir(parents=True)
    outside = spec_root.parent / "outside.csv"
    outside.write_bytes(_CSV)
    if escape_kind == "parent":
        reference = "../outside.csv"
        message = "must stay within resource root"
    elif escape_kind == "absolute":
        reference = str(outside)
        message = "must be relative to the resource root"
    else:
        link = spec_root / "linked.csv"
        try:
            link.symlink_to(outside)
        except OSError as exc:
            pytest.skip(f"symlinks unavailable: {exc}")
        reference = "linked.csv"
        message = "must stay within resource root"
    plot = _referenced(reference)
    spec_path = plot.save_spec(tmp_path / "specs")
    output = tmp_path / f"{escape_kind}.svg"

    assert main(["render", str(spec_path), "-o", str(output)]) == 1

    stderr = capsys.readouterr().err
    assert "RefData path" in stderr
    assert message in stderr
    assert not output.exists()

    with pytest.raises(ResolveError) as exc_info:
        plot.resolve(root=spec_root)
    assert message in str(exc_info.value.__cause__)


def test_refdata_must_be_a_regular_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    spec_path = _referenced().save_spec(tmp_path / "specs")
    (spec_path.parent / "data.csv").mkdir()
    output = tmp_path / "directory.svg"

    assert main(["render", str(spec_path), "-o", str(output)]) == 1

    assert "must name a regular file" in capsys.readouterr().err
    assert not output.exists()


@pytest.mark.parametrize("shared", [True, False])
def test_overrides_cannot_escape_resource_root(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], shared: bool,
) -> None:
    path = "../outside.json"
    if shared:
        plot = _plot().annotation_overrides(path)
    else:
        annotation = ff.direct_labels(text="series", overrides=path)
        with pytest.raises(ValueError, match="must stay within resource root"):
            _load_pins(annotation, tmp_path / "root")
        plot = _plot().annotate(annotation)
    spec_path = plot.save_spec(tmp_path / "specs")
    output = tmp_path / "overrides.svg"
    assert main(["render", str(spec_path), "-o", str(output)]) == 1
    stderr = capsys.readouterr().err
    assert ("Annotation overrides path" if shared else "DirectLabel overrides path") in stderr
    assert "must stay within resource root" in stderr
    assert not output.exists()


def test_direct_label_overrides_must_be_a_regular_file(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    (root / "overrides.json").mkdir(parents=True)
    annotation = ff.direct_labels(
        text="series",
        overrides="overrides.json",
    )

    with pytest.raises(ValueError, match="must name a regular file"):
        _load_pins(annotation, root)


@pytest.mark.parametrize("kind", ["data", "page", "compose", "font", "pins"])
def test_output_cannot_overwrite_resources(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], kind: str,
) -> None:
    resource = tmp_path / "protected.svg"
    if kind == "font":
        raw = build_test_font()
        resource.write_bytes(raw)
        plot = _plot().font(resource, root=tmp_path)
    elif kind == "pins":
        raw = b'{"version":1,"annotations":{}}'
        plot = _plot().annotation_overrides(resource.name)
    else:
        raw = _CSV
        plot = _referenced(resource.name)
        if kind == "page":
            plot = _page(plot)
        elif kind == "compose":
            plot = ff.compose([[plot]])
    spec_path = plot.save_spec(tmp_path / "specs")
    if kind == "pins":
        resource = spec_path.parent / resource.name
    resource.write_bytes(raw)
    assert main(["render", str(spec_path), "--root", str(tmp_path), "-o", str(resource)]) == 1
    assert "must not overwrite the spec or a referenced resource" in capsys.readouterr().err
    with pytest.raises(ValueError, match="must not overwrite"):
        plot.savefig(resource, root=tmp_path)
    assert resource.read_bytes() == raw


def test_output_cannot_alias_the_spec(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    spec_path = _plot().save_spec(tmp_path / "specs")
    original = spec_path.read_bytes()
    alias = tmp_path / "spec-alias.svg"
    try:
        os.link(spec_path, alias)
    except OSError as exc:
        pytest.skip(f"hard links unavailable: {exc}")

    assert main(["render", str(spec_path), "-o", str(alias)]) == 1

    assert "must not overwrite the spec or a referenced resource" in (
        capsys.readouterr().err
    )
    assert spec_path.read_bytes() == original


def test_output_symlinks_are_rejected(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    spec_path = _plot().save_spec(tmp_path / "specs")
    original = spec_path.read_bytes()
    alias = tmp_path / "spec-alias.svg"
    try:
        alias.symlink_to(spec_path)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable: {exc}")

    assert main(["render", str(spec_path), "-o", str(alias)]) == 1

    assert "output path must not be a symlink" in capsys.readouterr().err
    assert spec_path.read_bytes() == original


def test_atomic_write_failure_preserves_existing_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    spec_path = _plot().save_spec(tmp_path / "specs")
    output = tmp_path / "existing.svg"
    output.write_bytes(b"existing-output")

    def fail(_descriptor: int) -> None:
        raise OSError("simulated write failure")

    monkeypatch.setattr(_atomic.os, "fsync", fail)

    assert main(["render", str(spec_path), "-o", str(output)]) == 1

    assert "simulated write failure" in capsys.readouterr().err
    assert output.read_bytes() == b"existing-output"
    assert not list(tmp_path.glob(".finalfigure-*.tmp"))


def test_missing_output_directory_fails_before_render(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    spec_path = _plot().save_spec(tmp_path / "specs")
    output = tmp_path / "missing" / "output.svg"

    def unexpected_render(*_args: object, **_kwargs: object) -> bytes:
        raise AssertionError("render should not run")

    monkeypatch.setattr(cli_module, "_render_payload", unexpected_render)

    assert main(["render", str(spec_path), "-o", str(output)]) == 1

    assert "output directory does not exist" in capsys.readouterr().err
    assert not output.exists()


def test_spec_symlink_uses_link_name_and_directory(
    tmp_path: Path,
) -> None:
    plot = _referenced()
    target = plot.save_spec(tmp_path / "target")
    link_root = tmp_path / "linked"
    link_root.mkdir()
    link = link_root / "linked.json"
    try:
        link.symlink_to(target)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable: {exc}")
    (link_root / "data.csv").write_bytes(_CSV)
    output = tmp_path / "linked.svg"

    assert main(["render", str(link), "-o", str(output)]) == 0

    assert output.read_text(encoding="utf-8") == plot.to_svg(root=link_root)
