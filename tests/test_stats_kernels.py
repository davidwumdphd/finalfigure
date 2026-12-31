"""Statistical reference values and binary64 permutation invariance."""

import math
import random
import struct

import pytest

from finalfigure import stats


def _bits(v: float) -> bytes:
    return struct.pack("<d", v)


def _permutations(values: list[float]) -> list[list[float]]:
    """Deterministic reorderings: identity, reversal, interleave, and three
    fixed-seed shuffles (the repo's fixed-seed campaign precedent; no bare
    RNG)."""
    perms = [list(values), list(reversed(values)), values[1::2] + values[0::2]]
    rng = random.Random(20260810)
    for _ in range(3):
        p = list(values)
        rng.shuffle(p)
        perms.append(p)
    return perms


def test_normalize_zero_clears_only_sign_bit() -> None:
    assert _bits(stats.normalize_zero(-0.0)) == _bits(0.0)
    assert _bits(stats.normalize_zero(0.0)) == _bits(0.0)
    for v in (1.5, -1.5, 1e-300, -1e-300, 5e-324, -5e-324, math.inf, -math.inf):
        assert _bits(stats.normalize_zero(v)) == _bits(v)
    assert math.isnan(stats.normalize_zero(math.nan))


def test_quantile_type7_unsorted_data() -> None:
    values = [float(i) for i in range(10, 0, -1)]
    assert stats.quantile_type7(values, 0.1) == 1.9
    assert stats.quantile_type7(values, 0.25) == 3.25
    assert stats.quantile_type7(values, 0.5) == 5.5
    assert stats.quantile_type7(values, 0.75) == 7.75
    assert stats.quantile_type7(values, 0.9) == 9.1
    assert stats.quantile_type7(values, 0.0) == 1.0
    assert stats.quantile_type7(values, 1.0) == 10.0


def test_quantile_type7_median_tie_cases() -> None:
    assert stats.quantile_type7([1.0, 1.0, 2.0, 2.0], 0.5) == 1.5


def test_quantile_type7_single_value() -> None:
    assert stats.quantile_type7([7.25], 0.5) == 7.25


def test_quantile_type7_bit_level_permutation_invariance() -> None:
    values = [-0.0, 0.0, 1.0, -1.0, 0.0, -0.0, 2.5]
    perms = _permutations(values)
    for p_level in (0.0, 0.25, 0.5, 0.6180339887, 1.0):
        ref = _bits(stats.quantile_type7(perms[0], p_level))
        if p_level == 0.5:
            assert ref == _bits(0.0)
        for p in perms[1:]:
            assert _bits(stats.quantile_type7(p, p_level)) == ref


def test_bin_edges_implicit_start_includes_decimal_minimum() -> None:
    values = [1.7, 1.8]
    edges = stats.bin_edges(values, "x", width=0.1)
    assert stats.bin_counts(values, edges, "x") == (1, 1)


def test_bin_edges_width_data_max_on_grid_point() -> None:
    # The last bin holds its right edge (no trailing empty bin), unless every value is on an
    # edge: then it would hold two of them.
    assert stats.bin_edges([1.0, 1.5, 5.0], "value", width=2.0, start=1.0) == (1.0, 3.0, 5.0)
    assert stats.bin_edges([1.0, 5.0], "value", width=2.0, start=1.0) == (1.0, 3.0, 5.0, 7.0)


@pytest.mark.parametrize("unit", [1.0, 0.1, 1 / 12, 1000.0])
def test_scores_in_bins_of_one_are_not_added_together(unit: float) -> None:
    values = [unit * score for score, count in ((1, 10), (2, 12), (3, 20), (5, 28)) for _ in range(count)]
    edges = stats.bin_edges(values, "score", width=unit)
    assert edges == pytest.approx([unit * at for at in (0.5, 1.5, 2.5, 3.5, 4.5, 5.5)])
    assert stats.bin_counts(values, edges, "score") == (10, 12, 20, 0, 28)
    declared = stats.bin_edges(values, "score", width=unit, start=unit)
    assert stats.bin_counts(values, declared, "score", start=unit) == (10, 12, 20, 0, 28)


