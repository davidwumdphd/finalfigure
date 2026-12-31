"""Put finished drawings and their panel letters on one page."""

from dataclasses import replace

from finalfigure import guides
from finalfigure.geom import RGB, Document, FaceRef, GlyphRun, Group, Markers, Pos, Rect, Symbol


def _own_names(group: Group, name: str) -> Group:
    """``group`` with its symbols and fonts renamed so that no two panels share one."""
    items = []
    for pos, item in group.items:
        if isinstance(item, Group):
            item = _own_names(item, name)
        elif isinstance(item, Markers):
            item = replace(item, symbol_id=f"{name}/{item.symbol_id}")
        elif isinstance(item, GlyphRun):
            item = replace(item, font_id=f"{name}/{item.font_id}", child_id=name)
        items.append((pos, item))
    return replace(group, items=tuple(items))


class Assembly:
    def __init__(self) -> None:
        self.panels: list[tuple[Pos, Group]] = []
        self.letters: list[tuple[Pos, Group]] = []
        self.symbols: list[Symbol] = []

    def add_panel(self, name: str, doc: Document, x: float, y: float, *, clip: bool = False) -> None:
        """``clip`` cuts the panel off at the edge of its own page, as it is when drawn alone."""
        panel = replace(_own_names(doc.root, name), role="figure", id=f"fig/{name}")
        if clip:
            panel = replace(panel, clip=Rect(0.0, 0.0, doc.width_pt, doc.height_pt))
        self.panels.append((Pos(x, y), panel))
        self.symbols += (Symbol(f"{name}/{symbol.id}", symbol.path) for symbol in doc.symbols)

    def add_letter(
        self, name: str, text: str, x: float, y: float,
        *, font: bytes, font_id: str, size: float, color: RGB, weight: int,
    ) -> None:
        run = guides.ir_glyphrun(font, text, size, font_id, color, weight=weight)
        self.letters.append(
            (Pos(x, y), Group("annotation", f"panel-label/{name}", ((Pos(0.0, 0.0), run),)))
        )

    def document(
        self, width: float, height: float, *, id: str = "root", faces: tuple[FaceRef, ...] = (),
    ) -> Document:
        # Letters come last, so that no panel covers its own.
        root = Group("root", id, (*self.panels, *self.letters))
        return Document(width, height, root, tuple(self.symbols), faces)
