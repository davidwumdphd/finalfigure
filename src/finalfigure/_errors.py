"""Flatten an exception chain into one user-facing line.

Shared by the CLI and the review server so a wrapped ``ResolveError`` reports the
resource or validation cause that actually stopped the run.
"""

from __future__ import annotations


def message(exc: BaseException) -> str:
    return str(exc) or type(exc).__name__


def error_chain(exc: BaseException) -> str:
    messages: list[str] = []
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        text = message(current)
        if not messages or text not in messages[-1]:
            messages.append(text)
        if current.__cause__ is not None:
            current = current.__cause__
        elif current.__suppress_context__:
            current = None
        else:
            current = current.__context__
    return ": ".join(messages)
