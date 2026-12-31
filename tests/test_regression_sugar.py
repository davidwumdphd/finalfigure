"""Build-time ``FigureBuilder.regression`` expansion and declared-path proof."""



import finalfigure as ff


def test_fit_stays_inside_its_band_on_a_log_axis() -> None:
    figure = (
        ff.Figure({"dose": [1, 3, 10, 40, 100], "response": [2, 2, 11, 39, 101]}, id="log-fit")
        .size(406.0, 267.0, unit="pt")
        .regression("dose", "response")
        .scale(
            x=ff.log(domain=[1, 100], ticks=[1, 10, 100], tick_labels=["1", "10", "100"]),
            y=ff.linear(domain=[-10, 110], ticks=[0, 100], tick_labels=["0", "100"]),
        )
        .frame(45, 60, 40, 45)
    )
    paths = [path for _, outer in figure.resolve().root.items if outer.role == "mark"
             for _, inner in outer.items if hasattr(inner, "items")
             for _, path in inner.items if hasattr(path, "points")]
    line = next(p for p in paths if p.stroke is not None)
    band = next(p for p in paths if p.fill is not None)
    xs, ys = line.points[::2], line.points[1::2]
    edges = dict.fromkeys(band.points[::2])
    for x, y in zip(xs, ys):
        assert x in edges
        rows = [q for p, q in zip(band.points[::2], band.points[1::2]) if p == x]
        assert min(rows) <= y <= max(rows)
    assert len(xs) == 100
