"""A row is left out of a drawing only when the figure says so."""

import pytest

import finalfigure as ff
from finalfigure.resolve import ResolveError


def _two_layers(line_group: list[str], point_group: list[str], **scale) -> ff.Figure:
    return (
        ff.Figure({"x": [1.0, 2.0], "y": [1.0, 2.0], "a": line_group, "b": point_group})
        .add(ff.line(), x="x", y="y", color="a")
        .add(ff.point(), x="x", y="y", color="b")
        .scale(
            x=ff.linear(domain=(0, 3), ticks=(0, 3), tick_labels=("0", "3")),
            y=ff.linear(domain=(0, 3), ticks=(0, 3), tick_labels=("0", "3")),
            color=ff.categorical("a", **scale),
        )
        .frame(left=40, right=80, top=20, bottom=40)
    )


@pytest.mark.parametrize(
    ("line_group", "point_group", "problem"),
    [
        (["A", ""], ["A", "A"], "color column 'a' has a blank group at row '1'"),
        (["A", "A"], ["A", ""], "color column 'b' has a blank group at row '1'"),
        (["A", "A"], ["A", "Typo"], "color column 'b' has the unlisted group 'Typo' at row '1'"),
    ],
)
def test_undrawn_rows_need_explicit_permission(line_group, point_group, problem) -> None:
    with pytest.raises(ResolveError) as caught:
        _two_layers(line_group, point_group).resolve()
    assert problem in str(caught.value.__cause__)
    if "" in line_group + point_group:
        _two_layers(line_group, point_group, blank="skip").resolve()
    else:
        _two_layers(line_group, point_group, levels=["A", "Typo"]).resolve()


def test_short_color_list_is_rejected() -> None:
    plot = _two_layers(["A", "B"], ["A", "B"], levels=["A", "B"], range=["#112233"])
    with pytest.raises(ResolveError) as caught:
        plot.resolve()
    assert "1 colors for 2 groups" in str(caught.value.__cause__)


def _declared(plot: ff.FigureBuilder) -> ff.FigureBuilder:
    axis = ff.linear(domain=[0, 5], ticks=[0, 5], tick_labels=["0", "5"])
    return plot.size(380, 280, unit="pt").frame(45, 100, 45, 45).scale(x=axis, y=axis)


def test_number_groups_missing_from_the_first_layer_are_rejected() -> None:
    data = {"x": [1, 2, 3, 4], "y": [1, 2, 3, 4], "a": [1, 1, 2, 2], "b": [1, 1, 3, 3]}
    plot = _declared(ff.Figure(data, id="t").add(ff.line(), x="x", y="y", color="a")
                     .add(ff.point(), x="x", y="y", color="b"))
    with pytest.raises(ResolveError) as error:
        plot.resolve()
    assert "the unlisted group '3'" in str(error.value.__cause__)


@pytest.mark.parametrize(("mark", "name"), [(ff.point(), "colur"), (ff.line(), "group")])
def test_a_hand_set_frame_rejects_settings_the_mark_does_not_use(mark: object, name: str) -> None:
    data = {"x": [1, 2], "y": [1, 2], "id": ["a", "b"]}
    with pytest.raises(ResolveError) as error:
        _declared(ff.Figure(data, id="t").add(mark, x="x", y="y", **{name: "id"})).resolve()
    assert f"does not use '{name}'" in str(error.value.__cause__)


def test_an_area_is_split_into_its_groups_in_their_colors() -> None:
    data = {"x": [1, 2, 1, 2], "y": [1, 2, 3, 4], "hi": [2, 3, 4, 5], "g": list("AABB")}
    plot = _declared(ff.Figure(data, id="t", x="x", y="y", color="g")
                     .add(ff.area(), y2="hi").add(ff.point()))
    marks = next(group for _, group in plot.resolve().root.items if group.id == "series")
    shapes = {area.id: area.items[0][1] for _, area in marks.items}
    assert shapes.keys() == {"area/A", "area/B"}
    assert shapes["area/A"].fill != shapes["area/B"].fill
