"""The installed annotation review server.

One saved spec is re-resolved on every request. Identity is validated against the
freshly resolved figure, every resource stays under the declared root, and writes
go through the shared atomic sidecar API. A rejected request never writes.
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from _server_cases import (
    _post, _request, _serving, _state, label_edit, reset_label, save_label,
)
import finalfigure as ff
from finalfigure import reviewserver
from finalfigure._errors import error_chain
from finalfigure.annotation_overrides import (
    load_all_annotation_positions,
    write_annotation_position,
)
from finalfigure.figureserver import RequestError
from finalfigure.reviewserver import (
    MAX_REQUEST_BYTES,
    ReviewSession,
)
from finalfigure.spec import nodes

ANNOTATION_ID = "model-labels"
MODELS = ("model-a", "model-b", "Solo/0.810")
# Far enough right that the label leaves the 6.5in page, so resolve rejects it.
OFF_PAGE_DX = 400.0


def _figure(
    *,
    annotation_id: str | None,
    overrides: str | None,
    models: tuple[str, ...] = MODELS,
) -> ff.Figure:
    plot = (
        ff.Figure(
            {
                "model": list(models),
                "org": ["Acme", "Beacon", "Cedar"][: len(models)],
                "precision": [0.1, 0.5, 0.9][: len(models)],
                "recall": [0.2, 0.7, 0.4][: len(models)],
            },
            id="review-demo",
        )
        .size(6.5, 4.5, unit="in")
        .add(ff.point(r=3.0), key="model", x="precision", y="recall", color="org")
        .scale(
            x=ff.linear().nice(5),
            y=ff.linear().nice(5),
            color=ff.categorical("org"),
        )
        .guide(axis="x", title="precision")
        .guide(axis="y", title="recall")
        .guide(legend="color")
        .annotate(ff.direct_labels(text="model", id=annotation_id))
    )
    return plot if overrides is None else plot.annotation_overrides(overrides)


def _write_spec(root: Path, plot: ff.Figure) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    path = root / "spec.json"
    path.write_text(json.dumps(plot.to_json(), indent=2), encoding="utf-8")
    return path


def _session(
    tmp_path: Path,
    *,
    annotation_id: str | None = ANNOTATION_ID,
    overrides: str | None = "annotations.json",
    models: tuple[str, ...] = MODELS,
    root: Path | None = None,
) -> ReviewSession:
    spec = _write_spec(
        tmp_path,
        _figure(annotation_id=annotation_id, overrides=overrides, models=models),
    )
    return ReviewSession(spec, root=root)


def _item(state: dict, item_key: str) -> dict:
    matches = [item for item in state["items"] if item["item_key"] == item_key]
    assert len(matches) == 1, matches
    return matches[0]


# --- root confinement --------------------------------------------------------


def test_first_save_creates_nested_sidecar_directory(tmp_path: Path) -> None:
    session = _session(tmp_path, overrides="overrides/annotations.json")
    directory = tmp_path / "overrides"
    assert not directory.exists()
    save_label(session, annotation_id=ANNOTATION_ID, item_key=MODELS[0], dx_pt=2, dy_pt=1)
    pins = load_all_annotation_positions(directory / "annotations.json")
    assert pins[ANNOTATION_ID][MODELS[0]].dx_pt == 2
    assert not list(directory.glob(".finalfigure-review-*"))


def test_absolute_annotation_overrides_is_rejected(tmp_path: Path) -> None:
    outside = tmp_path.parent / "escape.json"

    with pytest.raises(ValueError) as excinfo:
        _session(tmp_path, overrides=str(outside))

    assert "must be relative to the resource root" in error_chain(excinfo.value)


def test_symlinked_annotation_overrides_escape_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    outside.mkdir(parents=True)
    root.mkdir()
    (root / "link").symlink_to(outside, target_is_directory=True)

    with pytest.raises(ValueError) as excinfo:
        _session(root, overrides="link/annotations.json")

    assert "must stay within resource root" in error_chain(excinfo.value)


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="named pipes are POSIX-only")
def test_a_named_pipe_sidecar_is_rejected_without_blocking(tmp_path: Path) -> None:
    spec = _write_spec(
        tmp_path,
        _figure(annotation_id=ANNOTATION_ID, overrides="annotations.json"),
    )
    os.mkfifo(tmp_path / "annotations.json")

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from finalfigure.reviewserver import ReviewSession; "
            "ReviewSession(__import__('sys').argv[1])",
            str(spec),
        ],
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert result.returncode != 0
    assert "must name a regular file" in result.stderr


def test_referenced_data_outside_the_root_is_rejected(tmp_path: Path) -> None:
    plot = ff.Figure(
        ff.RefData(
            path="../pr_scatter.csv",
            sha256="0" * 64,
            format="csv",
            dtypes={"model": "str", "x": "f64", "y": "f64"},
        ),
        id="review-demo",
    ).add(ff.point(), key="model", x="x", y="y")
    spec = _write_spec(tmp_path / "figure", plot)

    with pytest.raises(Exception) as excinfo:
        ReviewSession(spec)

    chain = error_chain(excinfo.value)
    assert "Data path" in chain
    assert "must stay within resource root" in chain


def test_a_composite_spec_is_rejected_with_its_reason(tmp_path: Path) -> None:
    child = _figure(annotation_id=ANNOTATION_ID, overrides=None)
    spec = tmp_path / "spec.json"
    spec.write_text(
        json.dumps(ff.compose([[child]], id="page").to_json(), indent=2),
        encoding="utf-8",
    )

    with pytest.raises(ValueError) as excinfo:
        ReviewSession(spec)

    assert "composite" in str(excinfo.value)


# --- state -------------------------------------------------------------------


@pytest.mark.parametrize(
    "options,reason",
    [({"annotation_id": None}, "no id"), ({"overrides": None}, "annotation_overrides")],
)
def test_read_only_items_cannot_be_saved(tmp_path: Path, options: dict, reason: str) -> None:
    session = _session(tmp_path, **options)
    items = session.payload()["state"]["items"]
    assert items
    for item in items:
        assert not item["editable"]
        assert reason in item["read_only_reason"]
    with pytest.raises(RequestError, match=reason):
        save_label(session, annotation_id=ANNOTATION_ID, item_key="model-a", dx_pt=1, dy_pt=1)
    _sidecar_unchanged(tmp_path)


def test_a_literal_slash_item_key_saves_and_resets_end_to_end(
    tmp_path: Path,
) -> None:
    session = _session(tmp_path)
    key = {"annotation_id": ANNOTATION_ID, "item_key": "Solo/0.810"}
    offset = {"dx_pt": 5.0, "dy_pt": -11.0}

    with _serving(session) as base:
        status, body, _ = _post(f"{base}/save", label_edit(_state(base), **key, **offset))
        assert status == 200, body
        saved = json.loads(body)
        assert _item(saved["state"], "Solo/0.810")["offset"] == offset
        assert 'data-ff-item-key="Solo/0.810"' in saved["svg"]

        edit = label_edit(saved["state"], **key)
        assert _post(f"{base}/reset", {**edit, "expected_offset": None})[0] == 409
        status, body, _ = _post(f"{base}/reset", edit)
        assert status == 200, body

    assert load_all_annotation_positions(tmp_path / "annotations.json") == {}


# --- identity validation -----------------------------------------------------


def _sidecar_unchanged(tmp_path: Path) -> None:
    assert not (tmp_path / "annotations.json").exists()


@pytest.mark.parametrize("changes,reason", [
    ({"annotation_id": "other-labels"}, "other-labels"),
    ({"dx_pt": True}, "dx_pt"),
    ({"dx_pt": OFF_PAGE_DX}, "outside the physical page"),
])
def test_invalid_save_does_not_publish(tmp_path: Path, changes: dict, reason: str) -> None:
    session = _session(tmp_path)
    request = dict(annotation_id=ANNOTATION_ID, item_key="model-a", dx_pt=1.0, dy_pt=0.0)
    with pytest.raises(RequestError, match=reason):
        save_label(session, **{**request, **changes})
    _sidecar_unchanged(tmp_path)
    assert not _item(session.payload()["state"], "model-a")["saved"]
    assert session.payload()["svg"].startswith("<svg")


def test_a_rejected_unrenderable_save_restores_earlier_adjustments(
    tmp_path: Path,
) -> None:
    session = _session(tmp_path)
    save_label(
        session,
        annotation_id=ANNOTATION_ID,
        item_key="model-b",
        dx_pt=2.0,
        dy_pt=3.0,
    )
    before = (tmp_path / "annotations.json").read_bytes()

    with pytest.raises(RequestError):
        save_label(
            session,
            annotation_id=ANNOTATION_ID,
            item_key="model-a",
            dx_pt=OFF_PAGE_DX,
            dy_pt=0.0,
        )

    assert (tmp_path / "annotations.json").read_bytes() == before
    assert _item(session.payload()["state"], "model-b")["saved"] is True


def test_stale_adjustment_can_only_be_removed(tmp_path: Path) -> None:
    path = tmp_path / "annotations.json"
    key = {"annotation_id": ANNOTATION_ID, "item_key": "model-gone"}
    offset = {"dx_pt": 1.0, "dy_pt": 2.0}
    write_annotation_position(path, **key, **offset)
    before = path.read_bytes()
    session = _session(tmp_path)
    state = session.payload()["state"]
    assert state["adjustments"] == [{**key, "child_id": None, "offset": offset, "resolved": False}]
    assert all(item["item_key"] != "model-gone" for item in state["items"])
    with pytest.raises(RequestError, match="model-gone"):
        save_label(session, **key, dx_pt=3, dy_pt=4)
    assert path.read_bytes() == before
    assert reset_label(session, **key)["state"]["adjustments"] == []
    assert load_all_annotation_positions(path) == {}


def test_stale_session_can_only_edit_unchanged_labels(tmp_path: Path) -> None:
    first = _session(tmp_path)
    key = dict(annotation_id=ANNOTATION_ID, item_key="model-a")
    save_label(first, **key, dx_pt=1, dy_pt=2)
    second = ReviewSession(first.spec_path)
    outdated = second.payload()["state"]
    save_label(first, **key, dx_pt=3, dy_pt=4)
    with pytest.raises(RequestError) as reset:
        second.reset(**label_edit(outdated, **key))
    with pytest.raises(RequestError) as save:
        second.save(**label_edit(outdated, **key, dx_pt=7, dy_pt=8))
    assert reset.value.status == save.value.status == 409
    save_label(second, annotation_id=ANNOTATION_ID, item_key="model-b", dx_pt=1, dy_pt=2)
    assert _item(first.payload()["state"], "model-a")["offset"] == {"dx_pt": 3, "dy_pt": 4}


def test_a_page_never_shows_an_old_drawing_beside_a_newer_position(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The page would give the newer position as the one it shows, and replace it."""
    key = dict(annotation_id=ANNOTATION_ID, item_key="model-a")
    first = _session(tmp_path)
    second = ReviewSession(first.spec_path)
    other = label_edit(second.payload()["state"], **key, dx_pt=20.0, dy_pt=5.0)
    real_resolve = reviewserver.resolve

    def _save_after_drawing(*args: object, **options: object) -> object:
        drawing = real_resolve(*args, **options)
        monkeypatch.setattr(reviewserver, "resolve", real_resolve)
        second.save(**other)
        return drawing

    monkeypatch.setattr(reviewserver, "resolve", _save_after_drawing)
    state = first.payload()["state"]
    assert _item(state, "model-a")["offset"] == state["adjustments"][0]["offset"] == {"dx_pt": 20, "dy_pt": 5}


