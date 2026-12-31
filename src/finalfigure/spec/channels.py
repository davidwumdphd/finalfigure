"""Channel encodings: a constant ``Value`` or a ``Field`` naming a table column.

A bare string is always a ``Field``, so ``color="org"`` reads the column ``org``.
``val(x)`` is the only way to write a constant string.
"""

import math
from dataclasses import dataclass
from numbers import Integral, Real

from finalfigure.spec.properties import Property
from finalfigure.spec.validate import JsonPath, SpecValueError


@dataclass(frozen=True, slots=True)
class Value:
    """A constant channel value applied to every mark."""

    v: object

    def to_wire(self) -> dict:
        return {"value": self.v}


@dataclass(frozen=True, slots=True)
class Field:
    """A reference to a layer-table column."""

    name: str

    def to_wire(self) -> dict:
        return {"field": self.name}


def val(v: object) -> Value:
    # A NumPy number would draw, and then fail to save.
    if isinstance(v, Integral) and not isinstance(v, bool):
        return Value(int(v))
    return Value(float(v) if isinstance(v, Real) and not isinstance(v, (bool, float)) else v)


def field(name: str) -> Field:
    return Field(name)


class Channel(Property):
    """A channel encoding: Value | Field."""

    def validate(self, value: object) -> object:
        if value is None or isinstance(value, (Value, Field)):
            return value
        return Field(value) if isinstance(value, str) else val(value)

    def read(self, value: object, path: JsonPath) -> Value | Field:
        match value:
            case {"field": str(name), **rest} if not rest:
                return Field(name)
            case {"value": None | str() | int() | float() as constant, **rest} if not rest:
                if not isinstance(constant, float) or math.isfinite(constant):
                    return Value(constant)
        raise SpecValueError(
            f"expected {{'field': <column name>}} or {{'value': <constant>}}, got {value!r}", path)