def test_bin_edges_width_single_value_on_anchor_gets_one_bin() -> None:
    # start == data_min == data_max: at least one bin is always emitted.
    assert stats.bin_edges([4.0], "value", width=2.0) == (3.0, 5.0)
    assert stats.bin_edges([4.0], "value", width=2.0, start=4.0) == (4.0, 6.0)


def test_bin_edges_width_negative_data() -> None:
    edges = stats.bin_edges([-3.5, -0.5], "value", width=2.0)
    assert edges == (-4.0, -2.0, 0.0)
    assert math.copysign(1.0, edges[-1]) == 1.0


def test_bin_edges_negative_zero_start_normalizes() -> None:
    edges = stats.bin_edges([0.2, 0.9], "value", width=1.0, start=-0.0)
    assert edges == (0.0, 1.0)
    assert _bits(edges[0]) == _bits(0.0)


def test_bin_edges_count_realized_equals_declared_and_last_edge_exact() -> None:
    # Pinned: edges[i] = data_min + i * (span / count), with edges[-1] set to
    # exactly data_max to kill float drift. For span 2.0 / count 49 the raw
    # formula gives 0.0 + 49 * w = 1.9999999999999998 != 2.0, so the final
    # overwrite is observable at the bit level.
    w = 2.0 / 49
    assert 0.0 + 49 * w != 2.0  # the drift this pin exists to kill
    edges = stats.bin_edges([0.0, 2.0], "value", count=49)
    assert len(edges) == 50
    assert _bits(edges[-1]) == _bits(2.0)
    assert edges[1] == w
    assert edges[48] == 48 * w


def test_bin_edges_default_sturges_n100() -> None:
    # Sturges suggests 8 bins. Round the raw step of 99 / 8 up to 20.
    values = [float(i) for i in range(100)]
    edges = stats.bin_edges(values, "value")
    assert edges == (0.0, 20.0, 40.0, 60.0, 80.0, 100.0)


def test_bin_edges_count_min_equals_max_raises() -> None:
    with pytest.raises(ValueError, match=r"'value'.*degenerate extent.*width and start"):
        stats.bin_edges([5.0, 5.0], "value", count=3)


def test_bin_edges_step_finer_than_ulp_raises_not_silently_duplicates() -> None:
    # span of one ulp at 1e300 split 4 ways: data_min + i * w rounds back to
    # data_min, so the grid would carry duplicate edges. Pinned loud raise
    # (strictly increasing edges are the Bin default-key uniqueness argument).
    lo = 1e300
    hi = math.nextafter(lo, math.inf)
    with pytest.raises(ValueError, match=r"strictly increasing"):
        stats.bin_edges([lo, hi], "value", count=4)
    with pytest.raises(ValueError, match=r"strictly increasing"):
        stats.bin_edges([lo, hi], "value", width=(hi - lo) / 4, start=lo)


def test_bin_edges_limits_materialized_bins() -> None:
    with pytest.raises(ValueError, match="exceeds"):
        stats.bin_edges([0.0, 1.0], "v", width=1e-6)
    with pytest.raises(ValueError, match="exceeds"):
        stats.bin_edges([0.0, 1.0], "v", count=1_000_000)


def test_bin_counts_below_declared_start_raises_naming_value_and_start() -> None:
    with pytest.raises(ValueError, match=r"0\.5.*below.*1\.0"):
        stats.bin_counts([0.5], (1.0, 2.0, 3.0), "value", start=1.0)


def test_bin_counts_right_open_except_last_edge() -> None:
    values = [-0.0, 0.5, 1.0, 1.5, 4.0]
    edges = (0.0, 1.0, 2.0, 3.0, 4.0)
    for order in _permutations(values):
        assert stats.bin_counts(order, edges, "value") == (2, 2, 0, 1)


