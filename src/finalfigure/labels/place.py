"""Place direct labels around their points: deterministic and greedy.

Pinned labels go first and never move. Each free label then takes the best-scoring of 24
candidate boxes (8 compass directions at 3 distances), in the order of the anchors. If any label still overlaps something, a bounded number of small pushes
spreads the free labels apart. All coordinates are page points, y down.
"""

from dataclasses import dataclass

_DIAGONAL = 0.7071067811865476
# Most preferred direction first.
_DIRECTIONS: tuple[tuple[float, float], ...] = (
    (1.0, 0.0),
    (_DIAGONAL, -_DIAGONAL),
    (_DIAGONAL, _DIAGONAL),
    (0.0, -1.0),
    (0.0, 1.0),
    (-1.0, 0.0),
    (-_DIAGONAL, -_DIAGONAL),
    (-_DIAGONAL, _DIAGONAL),
)
_GAPS_PT = (4.0, 10.0, 18.0)
# Clear space kept around every label box. The text is drawn this far right of and below it.
PADDING_PT = 1.0
_MIN_LEADER_PT = 6.0
_LEADER_AIM = 0.35  # share of the way from the box edge to its center
_LEADER_TEXT_GAP_PT = 1.5
_RELAX_PASSES = 30


@dataclass(frozen=True, slots=True)
class Anchor:
    """The point a label belongs to, named by its stable key."""

    key: str
    x: float
    y: float


@dataclass(frozen=True, slots=True)
class Obstacle:
    """A circle no label should cover."""

    x: float
    y: float
    r: float


@dataclass(frozen=True, slots=True)
class Pin:
    """A saved offset from the anchor to the label box's top left corner."""

    key: str
    dx: float
    dy: float


@dataclass(frozen=True, slots=True)
class LabelBox:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def padded(self) -> "LabelBox":
        return LabelBox(self.x0 - PADDING_PT, self.y0 - PADDING_PT,
                        self.x1 + PADDING_PT, self.y1 + PADDING_PT)

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2.0

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2.0


@dataclass(frozen=True, slots=True)
class Placement:
    key: str
    box: LabelBox
    dx: float
    dy: float
    leader: tuple[float, float, float, float] | None


def _candidates(anchor: Anchor, w: float, h: float) -> list[LabelBox]:
    """Every candidate box, most preferred first. The box edge clears the anchor by the gap."""
    out = []
    for gap in _GAPS_PT:
        for ux, uy in _DIRECTIONS:
            x0 = anchor.x + ux * (gap + w / 2.0) - w / 2.0
            y0 = anchor.y + uy * (gap + h / 2.0) - h / 2.0
            out.append(LabelBox(x0, y0, x0 + w, y0 + h))
    return out


def _overlap(a: LabelBox, b: LabelBox) -> float:
    dx = min(a.x1, b.x1) - max(a.x0, b.x0)
    dy = min(a.y1, b.y1) - max(a.y0, b.y0)
    return dx * dy if dx > 0.0 and dy > 0.0 else 0.0


def _clamp(value: float, low: float, high: float) -> float:
    return min(max(value, low), high)


def _distance(x: float, y: float, box: LabelBox) -> float:
    """From a point to the nearest point of the box, 0 inside it."""
    dx = x - _clamp(x, box.x0, box.x1)
    dy = y - _clamp(y, box.y0, box.y1)
    return (dx * dx + dy * dy) ** 0.5


def _circle_overlap(c: Obstacle, b: LabelBox) -> float:
    return max(0.0, c.r - _distance(c.x, c.y, b)) * min(2.0 * c.r, b.x1 - b.x0, b.y1 - b.y0)


def _outside(box: LabelBox, panel: LabelBox) -> float:
    return max(0.0, (box.x1 - box.x0) * (box.y1 - box.y0) - _overlap(box, panel))


