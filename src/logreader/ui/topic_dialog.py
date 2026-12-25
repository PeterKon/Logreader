"""Sidebar and compact topic picker for help dialogs."""

from PySide6.QtCore import QItemSelectionModel, QSize, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStackedWidget,
    QStyledItemDelegate,
    QWidget,
)

from .split_dialog import SplitDialog
from .theme import THEME_COLORS as C

_TOPIC_STYLE = f"""
    QListWidget#guideTopics {{
        background: {C['ui_caption']}; color: {C['ui_text']}; font-size: 14px;
        border: none; outline: none; padding: 0;
    }}
    QListWidget#guideTopics::item {{ height: 28px; padding: 0 6px 0 14px; border-radius: 5px; }}
    QListWidget#guideTopics::item:disabled {{ padding: 4px 3px 0 5px; }}
    QListWidget#guideTopics::item:enabled:hover {{ background: {C['ui_button']}; }}
    QListWidget#guideTopics::item:enabled:selected {{ background: {C['selection']}; color: {C['ui_text']}; }}
    QFrame#pickerRow {{ border-bottom: 1px solid {C['ui_border']}; }}
    QComboBox {{
        color: {C['ui_text']}; background: {C['ui_canvas']}; font-size: 14px;
        border: 1px solid {C['ui_border_strong']}; border-radius: 4px; padding: 7px; combobox-popup: 0;
    }}
    QComboBox:focus {{ border-color: {C['ui_accent']}; }}
    QComboBox QAbstractItemView {{
        color: {C['ui_text']}; background: {C['ui_caption']}; font-size: 14px; outline: none;
        border: 1px solid {C['ui_border_strong']}; selection-background-color: {C['selection']};
    }}
    QComboBox QAbstractItemView::item {{ min-height: 30px; padding: 0 6px; }}
"""


class _TopicDivider(QStyledItemDelegate):
    def paint(self, painter, option, index):
        rect = option.rect.adjusted(8, 0, -8, 0)
        painter.fillRect(rect.left(), rect.center().y(), rect.width(), 1, QColor(C["ui_border"]))


class _TopicList(QListWidget):
    def __init__(self, name):
        super().__init__()
        self.setObjectName("guideTopics")
        self.setAccessibleName(name)
        self.setWordWrap(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)

    def add_heading(self, title: str | None):
        item = QListWidgetItem(title or "", self)
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        if title is None:
            item.setSizeHint(QSize(0, 16))
            self.setItemDelegateForRow(self.row(item), _TopicDivider(self))
            return
        font = self.font()
        font.setPixelSize(13)
        font.setWeight(QFont.Weight.DemiBold)
        item.setFont(font)
        item.setForeground(QColor(C["ui_pattern_heading"]))
        item.setSizeHint(QSize(0, 30))

    def moveCursor(self, action, modifiers):  # noqa: N802
        index = super().moveCursor(action, modifiers)
        # Home and Page Up/Down can land on a disabled heading.
        if index.isValid() and not index.flags() & Qt.ItemFlag.ItemIsEnabled:
            return index.siblingAtRow(index.row() + 1)
        return index

    def scrollTo(self, index, hint=QListWidget.ScrollHint.EnsureVisible):  # noqa: N802
        previous = index.siblingAtRow(index.row() - 1)
        if previous.isValid() and not previous.flags() & Qt.ItemFlag.ItemIsEnabled:
            super().scrollTo(previous, hint)
        super().scrollTo(index, hint)

    def selectionCommand(self, index, event=None):  # noqa: N802
        # The displayed article always has a selected topic, even after a Ctrl-click.
        flags = QItemSelectionModel.SelectionFlag
        return flags.ClearAndSelect if index.isValid() else flags.NoUpdate

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if self.currentItem() is not None:
            self.scrollToItem(self.currentItem())


class TopicDialog(SplitDialog):
    def __init__(self, title, parent, icon, *, topics_name, picker_name, style):
        super().__init__(title, parent, icon)
        self.buttons.hide()
        self.setMinimumSize(320, 320)
        self.body_layout.setSpacing(0)
        self.body_layout.parentWidget().setStyleSheet(_TOPIC_STYLE + style)

        self.topics = _TopicList(topics_name)
        self.picker_row = QFrame()
        self.picker_row.setObjectName("pickerRow")
        picker_layout = QHBoxLayout(self.picker_row)
        picker_layout.setContentsMargins(14, 9, 14, 11)
        self.picker = QComboBox()
        self.picker.setAccessibleName(picker_name)
        self.picker.textActivated.connect(self._select_topic)
        picker_layout.addWidget(self.picker)
        self.picker_row.hide()
        self.body_layout.addWidget(self.picker_row)

        self.pages = QStackedWidget()
        self.topics.currentItemChanged.connect(self._show_topic)

    def _add_topic(self, name: str, page: QWidget):
        item = QListWidgetItem(name, self.topics)
        item.setData(Qt.ItemDataRole.UserRole, self.pages.addWidget(page))
        self.picker.addItem(name)

    def _show_topic(self, current, previous):
        for item in (previous, current):
            if item is not None:
                font = self.topics.font()
                font.setWeight(QFont.Weight.DemiBold if item is current else QFont.Weight.Normal)
                item.setFont(font)
        row = current.data(Qt.ItemDataRole.UserRole)
        self.picker.setCurrentIndex(row)
        self.pages.setCurrentIndex(row)

    def _select_topic(self, name):
        item, = self.topics.findItems(name, Qt.MatchFlag.MatchExactly)
        self.topics.setCurrentItem(item)
        (self.picker if self.picker.isVisible() else self.topics).setFocus()

    def keyPressEvent(self, event):  # noqa: N802
        target = self.focusWidget()
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and isinstance(target, QPushButton):
            target.click()
            return
        super().keyPressEvent(event)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        compact = self.width() <= 530
        move_focus = self.topics.hasFocus() if compact else self.picker.hasFocus()
        self.sidebar.setVisible(not compact)
        self.picker_row.setVisible(compact)
        if move_focus:
            (self.picker if compact else self.topics).setFocus()
