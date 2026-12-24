from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QHeaderView,
    QStyle,
    QStyledItemDelegate,
    QTreeWidget,
    QTreeWidgetItem,
)

from ..sessions import SessionLoadResult
from .theme import THEME_COLORS as C
from .theme import paint_checkmark

_ROW_HEIGHT = 50
_HEADER_HEIGHT = 32
_HEADER_GAP = 6
_NAME_INSET = 42
_MAX_VISIBLE_ROWS = 8


def _draw_cell(painter, rect, column, text):
    # Use the same insets for headings and values, independent of native style margins.
    if column == 0:
        rect = rect.adjusted(_NAME_INSET, 0, -10, 0)
    alignment = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
    if column == 2:
        alignment = Qt.AlignmentFlag.AlignCenter
    label = painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, rect.width())
    painter.drawText(rect, alignment, label)


class _SessionHeader(QHeaderView):
    def paintSection(self, painter, rect, logical_index):  # noqa: N802
        painter.save()
        painter.setFont(self.font())
        painter.setPen(QColor(C["ui_menu_number"]))
        text = self.model().headerData(logical_index, self.orientation())
        _draw_cell(painter, rect.adjusted(0, 0, 0, -_HEADER_GAP), logical_index, text)
        painter.restore()


class _SessionDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):  # noqa: N802
        if not index.flags() & Qt.ItemFlag.ItemIsEnabled:
            return QSize(0, self.parent().viewport().height())
        return QSize(0, _ROW_HEIGHT)

    def paint(self, painter, option, index):
        painter.save()
        rect = option.rect
        painter.setClipRect(rect, Qt.ClipOperation.IntersectClip)
        if not index.flags() & Qt.ItemFlag.ItemIsEnabled:
            painter.setPen(QColor(C["ui_menu_number"]))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, index.data())
            painter.restore()
            return

        column = index.column()
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        if selected or option.state & QStyle.StateFlag.State_MouseOver:
            # Clip one continuous rounded highlight to the cell Qt is repainting.
            row = QRectF(0, rect.y(), option.widget.viewport().width(), rect.height())
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(C["selection" if selected else "ui_button"]))
            painter.drawRoundedRect(row, 5, 5)
            if selected and column == 0:
                painter.setBrush(QColor(C["ui_accent"]))
                painter.drawRoundedRect(QRectF(0, rect.y() + 8, 3, rect.height() - 16), 1.5, 1.5)
                paint_checkmark(painter, QRectF(13, row.center().y() - 8, 18, 16), color=C["ui_accent"])

        font = QFont(option.font)
        font.setPixelSize(13 if column == 1 else 14)
        if column == 0 and selected:
            font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        foreground = index.data(Qt.ItemDataRole.ForegroundRole)
        painter.setPen(foreground.color() if foreground else QColor(C["ui_text"]))
        if column == 1 and (saved := index.data(Qt.ItemDataRole.UserRole)):
            self._draw_saved(painter, rect, *saved, selected)
        else:
            _draw_cell(painter, rect, column, index.data() or "")
        painter.restore()

    @staticmethod
    def _draw_saved(painter, rect, date, time, selected):
        offset = max(76, painter.fontMetrics().horizontalAdvance(date)) + 12
        if offset + painter.fontMetrics().horizontalAdvance(time) <= rect.width():
            time_rect = rect.adjusted(offset, 0, 0, 0)
        else:
            half = rect.height() // 2
            time_rect = rect.adjusted(0, half - 2, 0, -2)
            rect = rect.adjusted(0, 2, 0, 2 - half)
        _draw_cell(painter, rect, 1, date)
        painter.setPen(QColor(C["ui_menu_text" if selected else "ui_menu_number"]))
        _draw_cell(painter, time_rect, 1, time)


class SessionList(QTreeWidget):
    def __init__(self):
        super().__init__()
        self.setAccessibleName("Saved sessions")
        self.setRootIsDecorated(False)
        self.setUniformRowHeights(True)
        self.setMouseTracking(True)
        self.setItemDelegate(_SessionDelegate(self))
        header = _SessionHeader(Qt.Orientation.Horizontal, self)
        self.setHeader(header)
        self.setHeaderLabels(["Session name", "Saved", "Tabs"])
        header.setFixedHeight(_HEADER_HEIGHT + _HEADER_GAP)
        self.setMinimumHeight(header.height() + _ROW_HEIGHT)
        header.setSectionsMovable(True)
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.setStyleSheet(f"""
            QTreeWidget, QHeaderView {{ background: {C['ui_caption']}; color: {C['ui_text']}; border: none; }}
            QTreeWidget {{ outline: none; selection-background-color: transparent; }}
            QHeaderView {{ font-size: 13px; font-weight: 600; }}
        """)

    def set_sessions(self, result: SessionLoadResult, selected_row: int) -> None:
        self.clear()
        for entry in result.sessions:
            session = entry.session
            item = QTreeWidgetItem(self, [session.name, "", str(len(session.tabs))])
            item.setData(0, Qt.ItemDataRole.UserRole, str(entry.path))
            item.setToolTip(0, str(entry.path))
            item.setTextAlignment(2, Qt.AlignmentFlag.AlignCenter)
            try:
                local = session.saved_at.astimezone()
                date, time = local.strftime("%d %b %Y"), local.strftime("%H:%M:%S")
            except (OSError, OverflowError, ValueError):
                item.setText(1, session.saved_at.isoformat())
                item.setToolTip(1, item.text(1))
            else:
                item.setText(1, f"{date} {time}")
                item.setData(1, Qt.ItemDataRole.UserRole, (date, time))
        for error in result.errors:
            item = QTreeWidgetItem(self, [error.path.name, "Could not load"])
            item.setData(0, Qt.ItemDataRole.UserRole, str(error.path))
            item.setToolTip(0, error.message)
            item.setForeground(1, QColor(C["ui_excluded"]))
        if self.topLevelItemCount():
            self.setCurrentItem(self.topLevelItem(min(selected_row, self.topLevelItemCount() - 1)))
        else:
            empty = QTreeWidgetItem(self, ["No saved sessions"])
            empty.setDisabled(True)
            empty.setFirstColumnSpanned(True)
        self.updateGeometry()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        width = self.viewport().width()
        self.setColumnWidth(1, 96 if width < 470 else min(218, round(width * 0.33)))
        self.setColumnWidth(2, 56 if width < 550 else 76)
        if self.topLevelItemCount() and self.topLevelItem(0).isDisabled():
            self.doItemsLayout()

    def sizeHint(self):  # noqa: N802
        count = self.topLevelItemCount()
        rows = min(count, _MAX_VISIBLE_ROWS) if count and not self.topLevelItem(0).isDisabled() else 2
        return QSize(632, self.header().height() + rows * _ROW_HEIGHT)
