"""Non-interactive help for controls, individual tabs and menu actions."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPen,
    QTextLayout,
    QTextOption,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLayout,
    QMenu,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from ..document_session import FileStatus
from .dialog_icons import ALERT_PATH, BOOKMARK_PATH, ERROR_PATH
from .dialog_widgets import divider, icon_label, label
from .menu_icons import FILE_PATH
from .theme import THEME_COLORS as C


@dataclass(frozen=True, slots=True)
class TipLine:
    text: str
    icon: QPainterPath | None = None
    role: str = "title"
    shortcut: str = ""
    aside: str = ""
    separated: bool = False

    def plain_text(self):
        text = self.text
        if self.aside:
            text += ("\n" if self.role == "bookmark" else "  ") + self.aside
        if self.shortcut:
            text += f" ({self.shortcut})"
        return text


def file_tip(path: Path, status=FileStatus.CURRENT):
    rows = [TipLine(path.name, FILE_PATH), TipLine(str(path.parent), role="path")]
    if status is FileStatus.CHANGED:
        rows.append(TipLine("File changed on disk", ALERT_PATH, "status", shortcut="F5", aside="Reload",
                            separated=True))
    elif status is FileStatus.UNAVAILABLE:
        rows.append(TipLine("File unavailable", ALERT_PATH, "status", separated=True))
        rows.append(TipLine("Showing the last loaded contents.", role="detail"))
    return tuple(rows)


class _TipText(QWidget):
    """Wrap plain text at word boundaries, including long unbroken paths and expressions."""

    def __init__(self, row: TipLine, width: int):
        super().__init__()
        font = QFont(QApplication.font())
        font.setPixelSize(14 if row.role == "bookmark" else 13)
        if row.role == "code":
            font.setFamily("Consolas")
        if row.role in ("title", "bookmark", "note"):
            font.setWeight(QFont.Weight.DemiBold)
        colors = {"detail": "ui_menu_text", "number": "ui_menu_number", "path": "ui_menu_number",
                  "note": "ui_pattern_heading"}
        self.ink = QColor(C[colors.get(row.role, "ui_text")])
        # Limit very long user values while preserving both ends, including the file extension.
        text = row.text
        if len(text) > 2048:
            text = text[:1024] + "…" + text[-1024:]
        lines = 3 if row.role == "bookmark" else 8
        text = QFontMetrics(font).elidedText(text, Qt.TextElideMode.ElideMiddle, width * lines)
        self.content = QTextLayout(text, font)
        option = QTextOption()
        # A UNC path can otherwise break immediately after its first backslash.
        option.setWrapMode(QTextOption.WrapMode.WrapAnywhere if row.role in ("path", "code")
                           else QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.content.setTextOption(option)
        self.content.beginLayout()
        w = h = 0
        while (line := self.content.createLine()).isValid():
            line.setLineWidth(width)
            height = max(19, ceil(line.height()))
            line.setPosition(QPointF(0, h + (height - line.height()) / 2))
            w = max(w, ceil(line.naturalTextWidth()))
            h += height
        self.content.endLayout()
        self.setFixedSize(min(width, w), h)
        self.setAccessibleName(row.text)

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setPen(self.ink)
        self.content.draw(painter, QPointF())


def _suffix(row):
    layout = QHBoxLayout()
    layout.setSpacing(5)
    if row.aside:
        layout.addWidget(label(row.aside, "aside"))
    if row.shortcut:
        for i, token in enumerate(row.shortcut.split("+")):
            if i:
                layout.addWidget(label("+", "joiner"))
            key = label(token, "keycap")
            key.setAlignment(Qt.AlignmentFlag.AlignCenter)
            key.setIndent(0)
            key.setMinimumWidth(25)
            key.setFixedHeight(23)
            layout.addWidget(key)
    return layout


class TipWindow(QWidget):
    """One mouse-transparent bubble, scoped to its owner's current hit area."""

    def __init__(self, owner, rows, anchor):
        flags = (Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint
                 | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.WindowTransparentForInput)
        super().__init__(owner, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        if owner.window().testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen):
            self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.rows = rows
        self.anchor = anchor
        screen = QApplication.screenAt(self.anchor.center()) or owner.screen()
        bounds = screen.availableGeometry().adjusted(4, 4, -4, -4)
        self.setAccessibleName("\n".join(row.plain_text() for row in rows))
        self.setStyleSheet(f"""
            QLabel {{ font-size: 13px; font-weight: 400; color: {C['ui_menu_number']};
                      border: none; background: transparent; }}
            QLabel[role="joiner"] {{ color: {C['ui_muted']}; }}
            QLabel[role="keycap"] {{
                background: {C['ui_button']}; border: 1px solid {C['ui_border_strong']}; color: {C['ui_text']};
                border-radius: 4px; font-weight: 600; padding: 0 7px 1px;
            }}
            QFrame#dialogRule {{ background: {C['ui_border']}; border: none; }}
        """)
        layout = QVBoxLayout(self)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        layout.setContentsMargins(13, 10, 13, 10)
        layout.setSpacing(6)
        for row in rows:
            if row.separated:
                layout.addWidget(divider())
            self._add_row(layout, row, min(368, bounds.width()) - 26)
        self.ensurePolished()
        layout.activate()
        self._position(bounds, isinstance(owner, QMenu))
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.close)
        self.timeout.start(10000 + min(400, max(0, len(self.accessibleName()) - 100)) * 30)

    def _add_row(self, layout, row, width):
        line = QHBoxLayout()
        layout.addLayout(line)
        content = QHBoxLayout()
        content.setSpacing(8)
        line.addLayout(content, 1)
        if row.shortcut or row.aside:
            suffix = _suffix(row)
            line.setSpacing(24 if row.aside else 14)
            line.addLayout(suffix)
            self.ensurePolished()
            width -= suffix.sizeHint().width() + line.spacing()
        if row.icon is not None:
            color = "ui_menu_number"
            if row.icon in (ALERT_PATH, ERROR_PATH):
                color = "ui_excluded"
            elif row.icon is BOOKMARK_PATH:
                color = "bookmark_marker"
            content.addWidget(icon_label(row.icon, color=C[color]))
            width -= 24
        content.addWidget(_TipText(row, max(1, width)))
        content.addStretch()

    def _position(self, bounds, menu):
        anchor = self.anchor
        x = anchor.center().x() - self.width() // 2
        y = anchor.center().y() - self.height() // 2
        vertical = [(x, anchor.bottom() + 7), (x, anchor.top() - self.height() - 6)]
        sides = [(anchor.right() + 8, y), (anchor.left() - self.width() - 7, y)]
        # Prefer the side of a menu, or below a control. Tall tips can switch axes.
        choices = sides + vertical if menu else vertical + sides
        for left, top in choices:
            rect = self.rect()
            rect.moveTo(max(bounds.left(), min(left, bounds.right() - rect.width() + 1)),
                        max(bounds.top(), min(top, bounds.bottom() - rect.height() + 1)))
            if not rect.intersects(anchor):
                break
        self.move(rect.topLeft())

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(C["ui_caption"]))
        painter.setPen(QPen(QColor(C["ui_border_strong"]), 1))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 7, 7)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        QApplication.instance().installEventFilter(self)

    def hideEvent(self, event):  # noqa: N802
        QApplication.instance().removeEventFilter(self)
        super().hideEvent(event)

    def eventFilter(self, watched, event):  # noqa: N802
        kind = event.type()
        # Return can propagate to the field's parent after opening an error tip.
        # Dismiss on the next key's shortcut check, before the new action runs.
        if (kind in (QEvent.Type.ShortcutOverride, QEvent.Type.MouseButtonPress, QEvent.Type.Wheel,
                     QEvent.Type.DragEnter, QEvent.Type.ApplicationDeactivate)
                or (kind == QEvent.Type.MouseMove and not self.anchor.contains(event.globalPosition().toPoint()))
                or (kind in (QEvent.Type.Leave, QEvent.Type.Hide, QEvent.Type.Move, QEvent.Type.Resize,
                             QEvent.Type.ToolTipChange) and watched is self.parentWidget())
                or (kind in (QEvent.Type.WindowDeactivate, QEvent.Type.Move)
                    and watched is self.parentWidget().window())):
            self.close()
        return False


