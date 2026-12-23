from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QScrollArea, QWidget

from .dialogs import CompactDialog
from .theme import THEME_COLORS

SHORTCUTS_TITLE = "Keyboard and mouse shortcuts"

SHORTCUT_GROUPS = (
    ("Files and tabs", (
        ("Open file", "Ctrl+O or Alt+O"),
        ("Reload file", "F5"),
        ("Analyze file", "Alt+A"),
        ("Next tab", "Ctrl+Tab"),
        ("Previous tab", "Ctrl+Shift+Tab"),
        ("Close current tab", "Ctrl+W"),
    )),
    ("Search and matches", (
        ("Search in viewer", "Ctrl+F"),
        ("Next match", "Shift+wheel down"),
        ("Previous match", "Shift+wheel up"),
    )),
    ("Reading and copying", (
        ("Show source", "Mouse Forward"),
        ("Show results", "Mouse Back"),
        ("Zoom in / out", "Ctrl+wheel up / down"),
        ("Scroll to the beginning", "Home"),
        ("Scroll to the end", "End"),
        ("Select to the beginning", "Ctrl+Shift+Home"),
        ("Select to the end", "Ctrl+Shift+End"),
        ("Select all", "Ctrl+A"),
        ("Copy selection", "Ctrl+C"),
    )),
)


class ShortcutReference(CompactDialog):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(SHORTCUTS_TITLE, parent, resizable=True)
        self.setMinimumSize(430, 275)
        self.resize(560, 485)
        self.buttons.hide()
        self.body_layout.setContentsMargins(1, 0, 1, 8)

        scroll = QScrollArea()
        scroll.setAccessibleName(SHORTCUTS_TITLE)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body_layout.addWidget(scroll)
        contents = QWidget()
        contents.setObjectName("shortcutList")
        contents.setStyleSheet(f"""
            QWidget#shortcutList {{ background: {THEME_COLORS['ui_canvas']}; }}
            QLabel#shortcutHeading {{ color: {THEME_COLORS['ui_accent']}; font-weight: 600;
                padding: 12px 0 4px; }}
            QLabel#shortcutAction, QLabel#shortcutKeys {{
                border-bottom: 1px solid {THEME_COLORS['ui_border']}; padding: 5px 0; }}
            QLabel#shortcutKeys {{ font-weight: 600; padding-left: 12px; }}
        """)
        grid = QGridLayout(contents)
        grid.setContentsMargins(16, 0, 16, 10)
        grid.setSpacing(0)
        grid.setColumnStretch(0, 5)
        grid.setColumnStretch(1, 4)
        row = 0
        for title, shortcuts in SHORTCUT_GROUPS:
            heading = QLabel(title)
            heading.setObjectName("shortcutHeading")
            grid.addWidget(heading, row, 0, 1, 2)
            row += 1
            for action, keys in shortcuts:
                label = QLabel(action)
                label.setObjectName("shortcutAction")
                label.setWordWrap(True)
                binding = QLabel(keys)
                binding.setObjectName("shortcutKeys")
                binding.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                binding.setWordWrap(True)
                grid.addWidget(label, row, 0)
                grid.addWidget(binding, row, 1)
                row += 1
        grid.setRowStretch(row, 1)
        scroll.setWidget(contents)
        scroll.setFocus()
