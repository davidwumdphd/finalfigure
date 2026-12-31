"""The local server behind the browser commands, and the read-only pages of two of them.

``finalfigure compare`` and ``finalfigure assemble`` each build a view: one page, and the
files that page may load. Nothing here writes to disk.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import sys
import webbrowser
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from typing import Protocol
from urllib.parse import quote, unquote, urlsplit

from finalfigure._errors import error_chain

CONTENT_TYPES = {".svg": "image/svg+xml", ".png": "image/png", ".pdf": "application/pdf"}
# A figure opened at full size is a page of its own. This keeps any script in it from
# running and lets it load only what is embedded in the file.
_SVG_POLICY = (
    "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:"
)


# Names public DNS cannot serve. ``.local`` is reserved for mDNS by RFC 6762 and
# ``.ts.net`` resolves only inside a tailnet, so neither can be pointed at this
# server by an attacker who merely registers a domain.
LOCAL_HOST_SUFFIXES = (".local", ".ts.net")


class RequestError(Exception):
    """A refused request, reported to the browser with its reason and HTTP status."""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


class View(Protocol):
    """One page of figures."""

    def page(self) -> str: ...

    def figure(self, group: str, name: str) -> bytes:
        """Read a file the page shows. Refuse any other name before reading the disk."""
        ...

    def summary(self) -> str: ...


def natural(name: str) -> tuple[list[str | int], str]:
    """Sort key that puts 2 before 10."""
    parts = re.split(r"(\d+)", name.casefold())
    return [int(part) if i % 2 else part for i, part in enumerate(parts)], name


def require_folder(folder: Path) -> None:
    if not folder.is_dir():
        raise NotADirectoryError(f"{folder} is not a folder")


def svg_names(folder: Path) -> set[str]:
    # A broken link still counts, so it shows up as a figure that cannot be drawn.
    return {
        path.name
        for path in folder.iterdir()
        if path.suffix.lower() == ".svg" and not path.is_dir()
    }


def read_inside(folder: Path, name: str) -> bytes:
    path = (folder / name).resolve()
    if not path.is_relative_to(folder.resolve()):
        raise RequestError(f"{name} links to a file outside {folder}", status=403)
    return path.read_bytes()


def file_url(group: str, name: str) -> str:
    return f"/{group}/{quote(name, safe='')}"


def facts(rows: list[tuple[str, str]], lists: list[tuple[str, list[str]]]) -> str:
    """The definition list under the title. Empty lists are left out."""
    items = [f"<dt>{escape(term)}</dt><dd>{escape(value)}</dd>\n" for term, value in rows]
    for term, names in lists:
        if names:
            entries = "".join(f"<li>{escape(name)}</li>" for name in names)
            items.append(f"<dt>{escape(term)} ({len(names)})</dt><dd><ul>{entries}</ul></dd>\n")
    return f"<dl>\n{''.join(items)}</dl>\n"


def page_asset(name: str) -> str:
    return files("finalfigure").joinpath("assets", "pages", name).read_text(encoding="utf-8")


def html_page(title: str, asset: str, *, nav: str, main: str) -> str:
    """A complete page with the shared and the page's own CSS and JavaScript inside it."""
    css, js = (
        "".join(page_asset(f"{name}.{kind}") for name in ("base", asset))
        for kind in ("css", "js")
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>{title}</title>
<link rel="icon" href="data:,">
<style>
{css}</style>
</head>
<body>
<nav aria-label="Figures">
{nav}</nav>
<main>
{main}</main>
<script type="module">
{js}</script>
</body>
</html>
"""


def _host_is_local(host: str) -> bool:
    """Whether a Host header names something public DNS cannot resolve.

    These servers have no password, so their defence against a page the user merely
    visited is refusing to answer for names an attacker can point here. An IP address
    cannot be rebound, since rebinding works by moving a name.
    """
    name = host.strip()
    if name.startswith("["):
        name = name[1:].partition("]")[0]
    elif name.count(":") == 1:
        name = name.partition(":")[0]
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return name.lower() == "localhost" or name.lower().endswith(LOCAL_HOST_SUFFIXES)


class Handler(BaseHTTPRequestHandler):
    """Answer one request, or report why not. A failure never stops the server."""

    protocol_version = "HTTP/1.1"
    # A client that stalls must not hold a handler thread for the life of the session.
    timeout = 30.0

    def answer(self) -> tuple[bytes, dict[str, str]]:
        """The body and headers of a successful reply."""
        raise NotImplementedError

    def host_allowed(self, host: str) -> bool:
        return _host_is_local(host)

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler contract
        status = 200
        try:
            host = self.headers.get("Host", "")
            if not self.host_allowed(host):
                raise RequestError(
                    f"refusing request for Host {host!r}: this server has no password, so it "
                    "answers only to names public DNS cannot resolve",
                    status=403,
                )
            body, headers = self.answer()
        except Exception as exc:  # noqa: BLE001 - the page shows the actual error
            status = exc.status if isinstance(exc, RequestError) else 500
            body = error_chain(exc).encode("utf-8", "replace")
            # The request may have an unread body, so the connection cannot be reused.
            headers = {"Content-Type": "text/plain; charset=utf-8", "Connection": "close"}
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        try:
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:
            # The browser left before the reply was ready.
            self.close_connection = True

    def log_message(self, *args: object) -> None:
        pass


class _ViewHandler(Handler):
    view: View

    def host_allowed(self, host: str) -> bool:
        # A name without a dot, such as a tailnet machine name, is not in public DNS.
        name = host.partition(":")[0]
        return _host_is_local(host) or (name != "" and "." not in name)

    def answer(self) -> tuple[bytes, dict[str, str]]:
        path = urlsplit(self.path).path
        if path == "/":
            page = self.view.page().encode("utf-8")
            return page, {"Content-Type": "text/html; charset=utf-8"}
        group, _, name = path.removeprefix("/").partition("/")
        name = unquote(name)
        body = self.view.figure(group, name)
        suffix = Path(name).suffix.lower()
        headers = {"Content-Type": CONTENT_TYPES[suffix]}
        if suffix == ".svg":
            headers["Content-Security-Policy"] = _SVG_POLICY
        return body, headers


class _IPv6Server(ThreadingHTTPServer):
    address_family = socket.AF_INET6


def make_server(view: View, *, host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    """Bind a server for one view without starting its loop."""
    handler = type("_BoundHandler", (_ViewHandler,), {"view": view})
    server_class = _IPv6Server if ":" in host else ThreadingHTTPServer
    return server_class((host, port), handler)


def run(httpd: ThreadingHTTPServer, command: str, summary: str) -> None:
    """Print the page's address, open it for a person, and serve until interrupted."""
    host, port = httpd.server_address[:2]
    if host in ("0.0.0.0", "::"):
        host = "localhost"
    elif ":" in host:
        host = f"[{host}]"
    url = f"http://{host}:{port}/"
    print(f"finalfigure {command}: {url}  ({summary})", file=sys.stderr)
    # A person ran it, not a script or a background job.
    if sys.stderr.isatty():
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


def serve(view: View, command: str, *, host: str, port: int) -> None:
    """Serve one view until interrupted."""
    summary = view.summary()
    run(make_server(view, host=host, port=port), command, summary)