def _orient(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (by - ay) * (cx - bx) - (bx - ax) * (cy - by)


def _segments_cross(a: tuple[float, float, float, float],
                    b: tuple[float, float, float, float]) -> bool:
    return (
        (_orient(*a, b[0], b[1]) > 0.0) != (_orient(*a, b[2], b[3]) > 0.0)
        and (_orient(*b, a[0], a[1]) > 0.0) != (_orient(*b, a[2], a[3]) > 0.0)
    )


def _leader(anchor: Anchor, box: LabelBox) -> tuple[float, float, float, float] | None:
    """The line from a point to just short of its text, or None when they are close."""
    if _distance(anchor.x, anchor.y, box) < _MIN_LEADER_PT:
        return None
    ax, ay = anchor.x, anchor.y
    px, py = _clamp(ax, box.x0, box.x1), _clamp(ay, box.y0, box.y1)
    px += (box.cx - px) * _LEADER_AIM
    py += (box.cy - py) * _LEADER_AIM
    # The aim is inside this widened box, so the line enters it at the later of the
    # crossings with the two sides that face the anchor.
    low, high = PADDING_PT - _LEADER_TEXT_GAP_PT, PADDING_PT + _LEADER_TEXT_GAP_PT
    entry = max(
        (side - start) / (end - start)
        for start, end, near, far in (
            (ax, px, box.x0 + low, box.x1 + high),
            (ay, py, box.y0 + low, box.y1 + high),
        )
        if not near <= start <= far
        for side in (near if start < near else far,)
    )
    return (ax, ay, ax + (px - ax) * entry, ay + (py - ay) * entry)


def _push_from_box(a: LabelBox, b: LabelBox) -> tuple[float, float]:
    """The smaller single-axis move that takes ``a`` off ``b``."""
    ovx = min(a.x1, b.x1) - max(a.x0, b.x0)
    ovy = min(a.y1, b.y1) - max(a.y0, b.y0)
    if ovx <= 0.0 or ovy <= 0.0:
        return (0.0, 0.0)
    if ovx <= ovy:
        return (ovx if a.cx >= b.cx else -ovx, 0.0)
    return (0.0, ovy if a.cy >= b.cy else -ovy)


def _push_from_circle(b: LabelBox, c: Obstacle) -> tuple[float, float]:
    """The move that takes a box out of a circle, away from the circle's center."""
    depth = c.r - _distance(c.x, c.y, b)
    if depth <= 0.0:
        return (0.0, 0.0)
    vx, vy = b.cx - c.x, b.cy - c.y
    length = (vx * vx + vy * vy) ** 0.5
    return (vx / length * depth, vy / length * depth) if length else (depth, 0.0)


def _relax(free: list[str], boxes: dict[str, LabelBox], pinned: list[LabelBox],
           obstacles: tuple[Obstacle, ...], panel: LabelBox) -> None:
    """Push overlapping free labels apart, inside the panel, for a fixed number of passes."""
    for _ in range(_RELAX_PASSES):
        padded = {key: boxes[key].padded for key in free}
        shifts: dict[str, tuple[float, float]] = {}
        for key in free:
            pushes = [_push_from_box(padded[key], padded[other]) for other in free if other != key]
            pushes += [_push_from_box(padded[key], pin) for pin in pinned]
            pushes += [_push_from_circle(padded[key], circle) for circle in obstacles]
            sx = sy = 0.0
            for dx, dy in pushes:
                sx += dx
                sy += dy
            shifts[key] = (sx, sy)
        for key, (sx, sy) in shifts.items():
            box = boxes[key]
            w = (box.x1 + sx * 0.5) - (box.x0 + sx * 0.5)
            h = (box.y1 + sy * 0.5) - (box.y0 + sy * 0.5)
            # A box larger than the panel keeps its low edge on the panel.
            x0 = max(panel.x0, min(box.x0 + sx * 0.5, panel.x1 - w))
            y0 = max(panel.y0, min(box.y0 + sy * 0.5, panel.y1 - h))
            boxes[key] = LabelBox(x0, y0, x0 + w, y0 + h)
        if sum(abs(sx) + abs(sy) for sx, sy in shifts.values()) < 0.01:
            break


def place_labels(
    anchors: tuple[Anchor, ...],
    sizes: dict[str, tuple[float, float]],
    obstacles: tuple[Obstacle, ...],
    pins: tuple[Pin, ...],
    panel_rect: tuple[float, float, float, float],
) -> tuple[Placement, ...]:
    """One placement per anchor, in their order. ``sizes`` gives each label's width and height."""
    px, py, pw, ph = panel_rect
    panel = LabelBox(px, py, px + pw, py + ph)
    by_key = {a.key: a for a in anchors}
    boxes: dict[str, LabelBox] = {}
    leaders: list[tuple[float, float, float, float]] = []

    # A pin for a label that has left the data is ignored.
    offsets = {pin.key: (pin.dx, pin.dy) for pin in pins if pin.key in by_key}
    for key, (dx, dy) in sorted(offsets.items()):
        x0, y0 = by_key[key].x + dx, by_key[key].y + dy
        boxes[key] = LabelBox(x0, y0, x0 + sizes[key][0], y0 + sizes[key][1])
        if (leader := _leader(by_key[key], boxes[key])) is not None:
            leaders.append(leader)
    pinned = [box.padded for box in boxes.values()]

    free = [key for key in by_key if key not in offsets]
    overlaps = False
    for key in free:
        anchor = by_key[key]
        placed = [box.padded for box in boxes.values()]
        best: tuple[float, float, LabelBox] | None = None
        for rank, box in enumerate(_candidates(anchor, *sizes[key])):
            padded = box.padded
            on_marks = sum(_circle_overlap(c, padded) for c in obstacles)
            on_labels = sum(_overlap(other, padded) for other in placed)
            line = (anchor.x, anchor.y, box.cx, box.cy)
            score = round(
                1000.0 * on_marks
                + 1000.0 * on_labels
                + 500.0 * _outside(box, panel)
                + _distance(anchor.x, anchor.y, box)
                + 4.0 * rank
                + 200.0 * sum(_segments_cross(line, other) for other in leaders),
                4,
            )
            if best is None or score < best[0]:
                best = (score, on_marks + on_labels, box)
        assert best is not None
        overlaps = overlaps or best[1] > 0.0
        boxes[key] = best[2]
        if (leader := _leader(anchor, best[2])) is not None:
            leaders.append(leader)

    if overlaps:
        _relax(free, boxes, pinned, obstacles, panel)
    return tuple(
        Placement(
            key, box, *offsets.get(key, (box.x0 - by_key[key].x, box.y0 - by_key[key].y)),
            _leader(by_key[key], box),
        )
        for key in by_key for box in [boxes[key]]
    )
