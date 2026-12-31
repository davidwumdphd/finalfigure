"""Typed properties for spec nodes, and their saved JSON form.

A node is a ``HasProps`` whose attributes are ``Property`` descriptors. A node stores
only the values that were set; the rest read back their default. ``UNSET`` means "not
set", which is different from an explicit ``None``.

``Property.validate`` returns the value to store or raises. The same check runs when an
author sets a value and when a saved file is loaded, so the properties are also the
whole description of the file: ``to_wire`` writes them and ``from_wire`` reads them.
"""

import copy
import difflib
import math
import operator
import re
from numbers import Integral, Real
from typing import Any, Self

from finalfigure.spec.validate import JsonPath, SpecValueError


class _Unset:
    def __repr__(self) -> str:
        return "<UNSET>"

    def __bool__(self) -> bool:
        return False


UNSET = _Unset()


def _expected(what: str, value: Any) -> SpecValueError:
    return SpecValueError(f"expected {what}, got {value!r} ({type(value).__name__})")


class Property:
    """One typed attribute. The base class accepts any value.

    A ``required`` property is always written to a saved file and must be present in
    one. By default those are the properties that have no default.
    """

    def __init__(self, *, default: Any = UNSET, required: bool | None = None) -> None:
        self.default = default
        self.required = default is UNSET if required is None else required
        self.name = ""

    def __set_name__(self, owner: type, name: str) -> None:
        self.name = name

    def __get__(self, obj: "HasProps | None", owner: type) -> Any:
        if obj is None:
            return self
        if self.name not in obj._props:
            if not isinstance(self.default, (list, dict, HasProps)):
                return self.default
            # Each node gets its own copy, so that changing one in place changes only that node.
            obj._props[self.name] = copy.deepcopy(self.default)
        return obj._props[self.name]

    def __set__(self, obj: "HasProps", value: Any) -> None:
        if value is UNSET:
            obj._props.pop(self.name, None)
            return
        try:
            obj._props[self.name] = self.validate(value)
        except SpecValueError as error:
            raise SpecValueError(
                f"Invalid value for property {self.name!r} of {type(obj).__name__}: {error}"
            ) from None

    def validate(self, value: Any) -> Any:
        return value

    def read(self, value: Any, path: JsonPath) -> Any:
        """The value at ``path`` in a saved file, checked."""
        try:
            return self.validate(value)
        except SpecValueError as error:
            raise error.under(path) from None


class Str(Property):
    """Text. ``pattern`` must match all of it; ``what`` names the pattern in errors."""

    def __init__(self, pattern: str = "", what: str = "", **options: Any) -> None:
        super().__init__(**options)
        self.pattern = pattern
        self.what = what

    def validate(self, value: Any) -> str:
        if not isinstance(value, str):
            raise _expected("a string", value)
        if self.pattern and re.fullmatch(self.pattern, value, re.DOTALL) is None:
            raise _expected(self.what, value)
        return value


class Label(Str):
    """Display text. A number or date becomes its text."""

    def validate(self, value: Any) -> str:
        if value is None or isinstance(value, (bool, list, tuple, dict, set, bytes)):
            raise _expected("a string", value)
        return super().validate(str(value))


class Bool(Property):
    def validate(self, value: Any) -> bool:
        if not isinstance(value, bool):
            raise _expected("true or false", value)
        return value


_BOUNDS = {
    "ge": (operator.ge, ">="), "gt": (operator.gt, ">"),
    "le": (operator.le, "<="), "lt": (operator.lt, "<"),
}


class _Number(Property):
    def __init__(self, *, default: Any = UNSET, required: bool | None = None, **bounds: float) -> None:
        super().__init__(default=default, required=required)
        self.bounds = [(*_BOUNDS[name], limit) for name, limit in bounds.items()]

    def in_bounds[N: float](self, number: N) -> N:
        for inside, symbol, limit in self.bounds:
            if not inside(number, limit):
                raise SpecValueError(f"must be {symbol} {limit}, got {number!r}")
        return number


class Int(_Number):
    def validate(self, value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, Integral):
            raise _expected("an integer", value)
        if not -(2**63) <= value < 2**63:
            raise SpecValueError("integer is outside the signed 64-bit range")
        return self.in_bounds(int(value))


