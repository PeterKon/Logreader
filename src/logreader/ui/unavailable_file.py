"""Inline recovery controls for a saved tab whose source cannot be loaded."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
)

from .dialog_icons import ALERT_PATH
from .dialog_messages import access_denied
from .dialog_widgets import TextBlock, icon_label, label, target_row
from .dialogs import ACTION_STYLE, COMPACT_DIALOG_STYLE
from .menu_icons import FILE_PATH, FOLDER_PATH, RELOAD_PATH, menu_icon
from .theme import THEME_COLORS as C
from .theme import configure_action_button

ALREADY_OPEN = "This file is already open in another tab."


def _not_found(reason: str) -> bool:
    return any(phrase in reason.lower() for phrase in ("cannot find the file", "cannot find the path",
                                                        "no such file or directory", "file not found"))


class UnavailableFileWarning(QFrame):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("unavailableFileWarning")
        self.setStyleSheet(COMPACT_DIALOG_STYLE + ACTION_STYLE + f"""
            QFrame#unavailableFileWarning {{ background: {C['ui_canvas']};
                border: 1px solid {C['ui_border_strong']}; border-radius: 8px; }}
            QFrame#fileWarningCaption {{ background: {C['ui_caption']}; border-bottom: 1px solid {C['ui_border']};
                border-top-left-radius: 7px; border-top-right-radius: 7px; }}
            QLabel#fileWarningTitle {{ font-size: 17px; font-weight: 600; }}
            QDialogButtonBox QPushButton:disabled {{ color: {C['ui_disabled_text']};
                background: {C['ui_disabled']}; border-color: {C['ui_border']}; }}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        caption = QFrame()
        caption.setObjectName("fileWarningCaption")
        caption.setFixedHeight(44)
        heading = QHBoxLayout(caption)
        heading.setContentsMargins(20, 0, 20, 0)
        heading.setSpacing(10)
        heading.addWidget(icon_label(ALERT_PATH, size=20, color=C["ui_excluded"]))
        title = label("File unavailable")
        title.setObjectName("fileWarningTitle")
        heading.addWidget(title, 1)
        layout.addWidget(caption)
        body = QVBoxLayout()
        body.setContentsMargins(20, 16, 20, 16)
        body.setSpacing(10)
        self.path = TextBlock("", "subject", lines=3)
        self.path.setAccessibleName("Original file")
        body.addLayout(target_row(FILE_PATH, self.path))
        self.original = TextBlock("", "detail", lines=2)
        body.addWidget(self.original)
        self.message = TextBlock("", lines=3)
        self.message.setAccessibleName("File load details")
        body.addWidget(self.message)
        layout.addLayout(body)
        actions = QDialogButtonBox()
        actions.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        actions.setContentsMargins(18, 12, 18, 12)
        actions.layout().setSpacing(8)
        folder = menu_icon(FOLDER_PATH, enabled_color=C["ui_text"], stroke_width=1.25)
        self.replace = QPushButton(folder, "Replace file…")
        self.retry = QPushButton(menu_icon(RELOAD_PATH), "Retry")
        self.retry.setProperty("primary", True)
        for button in (self.replace, self.retry):
            configure_action_button(button)
            actions.addButton(button, QDialogButtonBox.ButtonRole.ActionRole)
        layout.addWidget(actions)
        self.hide()

    def show_failure(self, path: Path, reason: str):
        self.path.setPlainText(str(path))
        if _not_found(reason):
            summary = "The original file wasn’t found."
            advice = "The file wasn’t found. Retry after reconnecting the drive or choose a replacement."
        elif access_denied(reason):
            summary = "Access to the original file was denied."
            advice = "Access denied. Check the file permissions and retry, or choose a replacement."
        else:
            summary = reason
            advice = f"{reason}\nCheck the file and retry, or choose a replacement."
        self.original.setPlainText(summary)
        self.original.hide()
        self._set_message(advice)
        self.show()

    def set_replacement(self, path: Path, reason: str | None = None):
        self.original.show()
        if reason is None:
            advice = f"Trying {path}"
        elif reason == ALREADY_OPEN:
            advice = f"{path.name} is already open in another tab. Choose a different file."
        elif access_denied(reason):
            advice = f"Access denied for {path.name}. Choose another file or check its permissions."
        elif _not_found(reason):
            advice = f"{path.name} wasn’t found. Check the location or choose a different file."
        else:
            advice = f"Could not use {path.name}. {reason}\nCheck the file or choose a different one."
        self._set_message(advice, busy=reason is None)

    def _set_message(self, text, *, busy=False):
        self.message.setPlainText(text)
        self.retry.setEnabled(not busy)
        self.replace.setEnabled(not busy)
        self._fit_content()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_content()

    def _fit_content(self):
        # The surrounding document can otherwise squash long paths down to one line.
        self.layout().invalidate()
        self.setMinimumHeight(self.layout().totalHeightForWidth(self.width()))
