"""Font files for layout and export: the packaged Inter, or the author's own. System fonts
are never used.
"""

from dataclasses import dataclass, field
from functools import lru_cache
import hashlib
import io
from importlib.resources import files
from pathlib import Path
import re

from fontTools.ttLib import TTFont, TTLibError

from finalfigure.geom import FaceRef

_INTER_PS_NAMES = {
    400: "Inter-Regular",
    500: "Inter-Medium",
    600: "Inter-SemiBold",
    700: "Inter-Bold",
}
# 2020-01-01 UTC in seconds since 1904, stamped into every written font so that its bytes
# never depend on the clock.
_PINNED_FONT_EPOCH = 3660681600
_REQUIRED_TABLES = ("cmap", "hmtx", "head", "hhea", "maxp", "name", "OS/2")
_SUBSTITUTION_TABLES = ("GSUB", "morx", "mort", "Silf", "Sill", "Glat", "Gloc")
_FAMILY_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
_RESERVED_FAMILIES = {
    "serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "math",
    "inherit", "initial", "unset", "revert", "revert-layer", "default",
}
_PS_CHAR = re.compile(r"[^A-Za-z0-9._-]")


@lru_cache
def inter_static(wght: int = 400) -> bytes:
    """The packaged Inter file for one weight, read once."""
    inter_ps_name(wght)
    name = "Regular" if wght == 400 else wght
    return files("finalfigure").joinpath("assets", "fonts", f"Inter-{name}-instanced.ttf").read_bytes()


def inter_ps_name(wght: int = 400) -> str:
    """PostScript name of the packaged Inter at one weight."""
    if wght not in _INTER_PS_NAMES:
        raise ValueError(f"unsupported Inter weight {wght!r}; expected one of {sorted(_INTER_PS_NAMES)}")
    return _INTER_PS_NAMES[wght]


@dataclass(frozen=True, slots=True)
class ValidatedFace:
    """One font file of the author's that passed every check."""

    family: str
    weight: int
    ps_name: str
    raw_sha256: str
    canonical_bytes: bytes


@dataclass(frozen=True, slots=True)
class FaceSet:
    """One font family by weight. ``family=None`` is the packaged Inter."""

    family: str | None = None
    faces: dict[int, ValidatedFace] = field(default_factory=dict)

    def _face(self, weight: int) -> ValidatedFace:
        if weight not in self.faces:
            raise ValueError(
                f"font family {self.family!r} has no face at weight {weight!r}; "
                f"declared weights: {list(self.faces)}"
            )
        return self.faces[weight]

    def at(self, weight: int = 400) -> bytes:
        return inter_static(weight) if self.family is None else self._face(weight).canonical_bytes

    @property
    def regular(self) -> bytes:
        return self.at(400)

    def ps_name(self, weight: int = 400) -> str:
        return inter_ps_name(weight) if self.family is None else self._face(weight).ps_name

    def weights(self) -> tuple[int, ...]:
        return tuple(_INTER_PS_NAMES if self.family is None else self.faces)


def _name_value(font: TTFont, name_id: int) -> str | None:
    """One name: Windows records first, and among them English."""
    records = sorted(
        (record for record in font["name"].names
         if record.nameID == name_id and (record.platformID, record.platEncID) in {(3, 1), (1, 0)}),
        key=lambda record: (record.platformID != 3, record.langID != 0x409, record.langID),
    )
    for record in records:
        try:
            value = record.toUnicode().strip()
        except (UnicodeDecodeError, UnicodeError):
            continue
        if value:
            return value
    return None


def check_family(name: str) -> None:
    words = name.split(" ")
    if not all(_FAMILY_WORD.fullmatch(word) for word in words) or name.casefold() in _RESERVED_FAMILIES:
        raise ValueError(
            f"family {name!r} is not CSS-safe; pass family= with words of letters, digits, "
            "- and _ that each start with a letter"
        )


@lru_cache(maxsize=64)
def _canonical_font_bytes(raw_bytes: bytes) -> bytes:
    """Drop glyph-substitution tables and pin timestamps deterministically."""
    font = TTFont(io.BytesIO(raw_bytes), recalcTimestamp=False)
    for tag in _SUBSTITUTION_TABLES:
        if tag in font:
            del font[tag]
    font["head"].created = _PINNED_FONT_EPOCH
    font["head"].modified = _PINNED_FONT_EPOCH
    output = io.BytesIO()
    font.save(output, reorderTables=True)
    return output.getvalue()