def test_concurrent_saves_of_distinct_items_all_persist(tmp_path: Path) -> None:
    session = _session(tmp_path)
    sidecar = tmp_path / "annotations.json"

    with _serving(session) as base:
        for offset in range(4):
            state = _state(base)
            start = threading.Barrier(len(MODELS))
            failures: list[str] = []

            def _save(
                index: int, model: str, base_offset: int = offset, shown: dict = state,
            ) -> None:
                start.wait(timeout=30)
                status, body, _ = _post(
                    f"{base}/save",
                    label_edit(
                        shown, annotation_id=ANNOTATION_ID, item_key=model,
                        dx_pt=float(index + base_offset), dy_pt=0.0,
                    ),
                )
                if status != 200:
                    failures.append(body)

            threads = [
                threading.Thread(target=_save, args=(index, model))
                for index, model in enumerate(MODELS)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=30)
                assert not thread.is_alive()

            assert failures == []
            stored = load_all_annotation_positions(sidecar)[ANNOTATION_ID]
            assert {key: position.dx_pt for key, position in stored.items()} == {
                model: float(index + offset) for index, model in enumerate(MODELS)
            }


def test_a_rejected_candidate_is_never_visible_to_another_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Validation must not publish an adjustment before it commits."""
    spec = _write_spec(
        tmp_path,
        _figure(annotation_id=ANNOTATION_ID, overrides="annotations.json"),
    )
    writer = ReviewSession(spec)
    observer = ReviewSession(spec)
    edit = label_edit(
        writer.payload()["state"], annotation_id=ANNOTATION_ID, item_key="model-a",
        dx_pt=OFF_PAGE_DX, dy_pt=0.0,
    )
    real_resolve = reviewserver.resolve
    validating = threading.Event()
    release_validation = threading.Event()
    failures: list[Exception] = []
    thread: threading.Thread

    def _pause_candidate(specification, *, root, theme=None):
        if threading.current_thread() is thread:
            validating.set()
            assert release_validation.wait(timeout=30)
        return real_resolve(specification, root=root, theme=theme)

    def _save() -> None:
        try:
            writer.save(**edit)
        except Exception as exc:  # captured for the parent test thread
            failures.append(exc)

    monkeypatch.setattr(reviewserver, "resolve", _pause_candidate)
    thread = threading.Thread(target=_save)
    thread.start()
    try:
        assert validating.wait(timeout=30)
        observed = observer.payload()["state"]
        assert _item(observed, "model-a")["saved"] is False
        assert not (tmp_path / "annotations.json").exists()
    finally:
        release_validation.set()
        thread.join(timeout=30)

    assert not thread.is_alive()
    assert len(failures) == 1
    assert isinstance(failures[0], RequestError)
    assert "not saved" in str(failures[0])
    assert not (tmp_path / "annotations.json").exists()
    assert list(tmp_path.glob(".finalfigure-review-*")) == []


def test_an_edit_made_by_hand_during_a_save_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _session(tmp_path)
    edit = label_edit(session.payload()["state"], annotation_id=ANNOTATION_ID,
                      item_key="model-a", dx_pt=1.0, dy_pt=0.0)
    sidecar = tmp_path / "annotations.json"
    real_resolve = reviewserver.resolve

    def _while_drawing(*args: object, **options: object) -> object:
        write_annotation_position(
            sidecar, annotation_id=ANNOTATION_ID, item_key="model-b", dx_pt=2.0, dy_pt=0.0,
        )
        return real_resolve(*args, **options)

    monkeypatch.setattr(reviewserver, "resolve", _while_drawing)
    with pytest.raises(RequestError, match="changed"):
        session.save(**edit)
    assert list(load_all_annotation_positions(sidecar)[ANNOTATION_ID]) == ["model-b"]


@pytest.mark.parametrize("name", ["spec.script.json", "Spec.SCRIPT.json"])
def test_positions_cannot_be_kept_in_the_copy_of_the_script_spec(tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError, match="script copy"):
        _session(tmp_path, overrides=name)


def test_independent_processes_cannot_lose_sidecar_updates(tmp_path: Path) -> None:
    spec = _write_spec(
        tmp_path,
        _figure(annotation_id=ANNOTATION_ID, overrides="annotations.json"),
    )
    code = (
        "import sys\n"
        "from finalfigure.reviewserver import ReviewSession\n"
        "session = ReviewSession(sys.argv[1])\n"
        "print('ready', flush=True)\n"
        "sys.stdin.readline()\n"
        "session.save(revision=session.payload()['state']['revision'], child_id=None, "
        "annotation_id=sys.argv[2], item_key=sys.argv[3], expected_offset=None, "
        "dx_pt=float(sys.argv[4]), dy_pt=0.0)\n"
    )
    processes = [
        subprocess.Popen(
            [
                sys.executable,
                "-c",
                code,
                str(spec),
                ANNOTATION_ID,
                model,
                str(index + 1),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for index, model in enumerate(MODELS)
    ]
    try:
        for process in processes:
            assert process.stdout is not None
            assert process.stdout.readline().strip() == "ready"
        for process in processes:
            assert process.stdin is not None
            process.stdin.write("go\n")
            process.stdin.flush()
        for process in processes:
            _stdout, stderr = process.communicate(timeout=30)
            assert process.returncode == 0, stderr
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)

    stored = load_all_annotation_positions(tmp_path / "annotations.json")[
        ANNOTATION_ID
    ]
    assert {key: position.dx_pt for key, position in stored.items()} == {
        model: float(index + 1) for index, model in enumerate(MODELS)
    }


def test_sidecar_lock_cannot_escape_through_a_symlink(tmp_path: Path) -> None:
    session = _session(tmp_path)
    outside = tmp_path / "outside.lock"
    outside.write_text("do not touch", encoding="utf-8")
    (tmp_path / "annotations.json.lock").symlink_to(outside)

    with pytest.raises(ValueError, match="lock must not be a symlink"):
        save_label(
            session,
            annotation_id=ANNOTATION_ID,
            item_key="model-a",
            dx_pt=1.0,
            dy_pt=1.0,
        )

    assert outside.read_text(encoding="utf-8") == "do not touch"
    assert not (tmp_path / "annotations.json").exists()


# --- HTTP surface ------------------------------------------------------------


def test_the_shell_escapes_an_unconstrained_figure_id(tmp_path: Path) -> None:
    plot = _figure(annotation_id=ANNOTATION_ID, overrides="annotations.json")
    hostile = plot.spec().clone(id="<script>alert(1)</script>")
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps(nodes.to_json(hostile), indent=2), encoding="utf-8")

    with _serving(ReviewSession(spec)) as base:
        _status, shell, _ctype = _request(f"{base}/")

    assert "<script>alert(1)</script>" not in shell
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in shell


_IDENTITY = {"annotation_id": ANNOTATION_ID, "item_key": "model-a"}
_SAVE = {**_IDENTITY, "dx_pt": 1.0, "dy_pt": 1.0}


@pytest.mark.parametrize("body,reason", [
    (b'{"annotation_id":', "could not parse JSON body"),
    (b'[]', "request body must be a JSON object"),
    ({**_SAVE, "dx_pt": float("nan")}, "NaN"),
    ({**_SAVE, "dx_pt": 10**400}, "dx_pt"),
])
def test_invalid_save_returns_json_and_stays_available(
    tmp_path: Path, body: object, reason: str,
) -> None:
    with _serving(_session(tmp_path)) as base:
        status, response, ctype = _post(f"{base}/save", body)
        assert status == 400 and ctype.startswith("text/plain")
        assert reason in response
        assert _request(f"{base}/")[0] == 200
    _sidecar_unchanged(tmp_path)


def test_http_request_limits_and_content_type(tmp_path: Path) -> None:
    with _serving(_session(tmp_path)) as base:
        edit = label_edit(_state(base), **_SAVE)
        for name in edit:
            # A request that leaves out what the page showed must not skip that check.
            status, body, _ = _post(f"{base}/save", {key: edit[key] for key in edit if key != name})
            assert status == 400 and name in body
        _sidecar_unchanged(tmp_path)

        save = f"{base}/save"
        status, body, _ = _post(save, _SAVE, content_type="text/plain")
        assert status == 415 and "application/json" in body
        status, body, _ = _post(save, {**_SAVE, "pad": "x" * MAX_REQUEST_BYTES})
        assert status == 413 and str(MAX_REQUEST_BYTES) in body
        _sidecar_unchanged(tmp_path)

        status, body, _ = _post(save, edit, content_type="Application/JSON; Charset=UTF-8")
        assert status == 200, body
    saved = load_all_annotation_positions(tmp_path / "annotations.json")
    assert saved[ANNOTATION_ID]["model-a"].dx_pt == 1.0


def test_a_stalled_request_body_does_not_pin_a_handler_forever(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(reviewserver._Handler, "timeout", 0.5)

    with _serving(_session(tmp_path)) as base:
        port = int(base.rsplit(":", 1)[1])
        with socket.create_connection(("127.0.0.1", port), timeout=10) as client:
            client.sendall(
                b"POST /save HTTP/1.1\r\nHost: localhost\r\n"
                b"Content-Type: application/json\r\nContent-Length: 100\r\n\r\n"
                b'{"annotation_id"'
            )
            client.settimeout(10)
            reply = b""
            while chunk := client.recv(4096):
                reply += chunk

        assert reply.startswith(b"HTTP/1.1 408"), reply
        assert b"request body timed out" in reply
        assert _request(f"{base}/")[0] == 200
    _sidecar_unchanged(tmp_path)


def test_a_corrupt_sidecar_reports_its_real_reason_and_the_server_stays_up(
    tmp_path: Path,
) -> None:
    session = _session(tmp_path)
    edit = label_edit(session.payload()["state"], **_SAVE)
    sidecar = tmp_path / "annotations.json"
    sidecar.write_text("{not json", encoding="utf-8")

    with _serving(session) as base:
        status, body, _ = _request(f"{base}/export.svg")
        assert status == 500
        assert "could not read annotation overrides" in body

        status, body, _ = _post(f"{base}/save", edit)
        assert status == 500
        assert "could not read annotation overrides" in body
        assert sidecar.read_text(encoding="utf-8") == "{not json"

        sidecar.unlink()
        assert _request(f"{base}/")[0] == 200


def test_a_download_is_refused_when_the_figure_is_not_the_one_shown(tmp_path: Path) -> None:
    session = _session(tmp_path)
    before = session.payload()["state"]
    with _serving(session) as base:
        assert _request(f"{base}/export.svg?shown={before['shown']}")[0] == 200
        after = session.save(**label_edit(before, **_SAVE))["state"]
        assert after["shown"] != before["shown"]
        for kind in ("svg", "pdf"):
            status, body, _ = _request(f"{base}/export.{kind}?shown={before['shown']}")
            assert status == 409
            assert "Reload the editor" in body
        assert _request(f"{base}/export.svg?shown={after['shown']}")[0] == 200


# --- editor shell ------------------------------------------------------------

def _shell(base: str) -> tuple[str, str]:
    status, body, ctype = _request(f"{base}/")
    assert status == 200, body
    return body, ctype


def _boot(shell: str) -> dict:
    match = re.search(
        r'<script type="application/json" id="ff-view">(.*?)</script>',
        shell,
        re.S,
    )
    assert match is not None, "the shell embeds no boot state"
    return json.loads(match.group(1))


def test_http_reset_recovers_an_unrenderable_startup_pin(tmp_path: Path) -> None:
    spec = _write_spec(
        tmp_path,
        _figure(annotation_id=ANNOTATION_ID, overrides="annotations.json"),
    )
    write_annotation_position(
        tmp_path / "annotations.json",
        annotation_id=ANNOTATION_ID,
        item_key="model-a",
        dx_pt=OFF_PAGE_DX,
        dy_pt=0.0,
    )
    with _serving(ReviewSession(spec)) as base:
        shell, ctype = _shell(base)
        assert ctype == "text/html; charset=utf-8"
        view = _boot(shell)
        state = view["state"]
        assert view["svg"] == ""
        assert "outside the physical page" in state["resolve_error"]
        assert not state["items"]
        assert state["adjustments"] == [{
        "child_id": None,
            **_IDENTITY, "offset": {"dx_pt": OFF_PAGE_DX, "dy_pt": 0.0}, "resolved": False,
        }]
        reset_status, reset_body, _ = _post(
            f"{base}/reset", label_edit(state, **_IDENTITY),
        )

    assert reset_status == 200
    reset = json.loads(reset_body)
    assert "resolve_error" not in reset["state"]
    assert load_all_annotation_positions(tmp_path / "annotations.json") == {}


def test_the_shell_boot_state_cannot_close_its_script_element(
    tmp_path: Path,
) -> None:
    hostile = "a</script><img src=x>"
    with _serving(_session(tmp_path, models=(hostile, "model-b"))) as base:
        shell, _ctype = _shell(base)

    assert "a</script><img src=x>" not in shell
    assert [item["item_key"] for item in _boot(shell)["state"]["items"]] == sorted(
        (hostile, "model-b")
    )


# --- Host header guard ----------------------------------------------------
#
# The server has no authentication, so a page the operator merely visits must
# not be able to drive it. DNS rebinding is the vector that reaches even the
# loopback default: an attacker-controlled domain is pointed at 127.0.0.1 and
# the browser then talks to this server. Rejecting Host values that public DNS
# can resolve closes it, while names public DNS cannot serve stay usable.


@pytest.mark.parametrize("host", ["[::1]", "My-MacBook-Pro.Local", "host.tail1234.ts.net"])
def test_host_guard_admits_names_public_dns_cannot_serve(
    tmp_path: Path, host: str
) -> None:
    with _serving(_session(tmp_path)) as base:
        port = base.rsplit(":", 1)[1]
        status, _body, _ctype = _request(f"{base}/", f"{host}:{port}")

    assert status == 200


@pytest.mark.parametrize("host", ["localhost.attacker.com", "notlocalhost"])
def test_host_guard_rejects_publicly_resolvable_names(
    tmp_path: Path, host: str
) -> None:
    with _serving(_session(tmp_path)) as base:
        port = base.rsplit(":", 1)[1]
        status, body, _ctype = _request(f"{base}/", f"{host}:{port}")

    assert status == 403
    assert host in body


def test_host_guard_rejects_a_save_and_leaves_the_sidecar_untouched(
    tmp_path: Path,
) -> None:
    session = _session(tmp_path)
    sidecar = tmp_path / "annotations.json"
    payload = json.dumps(
        {
            "annotation_id": ANNOTATION_ID,
            "item_key": MODELS[0],
            "dx_pt": 9.0,
            "dy_pt": 9.0,
        }
    ).encode()

    with _serving(session) as base:
        port = base.rsplit(":", 1)[1]
        status, body, _ctype = _request(
            f"{base}/save", f"attacker.com:{port}", data=payload
        )

    assert status == 403
    assert "attacker.com" in body
    assert not sidecar.exists()


def test_host_guard_rejects_a_request_with_no_host_header(tmp_path: Path) -> None:
    # HTTP/1.1 requires Host, so its absence is malformed rather than merely
    # unrecognized, and an unguarded fallback would be the rebinding hole again.
    with _serving(_session(tmp_path)) as base:
        port = int(base.rsplit(":", 1)[1])
        with socket.create_connection(("127.0.0.1", port), timeout=30) as sock:
            sock.sendall(b"GET / HTTP/1.1\r\nConnection: close\r\n\r\n")
            raw = b""
            while chunk := sock.recv(4096):
                raw += chunk

    assert b" 403 " in raw.split(b"\r\n", 1)[0]
