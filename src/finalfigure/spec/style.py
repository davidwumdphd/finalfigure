"""The figure-wide sizes, in points, and the checks a figure or page can ask for."""

from finalfigure.spec.properties import Bool, Float, List

STYLE = {
    "label_size_pt": Float(gt=0), "tick_label_size_pt": Float(gt=0), "title_size_pt": Float(gt=0),
    "axis_width_pt": Float(ge=0), "gridline_width_pt": Float(ge=0), "leader_width_pt": Float(ge=0),
    "point_radius_pt": Float(gt=0), "line_width_pt": Float(ge=0),
}

CHECKS = {
    "type_sizes": List(Float(gt=0), min_items=1), "overlaps": Bool(), "trimmed": Bool(),
    "image_dpi": Float(gt=0),
}
