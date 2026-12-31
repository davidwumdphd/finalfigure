"""A category scale: equal bands, one per level, filling the range."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class BandScale:
    levels: tuple[str, ...]
    range: tuple[float, float]

    @property
    def bandwidth(self) -> float:
        r0, r1 = self.range
        return (r1 - r0) / len(self.levels)

    def center(self, value: object) -> float:
        """The middle of a category's band. The number 1.0 is also the category "1"."""
        level = str(value)
        if level not in self.levels and isinstance(value, float) and value.is_integer():
            level = str(int(value))
        if level not in self.levels:
            raise ValueError(f"{level!r} is not one of the band scale levels {list(self.levels)}")
        return self.range[0] + self.bandwidth * self.levels.index(level) + self.bandwidth / 2.0
