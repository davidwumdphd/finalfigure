"""Shared post-lowering mark-containment checks for inferred layouts."""

from finalfigure import ink
from finalfigure.geom import Document
from finalfigure.spec.nodes import Figure


# A third of a hairline. Rounding alone moves ink this far when large numbers differ little.
_MARK_CLEARANCE_TOL = 0.1


def _authored_domain_axes(fig: Figure) -> tuple[bool, bool]:
    """Whether the author set the range of the x axis, and of the y axis."""
    x, y = (getattr(fig.scales.get(channel), "domain", None) is not None for channel in ("x", "y"))
    return x, y


def _validate_inferred_mark_clearance(
    doc: Document,
    *,
    check_x: bool = True,
    check_y: bool = True,
    context: str = "layout",
    allowed_overflow: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0),
) -> None:
    """Reject marks that reach past the panel on an axis whose range was chosen for them.

    The padding depends on the panel and the panel on the padding, so the two may not have
    settled. The final shapes are measured, corner by corner, because allowing the full line
    width on every side would refuse many figures that fit. A range the author set is not
    checked. ``allowed_overflow`` is for a bar's outline on the baseline.
    """
    sides = ink.panel_overflow(doc)
    checked = (check_x, check_y, check_x, check_y)
    live = [
        (name, value - allowed)
        for name, value, allowed, on in zip(
            ("left", "top", "right", "bottom"),
            sides,
            allowed_overflow,
            checked,
        )
        if on and value > allowed + _MARK_CLEARANCE_TOL
    ]
    if not live:
        return
    escaped = ", ".join(f"{name} by {value:.3f}pt" for name, value in live)
    raise ValueError(
        f"inferred {context} leaves mark ink outside the panel ({escaped}), so the "
        "panel clip would slice it: the automatic domain and the mark's own "
        "stroke and join envelope did not reach a common fit. Enlarge the "
        "figure, reduce the mark size, or declare an explicit domain and frame"
    )


__all__ = ["_authored_domain_axes", "_validate_inferred_mark_clearance"]