class Float(_Number):
    def validate(self, value: Any) -> float:
        if isinstance(value, bool) or not isinstance(value, Real):
            raise _expected("a number", value)
        try:
            number = float(value) + 0.0  # turns -0.0 into 0.0
        except OverflowError:
            raise SpecValueError("number is outside the finite binary64 range") from None
        if not math.isfinite(number):
            raise SpecValueError(f"expected a finite number, got {number!r}")
        return self.in_bounds(number)


class Enum(Property):
    def __init__(self, *choices: Any, **options: Any) -> None:
        super().__init__(**options)
        self.choices = choices

    def validate(self, value: Any) -> Any:
        if value not in self.choices:
            valid = ", ".join(map(repr, self.choices))
            close = difflib.get_close_matches(str(value), map(str, self.choices), n=1)
            hint = f" (did you mean {close[0]!r}?)" if close else ""
            raise SpecValueError(f"expected one of {valid}; got {value!r}{hint}")
        return value


class Instance(Property):
    def __init__(self, cls: type, **options: Any) -> None:
        super().__init__(**options)
        self.cls = cls

    def validate(self, value: Any) -> Any:
        if value is not None and not isinstance(value, self.cls):
            raise _expected(f"an instance of {self.cls.__name__}", value)
        return value

    def read(self, value: Any, path: JsonPath) -> Any:
        return self.cls.from_wire(value, path)


class List(Property):
    def __init__(self, item: Property, *, length: int | None = None, min_items: int = 0,
                 **options: Any) -> None:
        super().__init__(**options)
        self.item = item
        self.length = length
        self.min_items = min_items

    def check_length(self, value: Any) -> None:
        if self.length is not None and len(value) != self.length:
            raise SpecValueError(f"expected exactly {self.length} items; got {len(value)}")
        if len(value) < self.min_items:
            raise SpecValueError(f"expected at least {self.min_items} items; got {len(value)}")

    def validate(self, value: Any) -> list:
        if isinstance(value, (str, bytes, dict, set)) or not hasattr(value, "__iter__"):
            raise _expected("a list", value)
        items = [self.item.validate(v) for v in value]
        self.check_length(items)
        return items

    def read(self, value: Any, path: JsonPath) -> list:
        if not isinstance(value, list):
            raise _expected("a list", value).under(path)
        items = [self.item.read(v, (*path, i)) for i, v in enumerate(value)]
        try:
            self.check_length(items)
        except SpecValueError as error:
            raise error.under(path) from None
        return items


class Dict(Property):
    def __init__(self, val: Property, **options: Any) -> None:
        super().__init__(**options)
        self.val = val

    def validate(self, value: Any) -> dict:
        if not isinstance(value, dict):
            raise _expected("a mapping", value)
        return {_KEY.validate(k): self.val.validate(v) for k, v in value.items()}

    def read(self, value: Any, path: JsonPath) -> dict:
        if not isinstance(value, dict):
            raise _expected("an object", value).under(path)
        return {k: self.val.read(v, (*path, k)) for k, v in value.items()}


_KEY = Label()


class Settings(Property):
    """A mapping with a fixed set of optional keys, each with its own type."""

    def __init__(self, fields: dict[str, Property], **options: Any) -> None:
        super().__init__(default={}, **options)
        self.fields = fields

    def validate(self, value: Any) -> dict:
        if not isinstance(value, dict):
            raise _expected("a mapping", value)
        result = {}
        for key, setting in value.items():
            if key not in self.fields:
                raise SpecValueError(f"unknown setting {key!r}; use {', '.join(self.fields)}")
            try:
                result[key] = self.fields[key].validate(setting)
            except SpecValueError as error:
                raise error.under((key,)) from None
        return result


class Nullable(Property):
    def __init__(self, inner: Property, *, default: Any = None, **options: Any) -> None:
        super().__init__(default=default, **options)
        self.inner = inner

    def validate(self, value: Any) -> Any:
        return None if value is None else self.inner.validate(value)

    def read(self, value: Any, path: JsonPath) -> Any:
        return None if value is None else self.inner.read(value, path)


