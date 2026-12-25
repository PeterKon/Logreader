"""Content shared by forms, confirmations and file recovery."""

from math import ceil

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPainterPath, QTextOption
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .dialog_icons import ERROR_PATH
from .menu_icons import FILE_PATH, menu_icon
from .theme import THEME_COLORS as C

CONTENT_STYLE = f"""
QLabel, QTextEdit#dialogText {{ color: {C['ui_text']}; font-size: 14px; background: transparent; border: none; }}
QLabel[role="heading"] {{ font-size: 13px; color: {C['ui_pattern_heading']}; font-weight: 600; }}
QLabel[role="strong"], QTextEdit#dialogText[role="strong"] {{ font-size: 15px; font-weight: 600; }}
QTextEdit#dialogText[role="subject"] {{ font-weight: 600; }}
QLabel[role="detail"], QTextEdit#dialogText[role="detail"] {{ font-size: 13px; color: {C['ui_menu_text']}; }}
QLabel[role="secondary"] {{ color: {C['body']}; }}
QTextEdit#dialogText[role="error"] {{ color: {C['ui_excluded']}; font-size: 13px; }}
QTextEdit#dialogText:focus {{ background: {C['ui_button']}; border-radius: 3px; }}
QLabel[role="number"] {{ color: {C['ui_accent']}; font-weight: 600; }}
QFrame#preview QLabel, QTextEdit#dialogText[role="code"], QPlainTextEdit#patternEditor {{
    font-family: Consolas; font-size: 14px;
}}
QFrame#preview {{ background: {C['ui_caption']}; border: none; border-left: 2px solid {C['ui_border_strong']}; }}
QFrame#dialogRule {{ background: {C['ui_border']}; border: none; }}
QTextEdit#dialogText[role="diagnostic"] {{
    font-family: Consolas; font-size: 13px;
    color: {C['ui_menu_text']}; selection-background-color: {C['selection']};
}}
"""


def label(text: str, role="", *, wrap=False) -> QLabel:
    widget = QLabel()
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setProperty("role", role)
    widget.setWordWrap(wrap)
    widget.setText(text)
    return widget


class TextBlock(QTextEdit):
    """Selectable plain text that wraps long paths and scrolls past the line limit."""

    def __init__(self, text: str, role="", *, lines=4):
        super().__init__()
        self.lines = lines
        self.setObjectName("dialogText")
        self.setProperty("role", role)
        self.setReadOnly(True)
        self.setTabChangesFocus(True)
        if role not in ("code", "diagnostic", "subject"):
            self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
            self.verticalScrollBar().rangeChanged.connect(self._scroll_range_changed)
        if role in ("strong", "subject"):
            self.setWordWrapMode(QTextOption.WrapMode.WrapAnywhere)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.document().setDocumentMargin(0)
        policy = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.textChanged.connect(self.updateGeometry)
        self.setPlainText(text)

    def _scroll_range_changed(self, minimum, maximum):
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus if maximum > minimum else Qt.FocusPolicy.ClickFocus)

    def heightForWidth(self, width):
        # Measure at the proposed width without changing the visible document or its scroll position.
        limit = self.lines * self.fontMetrics().lineSpacing()
        if self.document().characterCount() > 4096:
            return limit + 1
        document = self.document().clone()
        document.setTextWidth(max(1, width))
        return min(ceil(document.size().height()), limit) + 1

    def minimumSizeHint(self):
        return QSize(0, self.fontMetrics().height() + 1)

    def sizeHint(self):
        return self.minimumSizeHint()


class ElidedLabel(QLabel):
    """Keep unbounded names and excerpts from widening the dialog."""

    def __init__(self, text: str, role="", *, elide=Qt.TextElideMode.ElideMiddle):
        super().__init__()
        self.full_text = text
        self.elide = elide
        self.setAccessibleName(text)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setProperty("role", role)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setText(self.fontMetrics().elidedText(self.full_text, self.elide, self.contentsRect().width()))


def icon_label(path: QPainterPath, *, size=16, color=C["ui_muted"]) -> QLabel:
    widget = QLabel()
    widget.setFixedSize(size, size)
    widget.setScaledContents(True)
    icon = menu_icon(path, enabled_color=color, stroke_width=1.3)
    widget.setPixmap(icon.pixmap(QSize(16, 16), 3))
    return widget


def file_line(name: str, *, right=False) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(8)
    title = ElidedLabel(name, "detail")
    if right:
        row.addStretch()
        title.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        title.setMinimumWidth(1)
    row.addWidget(icon_label(FILE_PATH))
    row.addWidget(title)
    return row


def divider() -> QFrame:
    line = QFrame()
    line.setObjectName("dialogRule")
    line.setFixedHeight(1)
    return line


def preview(text: str, *, line: int | None = None) -> QFrame:
    block = QFrame()
    block.setObjectName("preview")
    row = QHBoxLayout(block)
    row.setContentsMargins(12, 10, 12, 10)
    row.setSpacing(10)
    if line is None:
        row.addWidget(TextBlock(text, "detail", lines=5))
    else:
        row.addWidget(label(f"{line:,}", "number"))
        excerpt = ElidedLabel(text, elide=Qt.TextElideMode.ElideRight)
        row.addWidget(excerpt, 1)
    return block


class FieldError(QWidget):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(icon_label(ERROR_PATH, color=C["ui_excluded"]), 0, Qt.AlignmentFlag.AlignTop)
        self.label = TextBlock("", "error", lines=3)
        layout.addWidget(self.label, 1)
        self.hide()

    def set_message(self, message: str, *, invalid=True):
        self.label.setPlainText(message)
        self.setVisible(bool(message))
        self.editor.setAccessibleDescription(message)
        self.editor.setProperty("invalid", bool(message) and invalid)
        self.editor.style().unpolish(self.editor)
        self.editor.style().polish(self.editor)
        self.editor.update()

    def clear(self):
        if not self.isHidden():
            self.set_message("")


class DiagnosticText(TextBlock):
    def __init__(self, message: str):
        super().__init__(message, "diagnostic", lines=6)
        self.setAccessibleName("Details")


def target_row(path, title: QWidget, detail="") -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(10)
    row.addWidget(icon_label(path, size=18, color=C["ui_menu_number"]))
    lines = QVBoxLayout()
    lines.setSpacing(4)
    lines.addWidget(title)
    if detail:
        lines.addWidget(TextBlock(detail, "detail", lines=3))
    row.addLayout(lines, 1)
    return row
