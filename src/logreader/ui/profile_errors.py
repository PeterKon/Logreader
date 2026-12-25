"""Review the profiles that could not be loaded, one file at a time."""

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QSizePolicy,
    QVBoxLayout,
)

from ..profiles import ProfileLoadError
from .dialog_messages import access_denied, regex_advice
from .dialog_widgets import DiagnosticText, TextBlock, divider, label
from .dialogs import AlertDialog
from .menu_icons import FILE_PATH, menu_icon
from .theme import THEME_COLORS as C


def _explain(reason: str) -> tuple[str, str]:
    if reason.startswith("Unsupported"):
        return ("This profile was saved with an unsupported version.",
                "Open it with a compatible version of Logreader.")
    if reason.startswith("Profile is missing:") and "filters" in reason:
        return "The profile has no filter settings.", "Restore a complete copy of this profile."
    if match := re.match(r"Invalid regex in entry (\d+): (.*)", reason):
        return f"Regex entry {match[1]} is invalid.", regex_advice(match[2])
    if reason.startswith("Duplicate profile ID"):
        return "Two files have the same profile ID.", "Move the duplicate out of the profiles folder."
    if access_denied(reason):
        return "Access denied.", "Check that you have permission to read this file."
    return "Logreader couldn’t read this profile.", "Check the file or restore a complete copy."


class ProfileLoadDialog(AlertDialog):
    def __init__(self, parent, errors: tuple[ProfileLoadError, ...]):
        super().__init__(parent, "Could not load profiles")
        self.errors = errors
        self.setFixedWidth(624)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        panes = QHBoxLayout()
        panes.setSpacing(0)
        self.body_layout.addLayout(panes)
        sidebar = QFrame()
        sidebar.setObjectName("profileFiles")
        sidebar.setFixedWidth(232)
        sidebar.setStyleSheet(f"""
            QFrame#profileFiles {{ background: {C['ui_caption']}; border-right: 1px solid {C['ui_border']}; }}
            QListWidget {{ background: transparent; border: none; color: {C['ui_text']};
                font-size: 13px; outline: none; }}
            QListWidget::item {{ height: 34px; padding: 0 7px; border-radius: 5px; }}
            QListWidget::item:hover {{ background: {C['ui_button_hover']}; }}
            QListWidget::item:selected {{ background: {C['selection']}; color: {C['ui_text']}; }}
        """)
        panes.addWidget(sidebar)
        column = QVBoxLayout(sidebar)
        column.setContentsMargins(10, 16, 10, 12)
        column.setSpacing(8)
        count = len(errors)
        heading = label(f"{count:,} profiles with errors" if count != 1 else "1 profile with errors", "heading")
        heading.setContentsMargins(8, 0, 0, 0)
        heading.setFixedHeight(18)
        column.addWidget(heading)
        self.files = QListWidget()
        self.files.setAccessibleName(heading.text())
        self.files.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.files.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.files.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.files.setMinimumHeight(34 * min(8, count))
        icon = menu_icon(FILE_PATH, enabled_color=C["ui_menu_number"], stroke_width=1.25)
        for error in errors:
            QListWidgetItem(icon, error.path.name, self.files)
        column.addWidget(self.files, 1)
        body = QVBoxLayout()
        body.setContentsMargins(20, 16, 20, 16)
        body.setSpacing(10)
        panes.addLayout(body, 1)
        self.filename = TextBlock("", "strong")
        self.reason = label("", "secondary", wrap=True)
        self.advice = label("", "detail", wrap=True)
        self.details = DiagnosticText("")
        self.details.setFixedHeight(46)
        for widget in (self.filename, self.reason, self.advice, divider(), self.details):
            body.addWidget(widget)
        body.addStretch()
        self.files.currentRowChanged.connect(self._select)
        self.files.setCurrentRow(0)
        self.files.setFocus()

    def _select(self, index: int):
        if index < 0:
            return
        error = self.errors[index]
        self.filename.setPlainText(error.path.name)
        detail = error.message.removeprefix(f"Could not load profile '{error.path.name}': ")
        reason, advice = _explain(detail)
        self.reason.setText(reason)
        self.advice.setText(advice)
        self.details.setPlainText(detail)
        if self.isVisible():
            self.fit_content()
