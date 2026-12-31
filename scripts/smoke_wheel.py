"""Exercise the installed finalfigure through its public API and its commands.

``release_check.py`` runs this once from the source tree and once from a clean install,
then compares everything it writes. What a drawing should look like is the test suite's
job; this shows that the installed package holds every file and draws the same.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import runpy
import subprocess
import sys
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.metadata import metadata, version
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path

import finalfigure as ff

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "gallery" / "everyday"
SUFFIX = ".exe" if sys.platform == "win32" else ""


def _distribution_metadata() -> dict[str, object]:
    dist = metadata("finalfigure")
    return {
        "name": dist["Name"],
        "summary": dist["Summary"],
        "license_expression": dist["License-Expression"],
        "requires_python": dist["Requires-Python"],
        "keywords": sorted(word.strip() for word in dist["Keywords"].split(",")),
        "classifiers": sorted(dist.get_all("Classifier")),
        "project_urls": sorted(dist.get_all("Project-URL")),
        "description_sha256": _sha(dist.get_payload().encode()),
    }


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _package_files(folder: Traversable, prefix: str = "") -> Iterator[tuple[str, str]]:
    """Every packaged file and its hash. ``fixtures`` stays in the repository."""
    for item in folder.iterdir():
        if item.name in ("__pycache__", "fixtures", ".DS_Store"):
            continue
        if item.is_dir():
            yield from _package_files(item, f"{prefix}{item.name}/")
        else:
            yield prefix + item.name, _sha(item.read_bytes())


def _labelled_scatter() -> ff.FigureBuilder:
    """Points whose labels the editor can move."""
    data = {"model": ["a", "b", "c"], "x": [0.1, 0.5, 0.9], "y": [0.2, 0.7, 0.4]}
    return (
        ff.Figure(data, id="labels")
        .add(ff.point(), key="model", x="x", y="y")
        .annotate(ff.direct_labels(text="model", id="names"))
        .annotation_overrides("annotations.json")
    )


def _dated_line() -> ff.FigureBuilder:
    days = ["2024-01-01", "2024-02-01", "2024-03-01"]
    return (
        ff.Figure({"id": days, "day": days, "value": [1.0, 3.0, 2.0], "arm": ["A", "A", "A"]}, id="dates")
        .add(ff.line(), key="id", x="day", y="value", color="arm")
        .scale(
            x=ff.temporal(domain=[days[0], days[2]], ticks=days, tick_labels=["Jan", "Feb", "Mar"]),
            y=ff.linear(domain=[0, 4], ticks=[0, 2, 4], tick_labels=["0", "2", "4"]),
            color=ff.categorical("arm", levels=["A"], range=["#2563eb"]),
        )
        .guide(axis="x", title="day").guide(axis="y", title="value").guide(legend="color")
    )


def _plots() -> dict[str, ff.FigureBuilder | ff.ComposeBuilder | ff.PageBuilder]:
    plots = {path.stem: runpy.run_path(str(path))["plot"] for path in sorted(EXAMPLES.glob("*.py"))}
    line = ff.Figure({"x": [0, 1, 2], "y": [1.0, 2.0, 1.5]}, id="line").add(ff.line(), x="x", y="y")
    return {
        **plots,
        "dates": _dated_line(),
        "labels": _labelled_scatter(),
        "compose": ff.compose([[line, plots["bars"]]], id="compose", labels="A"),
        "page": ff.page(size="letter", margins=0.75, labels="A", id="page").row(
            [_labelled_scatter(), line], widths=["half-width", "half-width"], height=3.0, gap=0.5,
        ),
    }


def _run(*command: object) -> str:
    result = subprocess.run([str(part) for part in command], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout


@contextmanager
def _serving(cli: Path, command: str, *arguments: object) -> Iterator[str]:
    process = subprocess.Popen(
        [str(cli), command, *map(str, arguments), "--port", "0"], stderr=subprocess.PIPE, text=True,
    )
    try:
        assert process.stderr is not None
        banner = process.stderr.readline()
        assert f"finalfigure {command}: http://127.0.0.1:" in banner, banner
        yield banner.split()[2]
    finally:
        process.terminate()
        process.wait(timeout=60)


def _read(url: str, body: object = None) -> str:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8")


def _smoke_commands(cli: Path, plots: dict, suffixes: list[str]) -> None:
    for command in ([cli], [cli.with_name(f"ff{SUFFIX}")], [sys.executable, "-m", "finalfigure"]):
        assert _run(*command, "--version").strip() == f"finalfigure {ff.__version__}"
    for name in ("labels", "compose", "page"):
        spec = plots[name].save_spec("specs")
        for suffix in suffixes:
            _run(cli, "render", spec, "-o", f"cli{suffix}")
            assert Path(f"cli{suffix}").read_bytes() == Path(f"{name}{suffix}").read_bytes()

    for folder in _run(cli, "skill", "--project").splitlines():
        assert Path(folder, "guides", "figure.md").is_file()

    label = {"child_id": "labels", "annotation_id": "names", "item_key": "a"}
    with _serving(cli, "review", Path("specs", "page", "spec.json")) as url:
        page = _read(url)
        assert 'data-ff-editable=\\"translate\\"' in page
        label["revision"] = json.loads(page.partition(' id="ff-view">')[2].partition("</script>")[0])["state"]["revision"]
        offset = {"dx_pt": 5.0, "dy_pt": -4.0}
        saved = json.loads(_read(f"{url}save", {**label, **offset, "expected_offset": None}))
        assert saved["state"]["adjustments"][0]["offset"] == offset
        reset = json.loads(_read(f"{url}reset", {**label, "expected_offset": offset}))
        assert reset["state"]["adjustments"] == []

    drawing = Path("labels.svg").read_text(encoding="utf-8")
    for folder in ("old", "new"):
        Path(folder).mkdir()
        Path(folder, "figure-1.svg").write_text(drawing, encoding="utf-8")
    Path("captions.md").write_text("## Figure 1\n\n**Fig. 1 | Smoke.** Text.\n", encoding="utf-8")
    with _serving(cli, "compare", "old", "new") as url:
        assert "OffscreenCanvas" in _read(url)
        assert _read(f"{url}new/figure-1.svg") == drawing
    with _serving(cli, "assemble", "old", "--captions", "captions.md") as url:
        assert "Smoke." in _read(url)
        assert _read(f"{url}figures/figure-1.svg") == drawing


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("out_dir", type=Path)
    parser.add_argument("--expected-prefix", type=Path)
    parser.add_argument("--png", action="store_true", help="also draw with finalfigure[png]")
    args = parser.parse_args()
    if args.expected_prefix is not None:
        Path(ff.__file__).resolve().relative_to(args.expected_prefix.resolve())
        assert not files("finalfigure").joinpath("fixtures").is_dir()
        if not args.png:
            try:
                _labelled_scatter().to_png()
            except RuntimeError as error:
                assert "finalfigure[png]" in str(error)
            else:
                raise AssertionError("PNG export should need finalfigure[png]")
    assert ff.__version__ == version("finalfigure")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    os.chdir(args.out_dir)
    suffixes = [".svg", ".pdf", ".html", *([".png"] if args.png else [])]
    plots = _plots()
    for name, plot in plots.items():
        for suffix in suffixes:
            plot.savefig(f"{name}{suffix}")
    _smoke_commands(Path(sys.executable).with_name(f"finalfigure{SUFFIX}"), plots, suffixes)

    print(json.dumps({
        "version": ff.__version__,
        "metadata": _distribution_metadata(),
        "files": dict(sorted(_package_files(files("finalfigure")))),
    }))


if __name__ == "__main__":
    main()
