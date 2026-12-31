"""Private crash-safe replacement and transaction locks for local files."""

from __future__ import annotations

import errno
import os
import shutil
import stat
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4


@contextmanager
def exclusive_path_lock(output: Path) -> Iterator[None]:
    """Let one process at a time read, change and write ``output``.

    A file beside it is locked, because saving replaces ``output`` itself. The lock file stays:
    removing it would let two writers in at once.
    """
    lock_path = output.with_name(output.name + ".lock")
    if lock_path.is_symlink():
        raise ValueError(f"file lock must not be a symlink: {lock_path}")
    flags = os.O_CREAT | os.O_RDWR
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    with os.fdopen(os.open(lock_path, flags, 0o600), "r+b", buffering=0) as handle:
        lock_stat = os.fstat(handle.fileno())
        if not stat.S_ISREG(lock_stat.st_mode) or lock_stat.st_nlink != 1:
            raise ValueError(f"file lock must be one regular file, got {lock_path}")
        if sys.platform == "win32":
            import msvcrt  # noqa: PLC0415 - platform-specific standard library

            if lock_stat.st_size == 0:
                handle.write(b"\0")
                handle.seek(0)
            # LK_LOCK gives up after ten one-second attempts, but a caller
            # holds this across a full re-resolve and render. Keep waiting so
            # both branches serialize across processes as documented above.
            while True:
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
                    break
                except OSError as exc:
                    if exc.errno != errno.EDEADLOCK:
                        raise
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl  # noqa: PLC0415 - platform-specific standard library

            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)


def atomic_write(output: Path, payload: bytes) -> None:
    """Write a new file beside ``output``, then swap it in, so no reader or crash sees half."""
    temporary = output.with_name(f".finalfigure-{uuid4().hex}.tmp")
    with temporary.open("xb") as handle:
        try:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            if output.exists():
                shutil.copymode(output, temporary)
            os.replace(temporary, output)
        except BaseException:
            handle.close()
            temporary.unlink(missing_ok=True)
            raise
