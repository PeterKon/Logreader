from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from .theme import THEME_COLORS


def stroke(path, *points):
    path.moveTo(QPointF(*points[0]))
    for point in points[1:]:
        path.lineTo(QPointF(*point))


PLUS_PATH = QPainterPath()
stroke(PLUS_PATH, (3.5, 7.5), (11.5, 7.5))
stroke(PLUS_PATH, (7.5, 3.5), (7.5, 11.5))

NAME_TAG_PATH = QPainterPath()
stroke(NAME_TAG_PATH, (1, 1), (7, 1), (13, 7), (7, 13), (1, 7))
NAME_TAG_PATH.closeSubpath()
NAME_TAG_PATH.addEllipse(QPointF(4.4, 4.4), 1.1, 1.1)

SAVE_PATH = QPainterPath()
stroke(SAVE_PATH, (11, 1.5), (12.5, 3), (12.5, 12.5), (1.5, 12.5), (1.5, 1.5), (11, 1.5))
stroke(SAVE_PATH, (4, 1.5), (4, 5), (9.5, 5), (9.5, 1.5))
stroke(SAVE_PATH, (4, 12.5), (4, 8), (10, 8), (10, 12.5))

FOLDER_PATH = QPainterPath()
stroke(FOLDER_PATH, (1.5, 11.5), (1.5, 2.5), (5, 2.5), (6.5, 4), (12, 4), (12, 6))
stroke(FOLDER_PATH, (1.5, 11.5), (3.5, 6), (13, 6), (11, 11.5), (1.5, 11.5))

RELOAD_PATH = QPainterPath()
_reload_circle = QRectF(1.45, 1.45, 11.1, 11.1)
RELOAD_PATH.arcMoveTo(_reload_circle, 31)
RELOAD_PATH.arcTo(_reload_circle, 31, 302)
stroke(RELOAD_PATH, (12.5, 1.1), (12.5, 4.5), (9, 4.5))

EXPORT_PATH = QPainterPath()
stroke(EXPORT_PATH, (1.6, 8.6), (1.6, 12.3), (12.4, 12.3), (12.4, 8.6))
stroke(EXPORT_PATH, (7, 1.4), (7, 9.1))
stroke(EXPORT_PATH, (3.9, 4.6), (7, 1.4), (10.1, 4.6))

SESSION_PATH = QPainterPath()
SESSION_PATH.addRoundedRect(QRectF(1.5, 1.5, 11, 10.75), 1.2, 1.2)
stroke(SESSION_PATH, (1.7, 5.2), (12.35, 5.2))
stroke(SESSION_PATH, (6, 1.75), (6, 5.1))

PROFILE_PATH = QPainterPath()
for y, x in ((3, 9), (7, 4), (11, 8)):
    stroke(PROFILE_PATH, (1, y), (x - 1.5, y))
    stroke(PROFILE_PATH, (x + 1.5, y), (13, y))
    PROFILE_PATH.addEllipse(QPointF(x, y), 1.5, 1.5)

KEYBOARD_PATH = QPainterPath()
KEYBOARD_PATH.addRoundedRect(0.5, 2.5, 13, 9, 1.5, 1.5)
for x in (3, 5.5, 8, 10.5):
    stroke(KEYBOARD_PATH, (x, 5.5), (x + 0.3, 5.5))
stroke(KEYBOARD_PATH, (4.5, 8.5), (9.5, 8.5))


def menu_icon(
    path: QPainterPath, *, width: int = 16, enabled_color: str = THEME_COLORS["ui_muted"], stroke_width: float = 1.2,
) -> QIcon:
    icon = QIcon()
    for enabled in (True, False):
        color = QColor(enabled_color if enabled else THEME_COLORS["ui_disabled_text"])
        for scale in (1, 2, 3):
            pixmap = QPixmap(width * scale, 16 * scale)
            pixmap.setDevicePixelRatio(scale)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.translate(1, 1)
            painter.setPen(QPen(color, stroke_width, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)
            painter.end()
            modes = (QIcon.Mode.Normal, QIcon.Mode.Active, QIcon.Mode.Selected) if enabled else (QIcon.Mode.Disabled,)
            for mode in modes:
                icon.addPixmap(pixmap, mode)
    return icon
