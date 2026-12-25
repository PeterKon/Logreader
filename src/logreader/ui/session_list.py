from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QSplitterHandle,
    QStyle,
    QStyledItemDelegate,
    QToolTip,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from ..sessions import SessionEntry, SessionLoadError, SessionLoadResult
from .file_labels import file_label
from .menu_icons import DELETE_PATH, FILE_PATH, menu_icon
from .theme import THEME_COLORS as C

_ROW_HEIGHT = 43
_HEADER_HEIGHT = 40
_HEADER_GAP = 5
_NAME_INSET = 11
_DELETE_SPACE = 40
_MAX_VISIBLE_ROWS = 8


class _SessionItem(QTreeWidgetItem):
    def __init__(self, entry: SessionEntry | SessionLoadError):
        super().__init__()
        self.setData(0, Qt.ItemDataRole.UserRole, str(entry.path))
        if isinstance(entry, SessionLoadError):
            self.paths = ()
            self.saved_at = None
            self.setText(0, entry.path.name)
            self.setToolTip(0, entry.message)
            self.setText(1, "Could not load")
            self.setForeground(1, QColor(C["ui_excluded"]))
            return

        session = entry.session
        self.paths = tuple(tab.path for tab in session.tabs)
        self.saved_at = session.saved_at
        self.setText(0, session.name)
        self.setToolTip(0, str(entry.path))
        try:
            local = session.saved_at.astimezone()
            self.setText(1, local.strftime("%d %b %Y at %H:%M:%S"))
            self.setData(1, Qt.ItemDataRole.UserRole, (local.strftime("%d %b"), local.strftime("%H:%M")))
        except (OSError, OverflowError, ValueError):
            self.setText(1, session.saved_at.isoformat())
        self.setToolTip(1, self.text(1))

    def __lt__(self, other):
        if self.treeWidget().sortColumn() == 1:
            if self.saved_at is not None and other.saved_at is not None:
                return self.saved_at < other.saved_at
            if self.saved_at != other.saved_at:
                # Keep unreadable sessions at the end in either time order.
                ascending = self.treeWidget().header().sortIndicatorOrder() == Qt.SortOrder.AscendingOrder
                return (self.saved_at is not None) == ascending
        return self.text(0).casefold() < other.text(0).casefold()


def _draw_cell(painter, rect, column, text):
    # Use the same insets for headings and values, independent of native style margins.
    if column == 0:
        rect = rect.adjusted(_NAME_INSET, 0, -10, 0)
    alignment = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
    metrics = painter.fontMetrics()
    if metrics.horizontalAdvance(text) > rect.width():
        wrapped = alignment | Qt.TextFlag.TextWordWrap
        bounds = metrics.boundingRect(rect, wrapped, text)
        if bounds.width() <= rect.width() and bounds.height() <= rect.height():
            painter.drawText(rect, wrapped, text)
            return
        text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, rect.width())
    painter.drawText(rect, alignment, text)


