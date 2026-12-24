from PySide6.QtCore import QEvent, QObject, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMenuBar,
    QWidget,
    QWidgetAction,
)

from ..menu_icons import MENU_ICON_COLOR, MENU_ICON_STROKE
from ..theme import THEME_COLORS, paint_checkmark
from ..title_bar import TITLE_MENU_STYLE_SHEET, TitleMenu
from ..window_frame import apply_menu_corners

CONTEXT_MENU_STYLE_SHEET = TITLE_MENU_STYLE_SHEET + """
    QMenu { min-width: 0; }
    QMenu::item { min-width: 160px; }
"""

_TEXT_ACTIONS = {"edit-undo", "edit-redo", "edit-cut", "edit-copy", "edit-paste",
                 "edit-delete", "select-all"}


class _TitleMenuDivider(QWidget):
    def paintEvent(self, event) -> None:  # noqa: N802
        # At fractional display scales the same 1px widget can cover one or two pixels.
        scale = self.devicePixelRatioF()
        painter = QPainter(self)
        painter.fillRect(QRectF(0, 0, self.width(), max(1, int(scale)) / scale),
                         QColor(THEME_COLORS["ui_menu_divider"]))


def add_menu_heading(menu: QMenu, text: str | QLabel) -> QWidgetAction:
    row = QWidget()
    layout = QHBoxLayout(row)
    if isinstance(menu.parentWidget(), (QMenuBar, TitleMenu)):
        top = 7 if menu.actions() else 6
        layout.setContentsMargins(8, top, 8, 10 - top)
        layout.setSpacing(9)
        line = _TitleMenuDivider()
    else:
        layout.setContentsMargins(9, 5, 6, 5)
        layout.setSpacing(8)
        line = QWidget()
        line.setStyleSheet(f"background: {THEME_COLORS['ui_border_strong']};")
    label = text if isinstance(text, QLabel) else QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setStyleSheet(f"color: {THEME_COLORS['ui_menu_text']}; font-weight: 600;")
    layout.addWidget(label)
    line.setFixedHeight(1)
    layout.addWidget(line, 1)

    heading = QWidgetAction(menu)
    heading.setText(label.text())
    heading.setDefaultWidget(row)
    heading.setEnabled(False)
    menu.addAction(heading)
    return heading


def _tint_text_action_icons(menu: QMenu) -> None:
    for action in menu.actions():
        original = action.icon()
        if action.objectName() not in _TEXT_ACTIONS or original.isNull():
            continue
        icon = QIcon()
        for size in original.availableSizes():
            for mode in (QIcon.Mode.Normal, QIcon.Mode.Active, QIcon.Mode.Selected,
                         QIcon.Mode.Disabled):
                pixmap = original.pixmap(size, 1.0, QIcon.Mode.Normal)
                painter = QPainter(pixmap)
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
                color = THEME_COLORS["ui_muted"] if mode == QIcon.Mode.Disabled else "#ffffff"
                painter.fillRect(pixmap.rect(), QColor(color))
                painter.end()
                icon.addPixmap(pixmap, mode)
        if not icon.isNull():
            action.setIcon(icon)


def style_menu(menu: QMenu) -> None:
    if menu.property("contextMenuStyled") or isinstance(menu, TitleMenu):
        return
    menu.setProperty("contextMenuStyled", True)
    menu.setStyleSheet(CONTEXT_MENU_STYLE_SHEET + (
        "QMenu { menu-scrollable: 1; }" if menu.objectName() == "regexPresetMenu" else ""
    ))
    menu.installEventFilter(_MenuAppearance(menu))


class _MenuAppearance(QObject):
    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Show:
            _tint_text_action_icons(watched)
            apply_menu_corners(watched)
        return False


class MenuTheme(QObject):
    """Include menus created internally by Qt editors, labels and scrollbars."""

    def __init__(self, root) -> None:
        super().__init__(root)
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Polish and isinstance(watched, QMenu):
            # QWidget.isAncestorOf stops at popup windows. Follow QObject
            # ownership so Qt-generated menus retain their editor's scope.
            owner = watched.parent()
            while owner is not None:
                if owner is self.parent():
                    style_menu(watched)
                    break
                owner = owner.parent()
        return False


def style_checkbox_menu(menu: QMenu, action) -> None:
    style_menu(menu)
    menu.setStyleSheet(CONTEXT_MENU_STYLE_SHEET + """
        QMenu::item { padding: 5px 34px 5px 10px; }
        QMenu::indicator { width: 0; height: 0; }
    """)
    MenuCheckbox(menu, action)


class MenuCheckbox(QWidget):
    """Draw a themed checkbox at either edge of a menu action."""

    def __init__(self, menu, action, *, leading=False):
        super().__init__(menu)
        self.action = action
        self.leading = leading
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        action.changed.connect(self.update)
        menu.installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() in (QEvent.Type.Show, QEvent.Type.Resize, QEvent.Type.LayoutRequest,
                            QEvent.Type.ActionChanged):
            bounds = watched.actionGeometry(self.action)
            left = bounds.left() + 6 if self.leading else bounds.right() - 25
            self.setGeometry(left, bounds.center().y() - 7, 16, 16)
            self.setVisible(self.action.isVisible() and not bounds.isEmpty())
        return False

    def paintEvent(self, event) -> None:  # noqa: N802
        enabled = self.action.isEnabled()
        checked = self.action.isChecked()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(1, 1)
        if self.leading:
            if enabled and checked:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(MENU_ICON_COLOR))
                painter.drawRoundedRect(QRectF(0.5, 0.5, 13, 13), 2.6, 2.6)
                paint_checkmark(painter, QRectF(0, 1, 13.5, 12), color=THEME_COLORS["ui_caption"])
                return
            color = QColor(MENU_ICON_COLOR if enabled else THEME_COLORS["ui_disabled_text"])
            if enabled:
                color.setAlphaF(0.84)
            painter.setPen(QPen(color, MENU_ICON_STROKE))
            painter.drawRoundedRect(QRectF(1.5, 1.5, 11, 11), 2.2, 2.2)
        else:
            role = "ui_disabled_text" if not enabled else "ui_accent" if checked else "ui_muted"
            painter.setPen(QPen(QColor(THEME_COLORS[role]), 1.2))
            painter.drawRoundedRect(QRectF(1, 1, 12, 12), 2, 2)
        if checked:
            paint_checkmark(painter, QRectF(0, 0, 14, 14), enabled=enabled)
