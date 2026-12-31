"""Reusable authoring defaults that compile to ordinary portable figure specs.

Profiles are explicit objects, never process-global settings. A saved figure
contains concrete scales and marks, so it does not need the original profile.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import re
from types import MappingProxyType
from typing import TYPE_CHECKING

from finalfigure._atomic import atomic_write
from finalfigure._strict_json import strict_json
from finalfigure.palettes import palette, palette_names
from finalfigure.scales.ticks import tick_texts
from finalfigure.spec.channels import Field
from finalfigure.spec.data import materialize
from finalfigure.spec.datasource import RefData
from finalfigure.spec.nodes import (
    CategoricalScale, Line, Point, SequentialScale, categorical, data_in_use, sequential,
)
from finalfigure.theme import resolve_theme

if TYPE_CHECKING:
    from finalfigure.spec.builder import FigureBuilder


def _levels(values: Sequence[str]) -> tuple[str, ...]:
    if isinstance(values, (str, bytes)):
        raise TypeError("factor levels must be a sequence of strings")
    result = tuple(values)
    if not result or any(not isinstance(v, str) or not v or not v.isprintable()
                         for v in result) or len(set(result)) != len(result):
        raise ValueError("factor levels must be unique, non-empty printable strings")
    return result


@dataclass(frozen=True)
class FactorStyle:
    """Bind an ordered factor domain to colors, including absent categories.

    ``colors`` may be a categorical palette name or one hex color per level.
    ``legend='observed'`` compiles a subset in master order; ``'complete'``
    retains the full domain. Unknown observations always raise.
    """

    levels: Sequence[str]
    colors: str | Sequence[str] = "okabe_ito"
    legend: str = "observed"
    title: str | None = None

    def __post_init__(self) -> None:
        levels = _levels(self.levels)
        if isinstance(self.colors, str):
            if self.colors not in palette_names(kind="categorical"):
                raise ValueError("factor colors must name a categorical palette")
            colors = palette(self.colors, len(levels))
        else:
            colors = tuple(self.colors)
        if len(colors) != len(levels) or any(
            not isinstance(c, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", c)
            for c in colors
        ):
            raise ValueError("factor colors must provide one #rrggbb color per level")
        if self.legend not in {"observed", "complete"}:
            raise ValueError("factor legend must be 'observed' or 'complete'")
        if self.title is not None and (
            not isinstance(self.title, str) or not self.title.isprintable()
        ):
            raise ValueError("factor title must be printable text or None")
        object.__setattr__(self, "levels", levels)
        object.__setattr__(self, "colors", tuple(c.upper() for c in colors))

    def scale(self, field: str, *, observed: Sequence[str] | None = None
              ) -> CategoricalScale:
        """Build a fresh concrete scale; subset colors keep their original slots."""
        if observed is None:
            selected = tuple(self.levels)
        else:
            seen = set(observed)
            unknown = seen - set(self.levels)
            if unknown:
                raise ValueError(f"factor {field!r} has unknown levels: {sorted(unknown)}")
            selected = tuple(v for v in self.levels if v in seen)
            if self.legend == "complete":
                selected = tuple(self.levels)
            if not selected:
                raise ValueError(f"factor {field!r} has no observed levels")
        lookup = dict(zip(self.levels, self.colors, strict=True))
        return categorical(field, levels=selected, range=[lookup[v] for v in selected])


@dataclass(frozen=True)
class ContinuousStyle:
    """Share continuous color limits, ticks, direction, and a neutral center.

    An explicit midpoint requires symmetric limits because the existing saved
    scale places its neutral stop at the domain center. No approximate remapping.
    """

    domain: Sequence[float]
    colors: str = "redblue"
    reverse: bool = False
    midpoint: float | None = None
    ticks: Sequence[float] | None = None
    tick_labels: Sequence[str] | None = None

    def __post_init__(self) -> None:
        if isinstance(self.domain, (str, bytes)):
            raise TypeError("continuous domain must be a sequence of numbers")
        if isinstance(self.ticks, (str, bytes)):
            raise TypeError("continuous ticks must be a sequence of numbers")
        if isinstance(self.tick_labels, (str, bytes)):
            raise TypeError("continuous tick_labels must be a sequence of strings")
        domain = tuple(float(v) for v in self.domain)
        if len(domain) != 2 or not all(math.isfinite(v) for v in domain) or not domain[0] < domain[1] or not math.isfinite(domain[1] - domain[0]):
            raise ValueError("continuous domain must contain two finite ascending limits")
        if self.colors not in palette_names(kind="continuous"):
            raise ValueError("continuous colors must name a continuous palette")
        palette(self.colors, reverse=self.reverse)
        if self.midpoint is not None:
            midpoint = float(self.midpoint)
            center = domain[0] / 2 + domain[1] / 2
            # Permit binary64 rounding of symmetric decimal endpoints, while
            # keeping tolerance relative to the span, never the offset/units.
            rounding = (domain[1] - domain[0]) * math.ulp(1.0)
            if not math.isfinite(midpoint) or not domain[0] < midpoint < domain[1] or abs(midpoint - center) > rounding:
                raise ValueError("midpoint requires symmetric domain limits around it")
            object.__setattr__(self, "midpoint", midpoint)
        ticks = tuple(float(v) for v in self.ticks) if self.ticks is not None else (
            domain[0], domain[0] / 2 + domain[1] / 2, domain[1]
        )
        if not ticks or any(not math.isfinite(v) or not domain[0] <= v <= domain[1] for v in ticks) or tuple(sorted(set(ticks))) != ticks:
            raise ValueError("continuous ticks must be unique ascending values within the domain")
        labels = (tuple(self.tick_labels) if self.tick_labels is not None
                  else tuple(tick_texts(ticks)))
        if len(labels) != len(ticks) or any(not isinstance(v, str) or not v or not v.isprintable() for v in labels):
            raise ValueError("continuous tick_labels must provide printable text per tick")
        object.__setattr__(self, "domain", domain)
        object.__setattr__(self, "ticks", ticks)
        object.__setattr__(self, "tick_labels", labels)

    def scale(self) -> SequentialScale:
        return sequential(domain=self.domain, range=palette(self.colors, reverse=self.reverse),
                          ticks=self.ticks, tick_labels=self.tick_labels)


@dataclass(frozen=True)
class StyleProfile:
    """Project defaults, keyed by the actual data field name.

    Apply after adding layers. Existing explicit scales, guides, and non-default
    mark sizes win. Later builder calls can override the compiled defaults.
    """

    theme: str = "house"
    factors: Mapping[str, FactorStyle] = field(default_factory=dict)
    continuous: Mapping[str, ContinuousStyle] = field(default_factory=dict)

    def __post_init__(self) -> None:
        resolve_theme(self.theme)
        for mapping, expected in ((self.factors, FactorStyle), (self.continuous, ContinuousStyle)):
            if any(not isinstance(k, str) or not k or not isinstance(v, expected) for k, v in mapping.items()):
                raise ValueError(f"profile fields must map non-empty names to {expected.__name__}")
        if set(self.factors) & set(self.continuous):
            raise ValueError("profile fields cannot be both categorical and continuous")
        object.__setattr__(self, "factors", MappingProxyType(dict(self.factors)))
        object.__setattr__(self, "continuous", MappingProxyType(dict(self.continuous)))

    def apply(self, builder: FigureBuilder, *, root: str | Path | None = None
              ) -> FigureBuilder:
        spec = builder.spec()
        theme_ref = spec.theme_ref if spec.is_set("theme_ref") else self.theme
        theme = resolve_theme(theme_ref)
        # Encode mark defaults directly, without opting into the restricted
        # Figure.style frame contract. Sizes the author gave survive.
        layers = []
        for layer in spec.layers:
            mark = layer.mark
            if isinstance(mark, Point) and not mark.is_set("r"):
                mark = mark.clone(r=theme.marker_r)
            elif isinstance(mark, Line) and not mark.is_set("width"):
                width = {"publication": 1.25, "presentation": 1.8,
                         "monochrome": 1.25, "editorial": 1.25,
                         "house": 1.7, "house_dots": 1.7, "nature": 1.7, "science": 1.7, "nejm": 1.7}.get(theme_ref, 1.5)
                mark = mark.clone(width=width)
            layers.append(layer.clone(mark=mark))
        out = builder._with(theme_ref=theme_ref, layers=layers)
        fields = set()
        for layer in layers:
            encoding = layer.channels.get("color")
            if isinstance(encoding, Field):
                fields.add(encoding.name)
        if len(fields) > 1 and "color" not in spec.scales:
            raise ValueError("profile needs one shared color field; declare an explicit color scale for mixed fields")
        if "color" in spec.scales or not fields:
            return out
        name = next(iter(fields))
        if name in self.factors:
            if isinstance(spec.data, RefData) and root is None:
                raise ValueError("applying a factor profile to RefData requires root=")
            table = materialize(data_in_use(spec), Path(root) if root is not None else Path.cwd())
            observed = tuple(str(v) for v in table.column(name).values)
            factor = self.factors[name]
            out = out.scale(color=factor.scale(name, observed=observed))
            if factor.title is not None and not any(g.kind == "legend" for g in spec.guides):
                out = out.guide(legend="color", title=factor.title)
        elif name in self.continuous:
            out = out.scale(color=self.continuous[name].scale())
        return out

    def save(self, path: str | Path) -> Path:
        """Save authoring configuration with resolved factor colors."""
        payload = {
            "version": 1, "theme": self.theme,
            "factors": {k: {"levels": list(v.levels), "colors": list(v.colors),
                            "legend": v.legend, "title": v.title}
                        for k, v in self.factors.items()},
            "continuous": {k: {"domain": list(v.domain), "colors": v.colors,
                               "reverse": v.reverse, "midpoint": v.midpoint,
                               "ticks": list(v.ticks), "tick_labels": list(v.tick_labels)}
                           for k, v in self.continuous.items()},
        }
        output = Path(path)
        atomic_write(output, json.dumps(payload, sort_keys=True, indent=2, allow_nan=False).encode())
        return output

    @classmethod
    def load(cls, path: str | Path) -> StyleProfile:
        payload = strict_json(Path(path).read_bytes())
        sections = {"version", "theme", "factors", "continuous"}
        if (not isinstance(payload, dict) or set(payload) != sections
                or type(payload["version"]) is not int or payload["version"] != 1):
            raise ValueError("unsupported style profile; expected version 1")
        if not isinstance(payload["factors"], dict) or not isinstance(payload["continuous"], dict):
            raise ValueError("style profile factors and continuous must be field mappings")
        try:
            return cls(theme=payload["theme"],
                       factors={k: FactorStyle(**v) for k, v in payload["factors"].items()},
                       continuous={k: ContinuousStyle(**v) for k, v in payload["continuous"].items()})
        except TypeError as error:  # a setting that is missing, unknown or of the wrong type
            raise ValueError(f"style profile {path}: {error}") from None
