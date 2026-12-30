from PySide6.QtCore import QRectF
from PySide6.QtGui import QIcon, QPainterPath, QTransform

from .menu_icons import RELOAD_PATH, menu_icon, stroke
from .theme import THEME_COLORS


def _navigation_icons(*, width: int = 16) -> dict[str, QIcon]:
    source = QPainterPath()
    stroke(source, (8, 1), (2, 1), (2, 13), (12, 13), (12, 5), (8, 1), (8, 5), (12, 5))
    stroke(source, (4.5, 8), (9.5, 8))
    stroke(source, (4.5, 10.5), (9.5, 10.5))
    results = QPainterPath()
    for y, left, right in ((3, 1, 13), (7, 3, 11), (11, 5, 9)):
        stroke(results, (left, y), (right, y))
    # Center the strokes on pixels at 100% scaling so the thin lines have a solid core.
    source.translate(0.5, 0.5)
    results.translate(0, 0.5)
    return {"source": menu_icon(source, width=width), "results": menu_icon(results, width=width)}


def toolbar_navigation_icons(*, width: int) -> dict[str, QIcon]:
    icons = _navigation_icons(width=width)
    for name, tip, ends in (("previous", 4.5, 9), ("next", 9.5, 5)):
        path = QPainterPath()
        stroke(path, (2.5, ends), (7, tip), (11.5, ends))
        icons[name] = menu_icon(path, enabled_color=THEME_COLORS["ui_text"])
    return icons


def view_menu_icons() -> dict[str, QIcon]:
    icons = _navigation_icons()
    font = QPainterPath()
    stroke(font, (1.5, 4), (1.5, 1.5), (12.5, 1.5), (12.5, 4))
    stroke(font, (7, 1.5), (7, 12.5))
    stroke(font, (4.5, 12.5), (9.5, 12.5))
    icons["font"] = menu_icon(font)
    for name in ("zoom", "zoom_in", "zoom_out"):
        path = QPainterPath()
        path.addEllipse(QRectF(1, 1, 9, 9))
        stroke(path, (8.7, 8.7), (12.5, 12.5))
        if name != "zoom":
            stroke(path, (3.5, 5.5), (7.5, 5.5))
        if name == "zoom_in":
            stroke(path, (5.5, 3.5), (5.5, 7.5))
        icons[name] = menu_icon(path)
    icons["reset"] = menu_icon(QTransform().translate(14, 0).scale(-1, 1).map(RELOAD_PATH))
    return icons