class _SessionHeader(QHeaderView):
    def paintSection(self, painter, rect, logical_index):  # noqa: N802
        painter.save()
        painter.setFont(self.font())
        painter.setPen(QColor(C["ui_menu_number"]))
        text = self.model().headerData(logical_index, self.orientation())
        rect = rect.adjusted(0, 0, 0, -_HEADER_GAP)
        _draw_cell(painter, rect, logical_index, text)
        painter.setPen(QColor(C["ui_border"]))
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())
        if logical_index == self.sortIndicatorSection():
            inset = _NAME_INSET if logical_index == 0 else 0
            painter.translate(rect.left() + inset + painter.fontMetrics().horizontalAdvance(text) + 11,
                              rect.center().y())
            if self.sortIndicatorOrder() == Qt.SortOrder.AscendingOrder:
                painter.rotate(180)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor(C["ui_accent"]), 1.2))
            painter.drawLine(0, -5, 0, 5)
            painter.drawLine(-3, 2, 0, 5)
            painter.drawLine(0, 5, 3, 2)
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

        font = QFont(option.font)
        font.setPixelSize(13 if column == 1 else 14)
        if column == 0 and selected:
            font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        foreground = index.data(Qt.ItemDataRole.ForegroundRole)
        painter.setPen(foreground.color() if foreground else QColor(C["ui_text"]))
        if column == 1:
            rect = rect.adjusted(0, 0, -_DELETE_SPACE, 0)
        if column == 1 and (saved := index.data(Qt.ItemDataRole.UserRole)):
            self._draw_saved(painter, rect, *saved, selected)
        else:
            _draw_cell(painter, rect, column, index.data() or "")
        painter.restore()

    @staticmethod
    def _draw_saved(painter, rect, date, time, selected):
        offset = max(38, painter.fontMetrics().horizontalAdvance(date)) + 9
        if offset + painter.fontMetrics().horizontalAdvance(time) <= rect.width():
            time_rect = rect.adjusted(offset, 0, 0, 0)
        else:
            half = rect.height() // 2
            time_rect = rect.adjusted(0, half - 2, 0, -2)
            rect = rect.adjusted(0, 2, 0, 2 - half)
        painter.setPen(QColor(C["ui_text" if selected else "ui_menu_number"]))
        _draw_cell(painter, rect, 1, date)
        painter.setPen(QColor(C["ui_text" if selected else "ui_muted"]))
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
        self.setHeaderLabels(["Session name", "Saved"])
        header.setFixedHeight(_HEADER_HEIGHT + _HEADER_GAP)
        self.setMinimumWidth(232)
        header.setSectionsMovable(False)
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.headerItem().setData(1, Qt.ItemDataRole.InitialSortOrderRole, Qt.SortOrder.DescendingOrder)
        header.setSortIndicator(1, Qt.SortOrder.DescendingOrder)
        self.delete_button = QPushButton(self.viewport())
        self.delete_button.setObjectName("deleteSession")
        self.delete_button.setFixedSize(32, 32)
        self.delete_button.setAutoDefault(False)
        self.delete_button.setAccessibleName("Delete session")
        self.delete_button.setToolTip("Delete saved session…")
        self.delete_button.setIcon(menu_icon(DELETE_PATH, enabled_color=C["ui_menu_text"], stroke_width=1.2))
        self.delete_button.hide()
        self.itemSelectionChanged.connect(self._position_delete)
        self.verticalScrollBar().valueChanged.connect(self._position_delete)
        self.model().layoutChanged.connect(self._after_sort)
        self.setStyleSheet(f"""
            QTreeWidget, QHeaderView {{ background: {C['ui_caption']}; color: {C['ui_text']}; border: none; }}
            QTreeWidget {{ outline: none; selection-background-color: transparent; }}
            QHeaderView {{ font-size: 13px; font-weight: 600; }}
        """)

    def set_sessions(self, result: SessionLoadResult, selected_row: int) -> None:
        self.setSortingEnabled(False)
        self.clear()
        self.addTopLevelItems([_SessionItem(entry) for entry in (*result.sessions, *result.errors)])
        self.setHeaderHidden(not self.topLevelItemCount())
        if self.topLevelItemCount():
            self.setSortingEnabled(True)
            self.setCurrentItem(self.topLevelItem(min(selected_row, self.topLevelItemCount() - 1)))
        else:
            empty = QTreeWidgetItem(self, ["No saved sessions"])
            empty.setDisabled(True)
            empty.setFirstColumnSpanned(True)
        self.updateGeometry()

    def _after_sort(self):
        if self.currentItem():
            self.scrollToItem(self.currentItem())
        self._position_delete()

    def _position_delete(self):
        items = self.selectedItems()
        if not items:
            self.delete_button.hide()
            return
        rect = self.visualItemRect(items[0])
        x = self.viewport().width() - (_DELETE_SPACE + self.delete_button.width()) // 2
        self.delete_button.move(x, rect.y() + (rect.height() - self.delete_button.height()) // 2)
        self.delete_button.setVisible(rect.intersects(self.viewport().rect()))

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.setColumnWidth(1, _DELETE_SPACE + (65 if self.viewport().width() < 343 else 100))
        self._position_delete()
        if self.topLevelItemCount() and self.topLevelItem(0).isDisabled():
            self.doItemsLayout()

    def sizeHint(self):  # noqa: N802
        count = self.topLevelItemCount()
        rows = min(count, _MAX_VISIBLE_ROWS) if count and not self.topLevelItem(0).isDisabled() else 2
        return QSize(410, self.header().height() + rows * _ROW_HEIGHT)


class _FileDelegate(QStyledItemDelegate):
    def displayText(self, value, locale):  # noqa: N802
        # Allow wrapping between filename segments without changing the path.
        return value.replace("_", "_\u200b")


class SessionPreview(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("sessionPreview")
        self.setMinimumWidth(170)
        self.setStyleSheet(f"""
            QFrame#sessionPreview, QListWidget {{ background: {C['ui_canvas']}; border: none; }}
            QLabel#tabCount {{ font-size: 14px; font-weight: 600; }}
            QListWidget {{ font-size: 13px; color: {C['ui_menu_text']}; outline: none; }}
            QListWidget::item {{ padding: 0; }}
            QLabel#savedAt {{ border-top: 1px solid {C['ui_border']}; padding-top: 12px;
                font-size: 13px; color: {C['ui_menu_number']}; }}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(13, 0, 17, 16)
        layout.setSpacing(0)
        self.heading = QLabel()
        self.heading.setObjectName("tabCount")
        self.heading.setFixedHeight(44)
        layout.addWidget(self.heading)
        self.files = QListWidget()
        self.files.setAccessibleName("Session tabs")
        self.files.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.files.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.files.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.files.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.files.setItemDelegate(_FileDelegate(self.files))
        self.files.setWordWrap(True)
        self.files.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.files.setIconSize(QSize(16, 16))
        self.file_icon = menu_icon(FILE_PATH, enabled_color=C["ui_muted"], stroke_width=1.3)
        layout.addWidget(self.files, 1)
        layout.addSpacing(12)
        self.saved = QLabel()
        self.saved.setObjectName("savedAt")
        self.saved.setWordWrap(True)
        self.saved.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.saved)

    def show_session(self, item: _SessionItem | None):
        self.files.clear()
        self.heading.clear()
        self.saved.clear()
        self.saved.setVisible(bool(item and item.paths))
        if item is None:
            return
        if not item.paths:
            self.heading.setText(item.text(1))
            self.files.addItem(item.toolTip(0))
            return
        count = len(item.paths)
        self.heading.setText("1 tab" if count == 1 else f"{count} tabs")
        for path in item.paths:
            row = QListWidgetItem(self.file_icon, file_label(path, item.paths), self.files)
            row.setToolTip(str(path))
        self.saved.setText(f"Saved {item.text(1)}")


class _SessionHandle(QSplitterHandle):
    def __init__(self, splitter):
        super().__init__(Qt.Orientation.Horizontal, splitter)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName("Session list width")

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        x = self.width() // 2
        active = self.underMouse() or self.hasFocus()
        painter.fillRect(x, 0, self.width() - x, self.height(), QColor(C["ui_canvas"]))
        painter.fillRect(x, 0, 1, self.height(), QColor(C["ui_accent" if active else "ui_border"]))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(C["ui_accent" if active else "ui_border_strong"]))
        painter.drawRoundedRect(x - 1, (self.height() - 23) // 2, 3, 23, 1, 1)

    def mouseDoubleClickEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.splitter().reset_sizes()

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            step = max(1, round(self.splitter().width() / 100))
            self.moveSplitter(self.x() + (step if event.key() == Qt.Key.Key_Right else -step))
        elif event.key() == Qt.Key.Key_Space:
            self.splitter().reset_sizes()
        else:
            super().keyPressEvent(event)


class SessionSplitter(QSplitter):
    def __init__(self, sessions, preview):
        super().__init__(Qt.Orientation.Horizontal)
        self.setHandleWidth(9)
        self.setChildrenCollapsible(False)
        left = QFrame()
        layout = QVBoxLayout(left)
        layout.setContentsMargins(10, 0, 6, 12)
        layout.addWidget(sessions)
        self.addWidget(left)
        self.addWidget(preview)
        self.reset_sizes()
        self.splitterMoved.connect(self._show_ratio)

    def createHandle(self):  # noqa: N802
        return _SessionHandle(self)

    def reset_sizes(self):
        self.setSizes([630, 370])

    def _show_ratio(self, position, index):
        percent = round(100 * (position + self.handleWidth() / 2) / self.width())
        handle = self.handle(index)
        QToolTip.showText(handle.mapToGlobal(handle.rect().topLeft()), f"{percent}% / {100 - percent}%", self)
