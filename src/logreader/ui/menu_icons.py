from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap

from .theme import THEME_COLORS

MENU_ICON_COLOR = "#ffffff"
MENU_ICON_STROKE = 1.5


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
stroke(SAVE_PATH, (10.5, 1.5), (12.5, 3.5), (12.5, 12.5), (1.5, 12.5), (1.5, 1.5))
SAVE_PATH.closeSubpath()
stroke(SAVE_PATH, (4.5, 1.5), (4.5, 4.5), (9.5, 4.5), (9.5, 1.5))
stroke(SAVE_PATH, (4.5, 12.5), (4.5, 8.5), (9.5, 8.5), (9.5, 12.5))

FOLDER_PATH = QPainterPath()
stroke(FOLDER_PATH, (0.5, 11.5), (0.5, 2.5), (5, 2.5), (6.8, 4.5), (12.5, 4.5), (12.5, 6.5))
stroke(FOLDER_PATH, (0.5, 11.5), (2.5, 6.5), (13.5, 6.5), (11.5, 11.5))
FOLDER_PATH.closeSubpath()

RELOAD_PATH = QPainterPath()
_reload_circle = QRectF(1.45, 1.45, 11.1, 11.1)
RELOAD_PATH.arcMoveTo(_reload_circle, 30)
RELOAD_PATH.arcTo(_reload_circle, 30, 304)
stroke(RELOAD_PATH, (12.5, 1), (12.5, 4.5), (9, 4.5))

EXPORT_PATH = QPainterPath()
stroke(EXPORT_PATH, (1.5, 8.5), (1.5, 12.5), (13.5, 12.5), (13.5, 8.5))
stroke(EXPORT_PATH, (7.5, 1.5), (7.5, 9))
stroke(EXPORT_PATH, (4, 5), (7.5, 1.5), (11, 5))

ERASER_PATH = QPainterPath()
stroke(ERASER_PATH, (7.5, 12.5), (4.2, 12.5), (0.8, 9.1), (8.4, 1.5), (13.1, 6.2), (6.8, 12.5))
stroke(ERASER_PATH, (4.3, 5.6), (9, 10.3))
stroke(ERASER_PATH, (5.5, 12.5), (13, 12.5))

SESSION_PATH = QPainterPath()
SESSION_PATH.addRoundedRect(QRectF(1.5, 1.5, 11, 11), 1.2, 1.2)
stroke(SESSION_PATH, (1.5, 5.5), (12.5, 5.5))
stroke(SESSION_PATH, (6.5, 1.5), (6.5, 5.5))

FILE_PATH = QPainterPath()
stroke(FILE_PATH, (3, 1), (8, 1), (11.5, 4.5), (11.5, 13), (3, 13))
FILE_PATH.closeSubpath()
stroke(FILE_PATH, (8, 1), (8, 4.5), (11.5, 4.5))
stroke(FILE_PATH, (5, 7), (9, 7))
stroke(FILE_PATH, (5, 9.5), (8, 9.5))

DELETE_PATH = QPainterPath()
stroke(DELETE_PATH, (1.5, 3.5), (12.5, 3.5))
stroke(DELETE_PATH, (4.5, 3.5), (4.5, 1.5), (8.5, 1.5), (8.5, 3.5))
stroke(DELETE_PATH, (2.5, 3.5), (3.5, 12.5), (10.5, 12.5), (11.5, 3.5))
stroke(DELETE_PATH, (5.5, 6.5), (5.5, 9.5))
stroke(DELETE_PATH, (8.5, 6.5), (8.5, 9.5))


def _sliders_path(rows, radius):
    path = QPainterPath()
    for y, x in rows:
        stroke(path, (1, y), (x - radius, y))
        stroke(path, (x + radius, y), (13, y))
        path.addEllipse(QPointF(x, y), radius, radius)
    return path


PROFILE_PATH = _sliders_path(((3.5, 9), (7.5, 4), (11.5, 8)), 1.5)
TAB_FILTERS_PATH = _sliders_path(((2.7, 5), (7, 9.7), (11.3, 4.3)), 1.3)

TABS_PATH = QPainterPath()
TABS_PATH.addRoundedRect(QRectF(0.5, 3.5, 10.5, 9), 1.3, 1.3)
stroke(TABS_PATH, (3, 1.5), (12, 1.5))
TABS_PATH.quadTo(13.5, 1.5, 13.5, 3)
TABS_PATH.lineTo(13.5, 9.5)
stroke(TABS_PATH, (0.5, 6.5), (11, 6.5))
stroke(TABS_PATH, (4.5, 3.5), (4.5, 6.5))

FILTER_PATH = QPainterPath()
stroke(FILTER_PATH, (1, 1.5), (13, 1.5), (8.5, 7), (8.5, 11), (5.5, 12.5), (5.5, 7))
FILTER_PATH.closeSubpath()

DOWN_PATH = QPainterPath()
stroke(DOWN_PATH, (3, 5.5), (7, 9.5), (11, 5.5))

BOOK_PATH = QPainterPath(QPointF(7, 3))
BOOK_PATH.cubicTo(5.3, 1.8, 2.8, 1.5, 0.5, 2)
BOOK_PATH.lineTo(0.5, 11.5)
BOOK_PATH.cubicTo(2.8, 11, 5.3, 11.3, 7, 12.5)
BOOK_PATH.cubicTo(8.7, 11.3, 11.2, 11, 13.5, 11.5)
BOOK_PATH.lineTo(13.5, 2)
BOOK_PATH.cubicTo(11.2, 1.5, 8.7, 1.8, 7, 3)
BOOK_PATH.closeSubpath()
stroke(BOOK_PATH, (7, 3), (7, 12.5))

KEYBOARD_PATH = QPainterPath()
KEYBOARD_PATH.addRoundedRect(0.5, 2.5, 13, 9, 1.5, 1.5)
for x in (3, 5.5, 8, 10.5):
    stroke(KEYBOARD_PATH, (x, 5.5), (x + 0.3, 5.5))
stroke(KEYBOARD_PATH, (4.5, 8.5), (9.5, 8.5))


def menu_icon(
    path: QPainterPath, *, width: int = 16, enabled_color: str = MENU_ICON_COLOR, stroke_width: float = MENU_ICON_STROKE,
    disabled_color: str = THEME_COLORS["ui_disabled_text"],
) -> QIcon:
    icon = QIcon()
    for enabled in (True, False):
        color = QColor(enabled_color if enabled else disabled_color)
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


def recent_file_icon(number: int, font: QFont) -> QIcon:
    icon = QIcon()
    for scale in (1, 2, 3):
        pixmap = QPixmap(16 * scale, 16 * scale)
        pixmap.setDevicePixelRatio(scale)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setPen(QColor(THEME_COLORS["ui_menu_number"]))
        painter.setFont(font)
        painter.drawText(QRectF(0, 0, 16, 16), Qt.AlignmentFlag.AlignCenter, str(number))
        painter.end()
        icon.addPixmap(pixmap)
    return icon
