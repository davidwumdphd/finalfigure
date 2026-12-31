"""Project style defaults remain stable across independent figures and saves."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from _marks_cases import _walk
import finalfigure as ff
from finalfigure import geom
from finalfigure.scales.color import SequentialColorScale
from finalfigure.spec.data import HashMismatchError


LEVELS = ("A", "B", "C", "D", "E")
COLORS = ("#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00")


@pytest.mark.parametrize("domain, midpoint", [
    ((-2e-15, 3e-15), 0), ((1e12, 1e12 + 2), 1e12 + 0.1),
])
def test_midpoint_validation_does_not_scale_tolerance_by_offset(domain, midpoint) -> None:
    with pytest.raises(ValueError, match="symmetric"):
        ff.ContinuousStyle(domain, midpoint=midpoint)


def test_midpoint_accepts_binary64_rounding_of_symmetric_decimal_limits() -> None:
    scale = ff.ContinuousStyle((-0.1, 0.3), midpoint=0.1).scale()
    color = SequentialColorScale.from_hex(tuple(scale.domain), scale.range_)(0.1)
    assert (color.r, color.g, color.b) == pytest.approx((247 / 255,) * 3)


def test_profile_version_is_an_exact_integer(tmp_path: Path) -> None:
    path = ff.StyleProfile().save(tmp_path / "style.json")
    payload = json.loads(path.read_text())
    payload["version"] = True
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="version"):
        ff.StyleProfile.load(path)


def _figure(levels: tuple[str, ...], *, axis: str = "numeric") -> ff.FigureBuilder:
    x = (["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04", "2026-01-05"]
         if axis == "temporal" else [1, 2, 3, 4, 5])
    indices = [LEVELS.index(level) for level in levels]
    data = {"id": [f"row-{level}" for level in levels], "group": list(levels),
            "x": [x[i] for i in indices], "y": [i + 1 for i in indices]}
    if axis == "log":
        data = {"id": [f"row-{level}-{n}" for level in levels for n in (0, 1)],
                "group": [level for level in levels for _ in (0, 1)],
                "x": [x[i] + n * 0.1 for i in indices for n in (0, 1)],
                "y": [i + 1 + n * 0.1 for i in indices for n in (0, 1)]}
    figure = ff.Figure(data, id="shared-factor").add(
        ff.point(), key="id", x="x", y="y", color="group",
    ).scale(y=ff.linear(domain=[0, 6], ticks=[0, 3, 6], tick_labels=["0", "3", "6"]))
    if axis == "temporal":
        return figure.scale(x=ff.temporal(
            domain=["2026-01-01", "2026-01-05"],
            ticks=["2026-01-01", "2026-01-05"], tick_labels=["Start", "End"],
        ))
    if axis == "log":
        return figure.add(ff.line(), key="id", x="x", y="y", color="group").scale(
            x=ff.log(domain=[1, 10], ticks=[1, 10], tick_labels=["1", "10"]),
        )
    return figure.scale(x=ff.linear(domain=[0, 6], ticks=[0, 3, 6], tick_labels=["0", "3", "6"]))


def _point_colors(figure: ff.FigureBuilder) -> dict[str, geom.RGB]:
    document = figure.resolve()
    symbols = {symbol.id: symbol.path.fill for symbol in document.symbols}
    return {key: symbols[item.symbol_id]
            for _, item in _walk(document.root) if isinstance(item, geom.Markers)
            for key in item.keys or ()}


def _rgb(hex_color: str) -> geom.RGB:
    return geom.RGB(*(int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)))


def test_five_level_mapping_survives_subset_and_row_order() -> None:
    profile = ff.StyleProfile(factors={"group": ff.FactorStyle(LEVELS, COLORS)})
    full = _figure(LEVELS).profile(profile)
    subset = _figure(("C", "A")).profile(profile)
    assert subset.spec().scales["color"].levels == ["A", "C"]
    assert subset.spec().scales["color"].range_ == [COLORS[0], COLORS[2]]
    full_colors = _point_colors(full)
    subset_colors = _point_colors(subset)
    assert subset_colors
    assert subset_colors == {"row-A": _rgb(COLORS[0]), "row-C": _rgb(COLORS[2])}
    assert all(full_colors[key] == color for key, color in subset_colors.items())
    assert subset.to_svg() == _figure(("A", "C")).profile(profile).to_svg()


def test_saved_figure_contains_concrete_defaults_without_profile(tmp_path: Path) -> None:
    figure = _figure(("C", "A")).profile(ff.StyleProfile(
        factors={"group": ff.FactorStyle(LEVELS, COLORS, title="Shared groups")},
    ))
    path = figure.save(tmp_path)
    payload = json.loads(path.read_text())
    assert "profile" not in payload
    assert ff.Figure.load(path).to_svg() == figure.to_svg()
    assert ff.Figure.load(path).to_pdf() == figure.to_pdf()


def test_profile_save_load_preserves_authoring_configuration(tmp_path: Path) -> None:
    profile = ff.StyleProfile(
        theme="presentation",
        factors={"group": ff.FactorStyle(LEVELS, COLORS, legend="complete", title="Groups")},
        continuous={"score": ff.ContinuousStyle(
            [-2, 2], reverse=True, midpoint=0, ticks=[-2, 0, 2],
            tick_labels=["Low", "Neutral", "High"],
        )},
    )
    path = profile.save(tmp_path / "style.json")
    loaded = ff.StyleProfile.load(path)
    assert loaded == profile
    assert _figure(("C", "A")).profile(loaded).to_svg() == _figure(("C", "A")).profile(profile).to_svg()
    second = loaded.save(tmp_path / "style-again.json")
    assert path.read_bytes() == second.read_bytes()


def test_factor_unknown_categories_and_palette_overflow_raise() -> None:
    with pytest.raises(ValueError, match="unknown levels"):
        ff.FactorStyle(LEVELS).scale("group", observed=["A", "Other"])
    figure = ff.Figure({"group": ["Other"], "x": [1], "y": [2]}).add(
        ff.point(), x="x", y="y", color="group",
    )
    with pytest.raises(ValueError, match="unknown levels"):
        figure.profile(ff.StyleProfile(factors={"group": ff.FactorStyle(LEVELS)}))
    with pytest.raises(ValueError):
        ff.FactorStyle([str(i) for i in range(11)], "tableau10")


def test_refdata_profiles_require_root_and_verify_raw_hash(tmp_path: Path) -> None:
    raw = b"id,group,x,y\nrow-C,C,3,3\nrow-A,A,1,1\n"
    (tmp_path / "data.csv").write_bytes(raw)
    source = ff.RefData("data.csv", hashlib.sha256(raw).hexdigest(), "csv",
                        dtypes={"id": "str", "group": "str", "x": "f64", "y": "f64"})
    figure = ff.Figure(source, id="shared-factor").add(
        ff.point(), key="id", x="x", y="y", color="group",
    ).scale(x=ff.linear(domain=[0, 6], ticks=[0, 3, 6], tick_labels=["0", "3", "6"]),
            y=ff.linear(domain=[0, 6], ticks=[0, 3, 6], tick_labels=["0", "3", "6"]))
    profile = ff.StyleProfile(factors={"group": ff.FactorStyle(LEVELS, COLORS)})
    with pytest.raises(ValueError, match="requires root"):
        figure.profile(profile)
    compiled = figure.profile(profile, root=tmp_path)
    assert compiled.to_svg(root=tmp_path) == _figure(("C", "A")).profile(profile).to_svg()
    (tmp_path / "data.csv").write_bytes(raw + b"row-E,E,5,5\n")
    with pytest.raises(HashMismatchError):
        figure.profile(profile, root=tmp_path)


def test_continuous_limits_direction_and_neutral_center(tmp_path: Path) -> None:
    style = ff.ContinuousStyle([-5, 5], midpoint=0)
    reverse = ff.ContinuousStyle([-5, 5], midpoint=0, reverse=True)
    scale = style.scale()
    runtime = SequentialColorScale.from_hex(tuple(scale.domain), scale.range_)
    reversed_runtime = SequentialColorScale.from_hex(tuple(reverse.scale().domain), reverse.scale().range_)
    assert runtime(-5) == _rgb("#67001F")
    assert runtime(5) == _rgb("#053061")
    assert runtime(0) == _rgb("#F7F7F7")
    assert reversed_runtime(-5) == runtime(5)
    assert reversed_runtime(5) == runtime(-5)
    profile = ff.StyleProfile(continuous={"score": style})
    for values in ([0, 1], [-5, 5]):
        figure = ff.Figure({"x": [1, 2], "y": [1, 2], "score": values}).add(
            ff.point(), x="x", y="y", color="score",
        ).profile(profile)
        assert figure.spec().scales["color"].domain == [-5, 5]
        assert figure.spec().scales["color"].ticks == [-5, 0, 5]
        document = figure.resolve()
        assert {symbol.path.fill for symbol in document.symbols} == {runtime(v) for v in values}
        colorbar_text = {item.text for group, item in _walk(document.root)
                         if group.role == "legend" and isinstance(item, geom.GlyphRun)}
        assert {"score", "-5", "0", "5"} <= colorbar_text
        assert ff.Figure.load(figure.save(tmp_path)).to_svg() == figure.to_svg()


def test_explicit_scales_guides_theme_and_mark_sizes_win() -> None:
    original = _figure(("A", "C")).add(
        ff.line(width=4), x="x", y="y", color="group",
    ).theme("presentation").guide(legend="none").scale(
        color=ff.categorical("group", levels=["C", "A"], range=["#000000", "#FFFFFF"]),
    )
    original = original._with(layers=[
        original.spec().layers[0].clone(mark=ff.point(r=5)), original.spec().layers[1],
    ])
    before = original.to_json()
    compiled = original.profile(ff.StyleProfile(
        factors={"group": ff.FactorStyle(LEVELS, title="Profile title")},
    ))
    assert original.to_json() == before
    assert compiled.spec().theme_ref == "presentation"
    assert compiled.spec().scales["color"].levels == ["C", "A"]
    assert compiled.spec().scales["color"].range_ == ["#000000", "#FFFFFF"]
    assert len(compiled.spec().guides) == 1
    assert compiled.spec().guides[0].channel == "none"
    assert compiled.spec().layers[0].mark.r == 5
    assert compiled.spec().layers[1].mark.width == 4


def test_a_choice_equal_to_the_default_still_wins(tmp_path: Path) -> None:
    data = {"x": [1, 2], "y": [1, 2]}
    profile = ff.StyleProfile(theme="presentation")

    def styled(figure: ff.FigureBuilder) -> tuple[str, float, float]:
        spec = figure.profile(profile).spec()
        return spec.theme_ref, spec.layers[0].mark.r, spec.layers[1].mark.width

    plain = ff.Figure(data).add(ff.point(), x="x", y="y").add(ff.line(), x="x", y="y")
    chosen = ff.Figure(data).add(ff.point(r=3.5), x="x", y="y").add(ff.line(width=1.5), x="x", y="y")
    assert styled(plain) == styled(ff.Figure.load(plain.save(tmp_path))) == ("presentation", 3.8, 1.8)
    assert styled(chosen.theme("house")) == ("house", 3.5, 1.5)


def test_profile_rejects_mixed_color_fields_without_explicit_scale() -> None:
    figure = ff.Figure({"x": [1, 2], "y": [1, 2], "group": ["A", "C"], "other": ["A", "C"]}).add(
        ff.point(), x="x", y="y", color="group",
    ).add(ff.line(), x="x", y="y", color="other")
    profile = ff.StyleProfile(factors={"group": ff.FactorStyle(LEVELS), "other": ff.FactorStyle(LEVELS)})
    with pytest.raises(ValueError, match="one shared color field"):
        figure.profile(profile)


@pytest.mark.parametrize("kwargs", [
    {"levels": ["A", "A"]},
    {"levels": ["A"], "colors": "redblue"},
])
def test_invalid_factor_configuration_raises(kwargs: dict) -> None:
    with pytest.raises((TypeError, ValueError)):
        ff.FactorStyle(**kwargs)


@pytest.mark.parametrize("kwargs", [
    {"domain": [1, 1]},
    {"domain": [-2, 2], "ticks": [0, -2]},
    {"domain": [-2, 2], "ticks": [0], "tick_labels": []},
])
def test_invalid_continuous_configuration_raises(kwargs: dict) -> None:
    with pytest.raises((TypeError, ValueError)):
        ff.ContinuousStyle(**kwargs)


def test_invalid_profile_configuration_and_versions_raise(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        ff.StyleProfile(factors={"group": "tableau10"})
    with pytest.raises(ValueError, match="both categorical and continuous"):
        ff.StyleProfile(factors={"group": ff.FactorStyle(LEVELS)},
                        continuous={"group": ff.ContinuousStyle([0, 1])})
    with pytest.raises(TypeError, match="StyleProfile"):
        _figure(("A", "C")).profile("publication")
    path = tmp_path / "unsupported.json"
    path.write_text(json.dumps({"version": 2, "theme": "publication", "factors": {}, "continuous": {}}))
    with pytest.raises(ValueError, match="version 1"):
        ff.StyleProfile.load(path)
