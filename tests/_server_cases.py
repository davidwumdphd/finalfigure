"""Loopback HTTP helpers for review session tests."""

import json
import re
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager

from finalfigure.reviewserver import ReviewSession, make_server


@contextmanager
def _serving(session: ReviewSession) -> Iterator[str]:
    httpd = make_server(session, port=0)
    thread = threading.Thread(target=httpd.serve_forever, args=(0.05,), daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        thread.join(timeout=5)
        httpd.server_close()


def _request(
    url: str,
    host: str | None = None,
    *,
    data: bytes | None = None,
    content_type: str | None = "application/json",
) -> tuple[int, str, str]:
    headers = {} if content_type is None else {"Content-Type": content_type}
    if host is not None:
        headers["Host"] = host
    request = urllib.request.Request(url, data=data, headers=headers)
    try:
        response = urllib.request.urlopen(request, timeout=30)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        return response.status, response.read().decode(), response.headers.get("Content-Type", "")


def _post(
    url: str, payload: object, *, host: str | None = None, content_type: str = "application/json",
) -> tuple[int, str, str]:
    body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    return _request(url, host, data=body, content_type=content_type)


def label_edit(state: dict, **edit: object) -> dict[str, object]:
    """What the editor page sends to move or reset a label it shows in ``state``."""
    label = {"child_id": None, **edit}
    pins = [pin["offset"] for pin in state["adjustments"]
            if all(pin[key] == label.get(key) for key in ("child_id", "annotation_id", "item_key"))]
    return {"revision": state["revision"], "expected_offset": pins[0] if pins else None, **label}


def save_label(session: ReviewSession, **edit: object) -> dict:
    return session.save(**label_edit(session.payload()["state"], **edit))


def reset_label(session: ReviewSession, **label: object) -> dict:
    return session.reset(**label_edit(session.payload()["state"], **label))


def _state(base: str) -> dict:
    """The state inside the editor page."""
    status, shell, _ = _request(f"{base}/")
    assert status == 200, shell
    match = re.search(r'<script type="application/json" id="ff-view">(.*?)</script>', shell, re.S)
    assert match is not None, "the shell embeds no state"
    return json.loads(match[1])["state"]