def test_bin_counts_empty_values_all_zero() -> None:
    assert stats.bin_counts([], (0.0, 1.0, 2.0), "value") == (0, 0)


def test_ordinary_least_squares_exact_line() -> None:
    fit = stats.ordinary_least_squares(
        [0.0, 1.0, 2.0, 3.0],
        [1.0, 3.0, 5.0, 7.0],
        "dose",
    )
    assert fit.n == 4
    assert fit.sxx == 5.0
    assert fit.predict(0.0) == 1.0
    assert fit.slope == 2.0
    assert fit.residual_sum_squares == 0.0
    assert fit.x_min == 0.0
    assert fit.x_max == 3.0


def test_ordinary_least_squares_known_noisy_fit() -> None:
    # Hand-checkable small case. Direct application of the pinned moment
    # formulas gives y = 0.5 + 0.9x and RSS = 0.7.
    fit = stats.ordinary_least_squares(
        [1.0, 2.0, 3.0, 4.0],
        [1.0, 3.0, 3.0, 4.0],
        "x",
    )
    assert fit.predict(0.0) == pytest.approx(0.5, abs=1e-15)
    assert fit.slope == pytest.approx(0.9, abs=1e-15)
    assert fit.residual_sum_squares == pytest.approx(0.7, abs=1e-15)


def test_ordinary_least_squares_bit_level_permutation_invariance() -> None:
    rows = [
        (1e8, 3.0),
        (1e8 + 1.0, 3.8),
        (1e8 + 2.0, 5.2),
        (1e8 + 4.0, 6.5),
        (1e8 + 8.0, 11.1),
        (1e8 + 16.0, 18.7),
    ]
    rng = random.Random(20260814)
    permutations = [rows, list(reversed(rows))]
    for _ in range(4):
        shuffled = list(rows)
        rng.shuffle(shuffled)
        permutations.append(shuffled)
    reference: tuple[bytes, ...] | None = None
    for permutation in permutations:
        fit = stats.ordinary_least_squares(
            [row[0] for row in permutation],
            [row[1] for row in permutation],
            "x",
        )
        bits = tuple(
            _bits(value)
            for value in (
                fit.x_origin,
                fit.local_x_mean,
                fit.sxx,
                fit.predict(0.0),
                fit.slope,
                fit.residual_sum_squares,
                fit.x_min,
                fit.x_max,
            )
        )
        if reference is None:
            reference = bits
        assert bits == reference


def test_ordinary_least_squares_rejects_bad_inputs() -> None:
    with pytest.raises(ValueError, match=r"at least 2"):
        stats.ordinary_least_squares([1.0], [2.0], "x")
    with pytest.raises(ValueError, match=r"'dose'.*zero variance"):
        stats.ordinary_least_squares([1.0, 1.0], [2.0, 3.0], "dose")


def test_constant_decimal_raises_even_when_mean_rounds_up() -> None:
    xs = [0.1] * 3
    with pytest.raises(ValueError, match="zero variance"):
        stats.ordinary_least_squares(xs, [1.0, 2.0, 3.0], "x")
    with pytest.raises(ValueError, match="zero variance"):
        stats.silverman_bandwidth(xs, "x")


def test_ordinary_least_squares_normalizes_negative_zero_outputs() -> None:
    fit = stats.ordinary_least_squares([-1.0, 1.0], [-0.0, 0.0], "x")
    assert _bits(fit.predict(0.0)) == _bits(0.0)
    assert _bits(fit.slope) == _bits(0.0)
    assert _bits(fit.residual_sum_squares) == _bits(0.0)


