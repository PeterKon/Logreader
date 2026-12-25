"""Line icons for dialog captions and field feedback."""

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QPainterPath

from .menu_icons import stroke

TEXT_PATH = QPainterPath()
stroke(TEXT_PATH, (1, 4), (1, 1.5), (13, 1.5), (13, 4))
stroke(TEXT_PATH, (7, 2), (7, 12.5))
stroke(TEXT_PATH, (4, 12.5), (10, 12.5))

REGEX_PATH = QPainterPath()
REGEX_PATH.addEllipse(QPointF(2.5, 11.5), 1.4, 1.4)
stroke(REGEX_PATH, (9.5, 1), (9.5, 9))
stroke(REGEX_PATH, (6, 3), (13, 7))
stroke(REGEX_PATH, (6, 7), (13, 3))

BOOKMARK_PATH = QPainterPath()
stroke(BOOKMARK_PATH, (2.5, 13), (2.5, 1), (11.5, 1), (11.5, 13), (7, 10))
BOOKMARK_PATH.closeSubpath()

NOTE_PATH = QPainterPath()
stroke(NOTE_PATH, (1.5, 1), (12.5, 1), (12.5, 9), (8.5, 13), (1.5, 13))
NOTE_PATH.closeSubpath()
stroke(NOTE_PATH, (8.5, 13), (8.5, 9), (12.5, 9))
stroke(NOTE_PATH, (4.5, 4), (9.5, 4))
stroke(NOTE_PATH, (4.5, 7), (7, 7))

SWAP_PATH = QPainterPath()
stroke(SWAP_PATH, (1, 5), (13, 5), (9, 1))
stroke(SWAP_PATH, (13, 9), (1, 9), (5, 13))

OVERWRITE_PATH = QPainterPath()
OVERWRITE_PATH.arcMoveTo(QRectF(1.5, 1.5, 11, 11), 20)
OVERWRITE_PATH.arcTo(QRectF(1.5, 1.5, 11, 11), 20, 144)
stroke(OVERWRITE_PATH, (13, 1), (13, 5), (9, 5))
OVERWRITE_PATH.arcMoveTo(QRectF(1.5, 1.5, 11, 11), 200)
OVERWRITE_PATH.arcTo(QRectF(1.5, 1.5, 11, 11), 200, 144)
stroke(OVERWRITE_PATH, (1, 13), (1, 9), (5, 9))

CLOCK_PATH = QPainterPath()
CLOCK_PATH.addEllipse(QPointF(7, 7), 6, 6)
stroke(CLOCK_PATH, (7, 3.5), (7, 7), (9.5, 8.5))

ZOOM_PATH = QPainterPath()
ZOOM_PATH.addEllipse(QPointF(6, 6), 5, 5)
stroke(ZOOM_PATH, (9.5, 9.5), (13, 13))
stroke(ZOOM_PATH, (4, 6), (8, 6))
stroke(ZOOM_PATH, (6, 4), (6, 8))

RESET_PATH = QPainterPath()
RESET_PATH.arcMoveTo(QRectF(1.5, 1.5, 11, 11), 155)
RESET_PATH.arcTo(QRectF(1.5, 1.5, 11, 11), 155, -302)
stroke(RESET_PATH, (1.5, 1), (1.5, 5), (5.5, 5))

ALERT_PATH = QPainterPath()
stroke(ALERT_PATH, (7, 0.5), (14, 13), (0, 13))
ALERT_PATH.closeSubpath()
stroke(ALERT_PATH, (7, 5), (7, 8))
stroke(ALERT_PATH, (7, 10.5), (7, 10.6))

ERROR_PATH = QPainterPath()
ERROR_PATH.addEllipse(QPointF(7, 7), 6, 6)
stroke(ERROR_PATH, (7, 3.5), (7, 7))
stroke(ERROR_PATH, (7, 10), (7, 10.1))
