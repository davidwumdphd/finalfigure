"""The labeled scatter that the resolve, export and review tests share.

Data and override paths in its spec resolve against ``RESOLVE_ROOT``.
"""

import hashlib
from pathlib import Path

import _themes  # noqa: F401 - registers the theme
import finalfigure as ff

RESOLVE_ROOT = Path(__file__).resolve().parent / "fixtures" / "f0"


def build_pr_scatter_figure() -> ff.Figure:
    """A labeled scatter of synthetic organizations, one label pinned by a saved override."""
    csv = RESOLVE_ROOT / "fixtures" / "pr_scatter.csv"
    sha = hashlib.sha256(csv.read_bytes()).hexdigest()
    return (
        ff.Figure(
            ff.RefData(
                path="fixtures/pr_scatter.csv",
                sha256=sha,
                format="csv",
                dtypes={"model": "str", "org": "str", "key": "str",
                        "precision": "f64", "recall": "f64"},
            ),
            id="precision-recall",
        )
        .size(6.5, 4.5, unit="in")
        .theme("reference")
        .add(ff.point(r=3.5), key="key", x="precision", y="recall", color="org")
        .scale(x=ff.linear().nice(5), y=ff.linear().nice(5), color=ff.categorical("org"))
        .guide(axis="x", title="precision")
        .guide(axis="y", title="recall")
        .guide(legend="color")
        .annotate(ff.direct_labels(text="org", from_layer=0, overrides="fixtures/overrides.json"))
    )