@pytest.mark.parametrize(
    ("df", "ci", "expected"),
    [
        # Offline high-precision references from mpmath 1.3.0 inversion of
        # the regularized incomplete-beta CDF. mpmath is not a dependency.
        (1, 0.90, 6.31375151467504),
        (1, 0.95, 12.7062047364321),
        (1, 0.99, 63.6567411628740),
        (2, 0.90, 2.91998558035373),
        (2, 0.95, 4.30265272974946),
        (2, 0.99, 9.92484320091829),
        (5, 0.90, 2.01504837333302),
        (5, 0.95, 2.57058183563631),
        (5, 0.99, 4.03214298355754),
        (10, 0.90, 1.81246112281073),
        (10, 0.95, 2.22813885196494),
        (10, 0.99, 3.16927267261695),
        (30, 0.90, 1.69726088659396),
        (30, 0.95, 2.04227245630124),
        (30, 0.99, 2.74999565356723),
        (120, 0.90, 1.65765089934738),
        (120, 0.95, 1.97993040505278),
        (120, 0.99, 2.61742114518858),
    ],
)
def test_student_t_critical_high_precision_references(
    df: int, ci: float, expected: float
):
    assert stats.student_t_critical(df, ci) == pytest.approx(expected, abs=1e-8)


def test_student_t_critical_rejects_quantile_beyond_fixed_bracket() -> None:
    with pytest.raises(ValueError, match=r"df=1.*ci=0\.9999999"):
        stats.student_t_critical(1, 0.9999999)


def test_rolling_mean_without_key_synthesizes_stable_duplicate_ordinals() -> None:
    x = [2.0, 1.0, 1.0, 1.0]
    y = [8.0, 4.0, 4.0, 6.0]
    expected = stats.rolling_mean(x, y, window=2)
    assert [key for *_, key in expected] == [
        "1.0/4.0/0", "1.0/4.0/1", "1.0/6.0/0", "2.0/8.0/0"
    ]
    assert [mean for _, _, mean, _ in expected] == [4.0, 5.0, 7.0, 8.0]
    assert stats.rolling_mean(
        list(reversed(x)), list(reversed(y)), window=2
    ) == expected


def test_loess_recovers_line_at_large_time_offset() -> None:
    xs = [1_700_000_000.0 + i for i in range(6)]
    ys = [float(i) for i in range(6)]
    points = stats.loess(xs[::-1], ys[::-1], span=0.75)
    assert [x for x, _ in points] == xs
    assert [fit for _, fit in points] == pytest.approx(ys)


def test_loess_duplicate_x_uses_distinct_evaluation_points() -> None:
    points = stats.loess([0.0, 0.0, 1.0], [1.0, 3.0, 5.0], span=1.0)
    assert [x for x, _ in points] == [0.0, 1.0]
    assert [fit for _, fit in points] == pytest.approx([2.0, 5.0])


def test_loess_contract_errors() -> None:
    with pytest.raises(ValueError, match="at least 2"):
        stats.loess([1.0], [2.0], span=0.75)


def test_silverman_bandwidth_known_formula() -> None:
    values = [1.0, 2.0, 3.0, 4.0, 5.0]
    expected = 0.9 * min(math.sqrt(2.5), 2.0 / 1.34) * 5.0 ** (-0.2)
    assert stats.silverman_bandwidth(values, "value") == pytest.approx(expected)


def test_silverman_bandwidth_iqr_zero_falls_back_to_sd() -> None:
    values = [0.0, 0.0, 0.0, 0.0, 1.0]
    sd = math.sqrt(0.2)
    assert stats.silverman_bandwidth(values, "value") == pytest.approx(
        0.9 * sd * 5.0 ** (-0.2)
    )


def test_silverman_bandwidth_degenerate_and_short_raise() -> None:
    with pytest.raises(ValueError, match="zero variance"):
        stats.silverman_bandwidth([1.0, 1.0], "value")


def test_gaussian_kde_explicit_grid_matches_hand_formula() -> None:
    points = stats.gaussian_kde(
        [0.0, 1.0], "value", bandwidth=1.0, grid=(0.0, 1.0, 3)
    )
    root_two_pi = math.sqrt(2.0 * math.pi)
    phi0 = 1.0 / root_two_pi
    phi_half = math.exp(-0.5 * 0.5**2) / root_two_pi
    phi1 = math.exp(-0.5) / root_two_pi
    assert [x for x, _ in points] == [0.0, 0.5, 1.0]
    assert [density for _, density in points] == pytest.approx(
        [(phi0 + phi1) / 2.0, phi_half, (phi0 + phi1) / 2.0]
    )


