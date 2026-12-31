"""``finalfigure.__all__`` is pinned to an explicit allowlist, so every export is a
deliberate decision."""

from __future__ import annotations

import finalfigure

# The deliberate public surface. Additions are fine but must be GENERIC engine
# vocabulary and must be made here consciously, not by drive-by re-export.
PUBLIC_API = set("""
palette palette_names FactorStyle ContinuousStyle StyleProfile __version__ Figure FigureSpec FigureBuilder
ComposeBuilder ComposeSpec compose PageBuilder PageSpec page val field Value Field RefData InlineData
FontFace font_face resolve to_svg to_pdf to_png to_html savefig check read_svg plate PlateRow point text bar
line area rule rect_xy segment sig_bracket arc Point Text Bar Line Area Rule RectXY Segment SigBracket Arc
TransformSpec Bin Aggregate Regress Smooth Density BoxStats ContourTransform bin aggregate regress smooth
density box_stats sina Sina summary Summary survival Survival dose_response DoseResponse RiskTable table contour linear categorical temporal sequential band log LinearScale CategoricalScale
TemporalScale SequentialScale BandScale LogScale LayoutSpec DeclaredPanel declared_panel ImagePanel image FacetGrid
facet_grid direct_labels DirectLabel Annotation Guide Layer
PhysicalSize SpecValueError
""".split())


def test_public_surface_is_pinned_to_generic_vocabulary() -> None:
    assert set(finalfigure.__all__) == PUBLIC_API