def _opened(raw_bytes: bytes) -> TTFont:
    """The font, if it is one static face with every table that layout and export read."""
    if raw_bytes[:4] == b"ttcf":
        raise ValueError("TTC collections are not supported")
    if raw_bytes[:4] in {b"wOFF", b"wOF2"}:
        raise ValueError("WOFF and WOFF2 inputs are not supported; provide TTF or OTF")
    try:
        font = TTFont(io.BytesIO(raw_bytes), recalcTimestamp=False)
    except (TTLibError, EOFError, OSError, ValueError) as exc:
        raise ValueError(f"cannot parse static font: {exc}") from exc
    if "fvar" in font:
        raise ValueError("variable fonts are not supported; create a static instance first")
    if "CFF2" in font:
        raise ValueError("CFF2 variable outlines are not supported; create a static instance first")
    if ("glyf" in font) == ("CFF " in font):
        raise ValueError("expected exactly one usable glyf or CFF outline table")
    for tag in _REQUIRED_TABLES:
        if tag not in font:
            raise ValueError(f"missing required {tag} table")
    try:
        for tag in _REQUIRED_TABLES:
            font[tag]  # parses the table
    except (AttributeError, EOFError, KeyError, TTLibError, ValueError) as exc:
        raise ValueError(f"cannot read required font table: {exc}") from exc
    if not any(table.isUnicode() and table.cmap for table in font["cmap"].tables):
        raise ValueError("missing usable Unicode cmap")
    os2 = font["OS/2"]
    if int(os2.version) < 2:
        raise ValueError("OS/2 version must be at least 2")
    if int(os2.sTypoAscender) <= 0:
        raise ValueError("OS/2.sTypoAscender must be positive")
    for name in ("sxHeight", "sCapHeight"):
        if not int(getattr(os2, name, 0) or 0):
            raise ValueError(f"OS/2.{name} must be non-zero")
    return font


def _validated(raw_bytes: bytes, sha256: str | None, family: str | None, weight: int | None) -> ValidatedFace:
    raw_hash = hashlib.sha256(raw_bytes).hexdigest()
    if sha256 is not None and raw_hash != sha256.lower():
        raise ValueError(f"sha256 mismatch: expected {sha256.lower()}, got {raw_hash}")
    font = _opened(raw_bytes)
    if family is None:
        family = _name_value(font, 16) or _name_value(font, 1)
        if family is None:
            raise ValueError("missing usable family name (name ID 16 or 1); pass family= explicitly")
    check_family(family)
    postscript_name = _name_value(font, 6)
    if postscript_name is None:
        raise ValueError("missing PostScript name (name ID 6); repair the static font instance")
    ps_name = _PS_CHAR.sub("", postscript_name)
    if not ps_name:
        raise ValueError("PostScript name is empty after sanitization; repair the static font instance")

    try:
        canonical = _canonical_font_bytes(raw_bytes)
        from finalfigure.text import shape  # noqa: PLC0415

        probe = shape(canonical, "A0")
    except Exception as exc:
        raise ValueError(f"cannot shape the Latin/digit probe: {exc}") from exc
    if all(glyph_id == 0 for glyph_id, _x, _y in probe.glyphs):
        raise ValueError("Latin/digit probe maps entirely to .notdef")
    if probe.advance <= 0.0:
        raise ValueError("Latin/digit probe has non-positive advance")
    weight = int(font["OS/2"].usWeightClass) if weight is None else weight
    if not 1 <= weight <= 1000:
        raise ValueError(f"weight must be from 1 to 1000, got {weight}; pass weight= explicitly")
    return ValidatedFace(family, weight, ps_name, raw_hash, canonical)


def validate_font_bytes(
    raw_bytes: bytes,
    *,
    source: str,
    expected_sha256: str | None = None,
    family: str | None = None,
    weight: int | None = None,
) -> ValidatedFace:
    """Check one static TTF or OTF file. Every error names ``source``."""
    try:
        return _validated(raw_bytes, expected_sha256, family, weight)
    except ValueError as exc:
        raise ValueError(f"font {source!r}: {exc}") from exc.__cause__


def load_validated_face(
    path: Path, *, expected_sha256: str | None = None, family: str | None = None, weight: int | None = None,
) -> ValidatedFace:
    try:
        raw_bytes = path.read_bytes()
    except OSError as exc:
        raise ValueError(f"font {str(path)!r}: cannot read font file: {exc}") from exc
    return validate_font_bytes(
        raw_bytes, source=str(path), expected_sha256=expected_sha256, family=family, weight=weight)


@lru_cache(maxsize=1)
def inter_faces() -> FaceSet:
    """Return the lazy packaged-Inter FaceSet without reading font bytes."""
    return FaceSet()


def face_requirement(refs: tuple[FaceRef, ...]) -> str:
    """Compact actionable description for a custom-font Document guard."""
    families = sorted({ref.family for ref in refs})
    family = families[0] if len(families) == 1 else ", ".join(families)
    weights = sorted({ref.weight for ref in refs})
    hashes = ", ".join(sorted({ref.sha256[:8] for ref in refs}))
    return f"family {family!r}, weights {weights}, sha256 prefixes [{hashes}]"
