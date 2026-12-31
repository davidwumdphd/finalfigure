"""Read the "labels" section of a direct-label adjustment file:

{ "labels": { "<stable-key>": { "dx": float, "dy": float, "pin": bool } } }

pin true puts the label box at the anchor plus (dx, dy) and keeps every other label off
it. Entries without a pin are ignored.
"""

from dataclasses import dataclass
from pathlib import Path

from finalfigure._strict_json import finite_number, strict_json


@dataclass(frozen=True, slots=True)
class LabelOverride:
    dx: float
    dy: float
    pin: bool


def load_overrides(path: str) -> dict[str, LabelOverride]:
    """Read committed overrides.json, return only the 'labels' section as
    {stable_key: LabelOverride}. Missing 'labels' key -> {}. Per-entry dx/dy
    default 0.0, pin defaults False. params/props are ignored if present.
    """
    obj = strict_json(Path(path).read_text(encoding="utf-8"))
    if not isinstance(obj, dict) or not isinstance(obj.get("labels", {}), dict):
        raise ValueError(f"label overrides {path}: expected an object with a 'labels' object")
    out: dict[str, LabelOverride] = {}
    for key, entry in obj.get("labels", {}).items():
        where = f"label overrides {path}: label {key!r}"
        if not isinstance(entry, dict):
            raise ValueError(f"{where} must be an object")
        if not isinstance(entry.get("pin", False), bool):
            raise ValueError(f"{where} pin must be true or false, got {entry['pin']!r}")
        out[key] = LabelOverride(
            dx=finite_number(entry.get("dx", 0.0), f"{where} dx"),
            dy=finite_number(entry.get("dy", 0.0), f"{where} dy"),
            pin=entry.get("pin", False),
        )
    return out
