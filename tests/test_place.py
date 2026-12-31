"""The greedy label placer: preferences, obstacles and pins."""

import pytest

from finalfigure.labels.place import Anchor, LabelBox, Obstacle, Pin, _leader, place_labels

PANEL = (0.0, 0.0, 200.0, 200.0)


def _corners(box: LabelBox) -> tuple[float, float, float, float]:
    return (box.x0, box.y0, box.x1, box.y1)


@pytest.mark.parametrize(("obstacles", "corners"), [
    ((), (104.0, 95.0, 124.0, 105.0)),  # east first
    # The circle covers the east box and still touches the north one, so west is next.
    ((Obstacle(114.0, 100.0, 12.0),), (76.0, 95.0, 96.0, 105.0)),
])
def test_first_clear_preference_wins(obstacles, corners) -> None:
    (placed,) = place_labels((Anchor("a", 100.0, 100.0),), {"a": (20.0, 10.0)}, obstacles, (), PANEL)
    assert _corners(placed.box) == corners
    assert placed.leader is None  # too close to need one


def test_label_stays_inside_the_panel() -> None:
    (placed,) = place_labels((Anchor("a", 190.0, 100.0),), {"a": (20.0, 10.0)}, (), (), PANEL)
    assert placed.box.x1 <= 200.0


def test_labels_of_one_spot_spread_apart() -> None:
    anchors = tuple(Anchor(key, 50.0, 50.0) for key in "abcd")  # coincident, so all compete
    sizes = {a.key: (32.0, 12.0) for a in anchors}
    boxes = [placed.box for placed in place_labels(anchors, sizes, (), (), (0, 0, 100, 100))]
    assert not any(
        a.x0 < b.x1 and b.x0 < a.x1 and a.y0 < b.y1 and b.y0 < a.y1
        for i, a in enumerate(boxes) for b in boxes[i + 1:]
    )


def test_pin_stays_put_and_pushes_other_labels_away() -> None:
    anchors = (Anchor("p", 100.0, 100.0), Anchor("q", 108.0, 100.0))
    sizes = {"p": (20.0, 10.0), "q": (20.0, 10.0)}
    pins = (Pin("p", 4.0, -5.0), Pin("gone", 1.0, 1.0))
    p, q = place_labels(anchors, sizes, (), pins, PANEL)
    assert _corners(p.box) == (104.0, 95.0, 124.0, 105.0)
    assert (p.dx, p.dy) == (4.0, -5.0)
    assert q.box.x1 < 104.0 or q.box.x0 > 124.0 or q.box.y1 < 95.0 or q.box.y0 > 105.0


def test_leader_aims_into_the_box_and_stops_short_of_the_text() -> None:
    box = LabelBox(130.0, 150.0, 170.0, 162.0)
    assert _leader(Anchor("a", 126.0, 156.0), box) is None
    for x in range(90, 211, 5):
        for y in range(120, 191, 5):
            line = _leader(Anchor("a", x, y), box)
            if line is not None:
                _, _, x1, y1 = line
                gap = max(131.0 - x1, x1 - 171.0, 151.0 - y1, y1 - 163.0)
                assert gap == pytest.approx(1.5)
