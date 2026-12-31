"""File matching and path safety of ``finalfigure compare``."""

from __future__ import annotations

import http.client
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from finalfigure.cli import main
from finalfigure.compareserver import Comparison, match_figures, outline
from finalfigure.figureserver import make_server

SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>'


@pytest.fixture
def folders(tmp_path: Path) -> tuple[Path, Path]:
    old, new = tmp_path / "old", tmp_path / "new"
    for folder in (old, new):
        folder.mkdir()
        for name in ("figure-10.svg", "figure-2.svg", "figure-2a.svg", "a & <b> #1%.svg"):
            (folder / name).write_text(SVG, encoding="utf-8")
        (folder / "notes.txt").write_text("private", encoding="utf-8")
        (folder / "folder.svg").mkdir()
    (old / "figure-3.svg").write_text(SVG, encoding="utf-8")
    (new / "figure-4.SVG").write_text(SVG, encoding="utf-8")
    (tmp_path / "secret.svg").write_text("secret", encoding="utf-8")
    return old, new


@pytest.fixture
def port(folders: tuple[Path, Path]) -> Iterator[int]:
    httpd = make_server(Comparison(*folders))
    thread = threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True)
    thread.start()
    yield httpd.server_address[1]
    httpd.shutdown()
    thread.join(timeout=5)
    httpd.server_close()


def _get(port: int, path: str, *, host: str = "localhost", method: str = "GET") -> tuple[int, str]:
    # http.client sends the path as written, where a URL library may tidy it first.
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.request(method, path, headers={"Host": host})
    response = connection.getresponse()
    body = response.read().decode("utf-8")
    connection.close()
    return response.status, body


def test_figures_match_by_filename_in_natural_order(folders: tuple[Path, Path]) -> None:
    matches = match_figures(*folders)

    assert matches.both == ["a & <b> #1%.svg", "figure-2.svg", "figure-2a.svg", "figure-10.svg"]
    assert matches.only_old == ["figure-3.svg"]
    assert matches.only_new == ["figure-4.SVG"]


def test_main_figures_come_first_and_hold_their_panels() -> None:
    names = ["extended-data-1", "extended-data-1a", "figure-10", "figure-2", "figure-2-b", "figure-2.1", "Figure-2A",
             "figure-3a", "figure-s1", "supplementary-figure-1", "speed-4"]

    found = outline({f"{name}.svg" for name in names})

    assert {Path(figure).stem: "".join(panels.values()) for figure, panels in found.items()} == {
        "figure-2": "ab", "figure-2.1": "", "figure-3a": "", "figure-10": "", "speed-4": "",
        "extended-data-1": "a", "figure-s1": "", "supplementary-figure-1": "",
    }
    assert [Path(figure).stem for figure in found] == [
        "figure-2", "figure-2.1", "figure-3a", "figure-10", "speed-4",
        "extended-data-1", "figure-s1", "supplementary-figure-1",
    ]


def test_page_lists_unmatched_files_and_escapes_names(port: int) -> None:
    status, page = _get(port, "/")

    assert status == 200
    assert "<dt>Only in old (1)</dt><dd><ul><li>figure-3.svg</li></ul></dd>" in page
    assert "<dt>Only in new (1)</dt><dd><ul><li>figure-4.SVG</li></ul></dd>" in page
    assert 'href="/old/a%20%26%20%3Cb%3E%20%231%25.svg"' in page
    assert "<b>" not in page


def test_a_reload_finds_new_files(port: int, folders: tuple[Path, Path]) -> None:
    (folders[1] / "figure-3.svg").write_text(SVG, encoding="utf-8")

    assert 'id="figure-3.svg"' in _get(port, "/")[1]


def test_matched_figures_are_served(port: int) -> None:
    assert _get(port, "/old/figure-2.svg") == (200, SVG)
    assert _get(port, "/new/a%20%26%20%3Cb%3E%20%231%25.svg") == (200, SVG)


def test_a_script_inside_a_figure_cannot_run(port: int) -> None:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.request("GET", "/old/figure-2.svg")
    policy = connection.getresponse().headers["Content-Security-Policy"]
    connection.close()
    assert policy.startswith("sandbox; default-src 'none';")


@pytest.mark.parametrize(
    "path",
    [
        "/old/figure-3.svg",
        "/new/figure-4.SVG",
        "/old/notes.txt",
        "/old/folder.svg",
        "/old/../secret.svg",
        "/old/%2e%2e/secret.svg",
        "/old/..%2fsecret.svg",
        "/old//etc/passwd",
        "/other/figure-2.svg",
        "/figure-2.svg",
        "/old/",
    ],
)
def test_nothing_else_is_served(port: int, path: str) -> None:
    status, body = _get(port, path)

    assert status == 404
    assert body.startswith("no matched figure at ")


def test_a_link_out_of_the_folder_is_refused(port: int, folders: tuple[Path, Path]) -> None:
    old, new = folders
    (old / "figure-4.SVG").symlink_to(old.parent / "secret.svg")

    status, body = _get(port, "/old/figure-4.SVG")

    assert status == 403
    assert "links to a file outside" in body


@pytest.mark.parametrize(
    ("host", "status"),
    [
        ("127.0.0.1:8767", 200),
        ("[::1]:8767", 200),
        ("studio:8767", 200),
        ("studio.example.ts.net", 200),
        ("example.com:8767", 403),
        ("example.com.", 403),
        ("", 403),
    ],
)
def test_public_host_names_are_refused(port: int, host: str, status: int) -> None:
    assert _get(port, "/", host=host)[0] == status


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE"])
def test_the_server_only_reads(port: int, method: str) -> None:
    assert _get(port, "/old/figure-2.svg", method=method)[0] == 501


def test_a_missing_folder_is_reported(
    folders: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    missing = folders[0].parent / "missing"

    assert main(["compare", str(folders[0]), str(missing)]) == 1
    assert f"{missing} is not a folder" in capsys.readouterr().err