def read_fields(fields: dict[str, Property], value: Any, path: JsonPath) -> dict[str, Any]:
    """The checked settings of one saved object that may hold only ``fields``."""
    if not isinstance(value, dict):
        raise _expected("an object", value).under(path)
    missing = [name for name, prop in fields.items() if prop.required and name not in value]
    if missing:
        raise SpecValueError(f"missing required property {missing[0]!r}", path)
    unknown = [name for name in value if name not in fields]
    if unknown:
        raise SpecValueError(f"unknown property {unknown[0]!r}", path)
    return {name: fields[name].read(item, (*path, name)) for name, item in value.items()}


def read_kind(kinds: dict[str, type], value: Any, path: JsonPath) -> tuple[type, dict]:
    """The class that a saved object's ``kind`` names, and its other settings."""
    if not isinstance(value, dict):
        raise _expected("an object", value).under(path)
    if "kind" not in value:
        raise SpecValueError("missing required property 'kind'", path)
    kind = Enum(*sorted(kinds)).read(value["kind"], (*path, "kind"))
    return kinds[kind], {name: item for name, item in value.items() if name != "kind"}


def to_wire(value: Any) -> Any:
    if hasattr(value, "to_wire"):
        return value.to_wire()
    if isinstance(value, dict):
        return {key: to_wire(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_wire(item) for item in value]
    return value


class HasProps:
    __properties__: dict[str, Property] = {}
    kind_tag: str | None = None  # the saved "kind" of a node that is one of several

    def __init_subclass__(cls, *, tag: str | None = None, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        own = {name: value for name, value in vars(cls).items() if isinstance(value, Property)}
        cls.__properties__ = {**cls.__properties__, **own}
        cls.kind_tag = tag

    def __init__(self, **kwargs: Any) -> None:
        self._props: dict[str, Any] = {}
        for key, value in kwargs.items():
            if key not in self.__properties__:
                raise SpecValueError(
                    f"{type(self).__name__} has no property {key!r}. "
                    f"Valid properties: {', '.join(sorted(self.__properties__))}."
                )
            setattr(self, key, value)
        for name, prop in self.__properties__.items():
            if prop.default is UNSET and prop.required and name not in self._props:
                raise SpecValueError(f"{type(self).__name__} requires {name!r}")
        self.check()

    def check(self) -> None:
        """Raise for settings that are valid alone but not together."""

    def clone(self, **overrides: Any) -> Self:
        """A copy with ``overrides`` applied. Shares the nodes it does not change."""
        new = type(self).__new__(type(self))
        new._props = {
            name: copy.copy(value) if isinstance(value, (list, dict)) else value
            for name, value in self._props.items()
        }
        for key, value in overrides.items():
            setattr(new, key, value)
        return new

    def is_set(self, name: str) -> bool:
        """Whether someone chose this value, even if it equals the default."""
        return name in self._props

    def changed(self) -> dict[str, Any]:
        """The properties that differ from their defaults."""
        values = {name: getattr(self, name) for name in self.__properties__}
        return {name: v for name, v in values.items() if v != self.__properties__[name].default}

    def to_wire(self) -> dict[str, Any]:
        out = {} if self.kind_tag is None else {"kind": self.kind_tag}
        for name, prop in self.__properties__.items():
            value = getattr(self, name)
            if prop.required or value != prop.default:
                out[name.rstrip("_")] = to_wire(value)
        return out

    @classmethod
    def from_wire(cls, value: Any, path: JsonPath = ()) -> Self:
        kinds = {c.kind_tag: c for c in (cls, *cls.__subclasses__()) if c.kind_tag}
        if kinds:
            cls, value = read_kind(kinds, value, path)
        names = {name.rstrip("_"): name for name in cls.__properties__}
        fields = {wire: cls.__properties__[name] for wire, name in names.items()}
        settings = read_fields(fields, value, path)
        try:
            # Some defaults are always saved, so one in a file is not a choice someone made.
            return cls(**{names[wire]: item for wire, item in settings.items() if item != fields[wire].default})
        except SpecValueError as error:
            raise error.under(path) from None
