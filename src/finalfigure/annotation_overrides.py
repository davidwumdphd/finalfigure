"""Typed, atomic sidecar storage for manual annotation adjustments.

This module owns the stable Figure-level persistence format, with DirectLabel
translation as its adapter. Legacy ``{"labels": ...}`` files remain in ``labels.overrides``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from finalfigure._atomic import atomic_write
from finalfigure._strict_json import finite_number, strict_json
from finalfigure.spec.nodes import ANNOTATION_ID_PATTERN


ANNOTATION_OVERRIDES_VERSION = 1


@dataclass(frozen=True, slots=True)
class AnnotationPosition:
    """One anchor-relative, absolute translation in physical points."""

    dx_pt: float
    dy_pt: float


def _error(path: tuple[str, ...], detail: str) -> ValueError:
    return ValueError(f"annotation overrides {'/'.join(path) or 'file'}: {detail}")


def _validate_annotation_id(value: str) -> None:
    if re.fullmatch(ANNOTATION_ID_PATTERN, value) is None:
        raise _error((value,), f"annotation id must match {ANNOTATION_ID_PATTERN!r}")


def _object(value: object, path: tuple[str, ...], keys: set[str] | None = None) -> dict:
    """An object, holding exactly ``keys`` when they are given."""
    if not isinstance(value, dict):
        raise _error(path, "expected object")
    if keys is not None and value.keys() != keys:
        raise _error(path, f"expected {sorted(keys)}, got {sorted(value)}")
    return value


def _read(path: Path) -> tuple[dict, dict[str, dict[str, AnnotationPosition]]]:
    """The whole file, and the positions in it after checking every one."""
    if not path.exists():
        return {}, {}
    try:
        document = _object(strict_json(path.read_bytes()), ())
    except ValueError as exc:
        raise ValueError(f"could not read annotation overrides {path}: {exc}") from None
    version = document.get("version")
    if ("version" in document or "annotations" in document) and (
        type(version) is not int or version != ANNOTATION_OVERRIDES_VERSION
    ):
        raise _error(("version",), f"expected {ANNOTATION_OVERRIDES_VERSION}, got {version!r}")
    result: dict[str, dict[str, AnnotationPosition]] = {}
    for annotation_id, items in _object(document.get("annotations", {}), ("annotations",)).items():
        _validate_annotation_id(annotation_id)
        result[annotation_id] = {}
        for key, entry in _object(items, (annotation_id,)).items():
            where = (annotation_id, key)
            if not key:
                raise _error(where, "item key must not be empty")
            position = _object(entry, where, {"position"})["position"]
            position = _object(position, where, {"dx_pt", "dy_pt", "mode"})
            if position["mode"] != "pin":
                raise _error(where, "mode: expected 'pin'")
            result[annotation_id][key] = AnnotationPosition(
                finite_number(position["dx_pt"], f"{annotation_id}/{key} dx_pt"),
                finite_number(position["dy_pt"], f"{annotation_id}/{key} dy_pt"),
            )
    return document, result


def load_all_annotation_positions(
    path: str | Path,
) -> dict[str, dict[str, AnnotationPosition]]:
    """Load every annotation position for review listing and validation."""
    return _read(Path(path))[1]


def _write_document(path: Path, document: dict[str, object]) -> None:
    atomic_write(path, (json.dumps(document, sort_keys=True, indent=2, allow_nan=False) + "\n").encode())


def write_annotation_position(
    output: Path, *, annotation_id: str, item_key: str, dx_pt: float, dy_pt: float,
) -> None:
    """Save one position, keeping the others. The caller holds the file lock."""
    document, _ = _read(output)
    document["version"] = ANNOTATION_OVERRIDES_VERSION
    # Adding zero turns a rounded -0.0 into 0.0.
    document.setdefault("annotations", {}).setdefault(annotation_id, {})[item_key] = {
        "position": {"dx_pt": round(dx_pt, 3) + 0.0, "dy_pt": round(dy_pt, 3) + 0.0, "mode": "pin"},
    }
    _write_document(output, document)


def reset_annotation_position(output: Path, *, annotation_id: str, item_key: str) -> bool:
    """Remove one saved position; return whether it existed. The caller holds the file lock."""
    document, positions = _read(output)
    if item_key not in positions.get(annotation_id, {}):
        return False
    annotations = document["annotations"]
    del annotations[annotation_id][item_key]
    if not annotations[annotation_id]:
        del annotations[annotation_id]
    _write_document(output, document)
    return True
