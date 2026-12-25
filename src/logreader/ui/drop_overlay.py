"""File-drop feedback over the workspace."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QVBoxLayout, QWidget

from .dialog_widgets import ElidedLabel, icon_label, label
from .menu_icons import FOLDER_PATH
from .theme import THEME_COLORS as C


class DropOverlay(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("dropOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setStyleSheet(f"""
            QLabel {{ background: transparent; color: {C['ui_menu_text']}; font-size: 14px; }}
            QLabel[role="title"] {{ font-size: 17px; font-weight: 600; color: {C['ui_text']}; }}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 32, 32, 32)
        layout.setSpacing(7)
        layout.addStretch()
        layout.addWidget(icon_label(FOLDER_PATH, size=27, color=C["ui_accent"]), 0, Qt.AlignmentFlag.AlignCenter)
        layout.addSpacing(3)
        self.title = ElidedLabel("", "title")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.title)
        self.instruction = label("")
        self.instruction.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.instruction)
        layout.addStretch()
        self.hide()

    def show_files(self, paths, *, existing=False):
        single = len(paths) == 1
        title = f"Open {paths[0].name}" if single else f"Open {len(paths):,} files"
        if title != self.title.full_text:
            self.title.full_text = title
            self.title.setAccessibleName(title)
            self.title.setText(self.title.fontMetrics().elidedText(title, self.title.elide, self.title.width()))
        if existing:
            self.instruction.setText("Drop to use the existing tab.")
        elif single:
            self.instruction.setText("Drop to open in a new tab.")
        else:
            self.instruction.setText("Drop to open each file in its own tab.")
        if not self.isVisible():
            self.setGeometry(self.parentWidget().rect())
            self.show()
            self.raise_()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        dim = QColor(C["background"])
        dim.setAlpha(173)
        painter.fillRect(self.rect(), dim)
        panel = QColor(C["ui_caption"])
        panel.setAlpha(238)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(C["ui_accent"]), 1, Qt.PenStyle.DashLine))
        painter.setBrush(panel)
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(17.5, 17.5, -17.5, -17.5), 7, 7)
