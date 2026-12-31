"""Exact tick and domain oracles from d3-array@3 and d3-scale@4."""

import math

import pytest

import finalfigure.scales.continuous as scale_mod
import finalfigure.scales.ticks as ticks_mod


@pytest.mark.parametrize(
    "args,ticks,nice",
    [
        ((0, 1, 3), [0, 0.5, 1], (0, 1)),
        ((0, 1, 4), [0, 0.2, 0.4, 0.6, 0.8, 1], (0, 1)),
        ((0, 1, 7), [0, 0.2, 0.4, 0.6, 0.8, 1], (0, 1)),
        ((0, 1, 8), [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1], (0, 1)),
        ((1, 1, 5), [1], (1, 1)),
        ((10, 0, 5), [10, 8, 6, 4, 2, 0], (10, 0)),
        ((-100, -10, 5), [-100, -80, -60, -40, -20], (-100, 0)),
        ((-50, 50, 5), [-40, -20, 0, 20, 40], (-60, 60)),
        ((0.999, 1.001, 5), [0.999, 0.9995, 1, 1.0005, 1.001], (0.999, 1.001)),
        ((0, 1e6, 2), [0, 5e5, 1e6], (0, 1e6)),
        ((2.5, 3.5, 5), [2.6, 2.8, 3, 3.2, 3.4], (2.4, 3.6)),
    ],
)
def test_tick_oracle(
    args: tuple[float, float, int], ticks: list[float], nice: tuple[float, float]
) -> None:
    assert ticks_mod.ticks(*args) == ticks  # The 0.1 ladder must be bit-exact.
    domain = ticks_mod.nice(*args)
    assert domain == nice
    assert all(math.copysign(1, v) > 0 for v in domain if v == 0)


def test_count_below_one_returns_empty() -> None:
    assert ticks_mod.ticks(0, 1, 0) == []
    assert ticks_mod.ticks(0, 1, -3) == []


def test_inverted_increment_and_signed_step() -> None:
    assert ticks_mod.tick_spec(0, 1, 8)[2] == -10
    assert ticks_mod.tick_spec(0.999, 1.001, 5)[2] == -2000


@pytest.mark.parametrize(
    "domain,extent,x,y",
    [
        ((0, 10), (100, 0), 2, 80),
        ((0, 10), (0, 1), 2, 0.2),
        ((5, 5), (0, 100), 5, 50),
    ],
)
def test_scale_maps_a_value(
    domain: tuple[float, float], extent: tuple[float, float], x: float, y: float
) -> None:
    scale = scale_mod.ContinuousScale(domain, extent)
    assert scale(x) == y


def test_nice_scale() -> None:
    sc = scale_mod.ContinuousScale((0.3, 9.7)).nice(5)
    assert sc.domain == (0.0, 10.0)


@pytest.mark.parametrize(("values", "labels"), [
    ([0, 800_000, 1_200_000], ["0", "800000", "1200000"]),
    ([2_000_000, 4_000_000], ["2e+06", "4e+06"]),
    ([-500_000, 500_000_000], ["-5e+05", "5e+08"]),
    ([1e-11, 1_000_000], ["1e-11", "1e+06"]),
])
def test_one_axis_uses_one_number_style(values: list[float], labels: list[str]) -> None:
    assert ticks_mod.tick_texts(values) == labels
