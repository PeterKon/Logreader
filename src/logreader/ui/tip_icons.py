"""Line icons specific to the viewer and filter tips."""

from PySide6.QtCore import QPointF
from PySide6.QtGui import QPainterPath

from .menu_icons import stroke

CLOSE_PATH = QPainterPath()
stroke(CLOSE_PATH, (2, 2), (12, 12))
stroke(CLOSE_PATH, (2, 12), (12, 2))

LIST_PATH = QPainterPath()
for y in (3, 7, 11):
    stroke(LIST_PATH, (1, y), (1.4, y))
    stroke(LIST_PATH, (4.5, y), (13, y))

INFO_PATH = QPainterPath()
INFO_PATH.addEllipse(QPointF(7, 7), 6, 6)
stroke(INFO_PATH, (7, 6), (7, 10))
stroke(INFO_PATH, (7, 3.5), (7, 3.6))

CHECK_PATH = QPainterPath()
stroke(CHECK_PATH, (1.5, 7.5), (5.2, 11.2), (12.5, 3))

MINUS_PATH = QPainterPath()
stroke(MINUS_PATH, (2, 7), (12, 7))

EXPAND_PATH = QPainterPath()
stroke(EXPAND_PATH, (8.5, 1), (13, 1), (13, 5.5))
stroke(EXPAND_PATH, (13, 1), (8, 6))
stroke(EXPAND_PATH, (5.5, 13), (1, 13), (1, 8.5))
stroke(EXPAND_PATH, (1, 13), (6, 8))

RESULTS_PATH = QPainterPath()
for y, x in ((3.5, 1), (7.5, 3), (11.5, 5)):
    stroke(RESULTS_PATH, (x, y), (14 - x, y))

SEARCH_PATH = QPainterPath()
SEARCH_PATH.addEllipse(QPointF(6, 6), 5, 5)
stroke(SEARCH_PATH, (9.5, 9.5), (13, 13))

UP_PATH = QPainterPath()
stroke(UP_PATH, (3, 8.5), (7, 4.5), (11, 8.5))

WRAP_PATH = QPainterPath()
stroke(WRAP_PATH, (1, 2), (13, 2))
stroke(WRAP_PATH, (1, 6), (10, 6))
WRAP_PATH.cubicTo(14, 6, 14, 12, 10, 12)
WRAP_PATH.lineTo(7, 12)
stroke(WRAP_PATH, (9, 10), (7, 12), (9, 14))
stroke(WRAP_PATH, (1, 10), (4, 10))

PIN_PATH = QPainterPath()
stroke(PIN_PATH, (5, 1), (13, 9))
stroke(PIN_PATH, (5.8, 1.8), (3.5, 6), (1, 7), (7, 13), (8, 10.5), (12.2, 8.2))
stroke(PIN_PATH, (4, 10), (0.5, 13.5))

MORE_PATH = QPainterPath()
for x in (2, 7, 12):
    MORE_PATH.addEllipse(QPointF(x, 7), 0.65, 0.65)