def _visible_tips(owner=None):
    widgets = QApplication.topLevelWidgets() if owner is None else owner.children()
    for tip in widgets:
        if isinstance(tip, TipWindow) and tip.isVisible():
            yield tip


def hide_tip(owner=None):
    for tip in _visible_tips(owner):
        tip.close()


def show_tip(widget, rows, anchor=None):
    if not widget.isVisible():
        return
    target = widget.parentWidget() if widget.property("tipOnParent") else widget
    if anchor is None:
        anchor = target.rect()
    area = QRect(target.mapToGlobal(anchor.topLeft()), anchor.size())
    # Qt sends repeated help events while the pointer moves within a control.
    if any(tip.anchor == area and tip.rows == rows for tip in _visible_tips(widget)):
        return
    hide_tip()
    QToolTip.hideText()
    tip = TipWindow(widget, rows, area)
    tip.show()


class TipEvents(QObject):
    """Only opt in controls and menus with structured help. Keep Qt's hover delay."""

    def __init__(self, widget):
        super().__init__(widget)
        widget.installEventFilter(self)

    def eventFilter(self, widget, event):  # noqa: N802
        if event.type() != QEvent.Type.ToolTip:
            return False
        target = widget
        anchor = None
        if isinstance(widget, QMenu):
            target = widget.actionAt(event.pos())
            if target is None:
                return False
            anchor = widget.actionGeometry(target)
        elif isinstance(widget, QToolButton) and widget.defaultAction() is not None:
            target = widget.defaultAction()
        rows = target.property("tipRows")
        if not rows:
            return False
        show_tip(widget, rows, anchor)
        return True


def set_tip_rows(target, *rows, plain=""):
    previous = target.property("tipRows")
    if not rows and previous is None:
        return
    if isinstance(target, QWidget) and previous is None:
        TipEvents(target)
    if previous != rows:
        target.setProperty("tipRows", rows)
    target.setToolTip(plain or "\n".join(row.plain_text() for row in rows))


def set_tip(target, title, icon=None, *, shortcut=""):
    set_tip_rows(target, TipLine(title, icon, shortcut=shortcut))