def test_gaussian_kde_default_grid_has_100_inclusive_points() -> None:
    values = [0.0, 1.0, 2.0, 4.0]
    bandwidth = stats.silverman_bandwidth(values, "value")
    points = stats.gaussian_kde(values, "value")
    assert len(points) == 100
    assert points[0][0] == pytest.approx(min(values) - 3.0 * bandwidth)
    assert points[-1][0] == pytest.approx(max(values) + 3.0 * bandwidth)


def test_gaussian_kde_contract_errors() -> None:
    with pytest.raises(ValueError, match="at least 2"):
        stats.gaussian_kde([1.0], "value", bandwidth=1.0)
    with pytest.raises(ValueError, match="non-finite density"):
        stats.gaussian_kde(
            [0.0, 1.0], "value", bandwidth=5e-324, grid=(0.0, 1.0, 2)
        )


def test_tukey_box_statistics_known_outlier_case() -> None:
    summary = stats.tukey_box_statistics([1.0, 2.0, 3.0, 4.0, 100.0], whisker=1.5)
    assert summary == stats.BoxStatistics(
        q1=2.0, median=3.0, q3=4.0, lo=1.0, hi=4.0
    )


def test_tukey_whiskers_never_start_inside_the_box() -> None:
    summary = stats.tukey_box_statistics([0.0, 10.0, 10.0, 11.0, 11.0], whisker=0)
    assert summary.lo <= summary.q1
    assert summary.hi >= summary.q3
    summary = stats.tukey_box_statistics([1.0, 1.0, 1.0, 100.0], whisker=0.1)
    assert summary.hi >= summary.q3


def test_tukey_box_statistics_type7_and_nearest_inside_fence() -> None:
    summary = stats.tukey_box_statistics([0.0, 1.0, 2.0, 3.0, 10.0, 11.0], whisker=1.5)
    assert summary.q1 == 1.25
    assert summary.median == 2.5
    assert summary.q3 == 8.25
    assert summary.lo == 0.0
    assert summary.hi == 11.0




@pytest.mark.parametrize("choice", [{"width": 0.2}, {"width": 0.1}, {"count": 19}, {}])
def test_decimal_values_on_a_bin_edge_count_in_the_bin_above(choice: dict) -> None:
    from fractions import Fraction

    texts = [f"{i // 10}.{i % 10}" for i in range(20)]
    values = [float(text) for text in texts]
    edges = stats.bin_edges(values, "score", **choice)
    exact = [Fraction(repr(edge)) for edge in edges]
    expected = [
        sum(lo <= Fraction(text) < hi or (hi == exact[-1] and Fraction(text) == hi)
            for text in texts)
        for lo, hi in zip(exact, exact[1:])
    ]
    assert list(stats.bin_counts(values, edges, "score")) == expected
    if choice.get("width") == 0.2:
        assert set(expected) == {2}


def test_automatic_bins_of_small_decimals_have_exact_edges() -> None:
    values = [0, 5e-6, 1e-5, 1.2e-5, 1.5e-5]
    edges = stats.bin_edges(values, "x")
    assert edges == (0.0, 5e-6, 1e-5, 1.5e-5)
    assert stats.bin_counts(values, edges, "x") == (1, 1, 3)


def test_default_density_grid_follows_the_bandwidth_past_an_outlier() -> None:
    points = stats.gaussian_kde([0.0, 1.0, 2.0, 3.0, 4.0, 1000.0], "value")
    area = sum((b[0] - a[0]) * (a[1] + b[1]) / 2 for a, b in zip(points, points[1:]))
    assert area == pytest.approx(1.0, abs=0.005)
    with pytest.raises(ValueError, match="times its smoothing bandwidth"):
        stats.gaussian_kde([0.0, 1.0, 2.0, 3.0, 4.0, 1e6], "value")
