"""Shared frame and resizable list for two-pane dialogs."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath
from PySide6.QtWidgets import QFrame, QSplitter, QSplitterHandle, QVBoxLayout, QWidget

from .dialogs import CompactDialog
from .menu_icons import menu_icon
from .theme import THEME_COLORS as C


class SplitDialog(CompactDialog):
    DEFAULT_WIDTH = 826

    def __init__(self, title: str, parent: QWidget, icon: QPainterPath | QIcon):
        super().__init__(title, parent, resizable=True)
        self.frame.layout().setContentsMargins(0, 0, 0, 0)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.frame.setStyleSheet(f"""
            QFrame#compactDialogFrame {{ background: {C['ui_caption']}; border-radius: 8px; }}
            QWidget#compactDialogCaption {{ background: transparent; border-bottom: 1px solid {C['ui_border']}; }}
            QLabel#compactDialogTitle {{ font-size: 17px; }}
            QPushButton#compactDialogClose {{ color: {C['ui_menu_text']}; border-radius: 5px; padding: 0; }}
            QPushButton#compactDialogClose:hover {{ background: {C['ui_button_hover']}; }}
        """)
        self.caption.setFixedHeight(48)
        self.close_button.setFixedSize(30, 30)
        self.caption_icon.setFixedSize(20, 20)
        self.caption_icon.setScaledContents(True)
        if isinstance(icon, QPainterPath):
            icon = menu_icon(icon, enabled_color=C["ui_text"], stroke_width=1.3)
        self.caption_icon.setPixmap(icon.pixmap(QSize(16, 16), 3))
        layout = self.caption.layout()
        layout.setContentsMargins(21, 0, 12, 0)
        layout.setSpacing(10)


class _DialogHandle(QSplitterHandle):
    def __init__(self, splitter):
        super().__init__(Qt.Orientation.Horizontal, splitter)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(splitter.handle_name)
        self._mouse_active = False

    def enterEvent(self, event):  # noqa: N802
        self._mouse_active = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        self._mouse_active = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._mouse_active = True
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self._mouse_active = False
            self.update()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        if self.orientation() == Qt.Orientation.Vertical:
            painter.fillRect(0, self.height() // 2, self.width(), 1, QColor(C["ui_border"]))
            return
        x = self.width() // 2
        active = self._mouse_active or self.hasFocus()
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


class DialogSplitter(QSplitter):
    def __init__(self, items, preview, *, handle_name: str, proportions: tuple[int, int]):
        super().__init__(Qt.Orientation.Horizontal)
        self.handle_name = handle_name
        self.proportions = proportions
        self.setHandleWidth(9)
        self.setChildrenCollapsible(False)
        left = QFrame()
        layout = QVBoxLayout(left)
        layout.setContentsMargins(10, 0, 6, 12)
        layout.addWidget(items)
        self.addWidget(left)
        self.addWidget(preview)
        self.reset_sizes()

    def createHandle(self):  # noqa: N802
        return _DialogHandle(self)

    def reset_sizes(self):
        # Qt clamps each requested size to its pane minimum before applying the ratio.
        self.setSizes([self.width() * part for part in self.proportions])
