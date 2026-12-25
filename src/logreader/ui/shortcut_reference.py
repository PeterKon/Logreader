"""Keyboard and mouse shortcuts, grouped by device."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QPainter
from PySide6.QtWidgets import (
    QBoxLayout,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .menu_icons import BOOK_PATH, KEYBOARD_PATH, menu_icon
from .mouse_diagram import MouseDiagram, MouseGesture
from .split_dialog import SplitDialog
from .theme import THEME_COLORS as C
from .theme import paint_selection_bar

SHORTCUTS_TITLE = "Keyboard and mouse shortcuts"
_PANE_HEIGHT = 530

_KEYBOARD_GROUPS = (
    (
        ("Open file", "Ctrl+O or Alt+O"),
        ("Reload file", "F5"),
        ("Analyze file", "Alt+A"),
        ("Next tab", "Ctrl+Tab"),
        ("Previous tab", "Ctrl+Shift+Tab"),
        ("Close current tab", "Ctrl+W"),
    ),
    (
        ("Search in viewer", "Ctrl+F"),
        ("Scroll to the beginning", "Home"),
        ("Scroll to the end", "End"),
    ),
    (
        ("Select to the beginning", "Ctrl+Shift+Home"),
        ("Select to the end", "Ctrl+Shift+End"),
        ("Select all", "Ctrl+A"),
        ("Copy selection", "Ctrl+C"),
    ),
    (("User guide", "F1"),),
)

_MOUSE_SHORTCUTS = (
    ("Show source", "", MouseGesture.FORWARD),
    ("Show results", "", MouseGesture.BACK),
    ("Next match", "Shift", MouseGesture.WHEEL_DOWN),
    ("Previous match", "Shift", MouseGesture.WHEEL_UP),
    ("Zoom in", "Ctrl", MouseGesture.WHEEL_UP),
    ("Zoom out", "Ctrl", MouseGesture.WHEEL_DOWN),
)

_STYLE = f"""
    QScrollArea {{ background: transparent; border: none; }}
    QFrame#mousePane {{ background: {C['ui_canvas']}; border-bottom-right-radius: 7px; }}
    QLabel {{ color: {C['ui_text']}; font-size: 14px; }}
    QLabel#shortcutHeading {{
        color: {C['ui_pattern_heading']}; font-size: 13px; font-weight: 600;
        padding-left: 11px; border-bottom: 1px solid {C['ui_border']};
    }}
    QFrame#keyboardRow {{ border-radius: 5px; }}
    QFrame#keyboardRow:hover {{ background: {C['ui_button']}; }}
    QFrame#keyboardRow[divider="true"] {{ border-top: 1px solid {C['ui_border']}; border-radius: 0; }}
    QLabel#joiner {{ color: {C['ui_muted']}; font-size: 12px; }}
    QLabel#alternative {{ color: {C['ui_menu_number']}; font-size: 12px; padding: 0 3px; }}
    QLabel#keycap, QLabel#gesture {{ font-size: 13px; font-weight: 600; }}
    QLabel#keycap {{
        background: {C['ui_button']}; border: 1px solid {C['ui_border_strong']};
        border-radius: 4px; padding: 0 7px 1px;
    }}
    QPushButton#mouseShortcut {{
        background: transparent; padding: 0; min-width: 0; border: none; border-radius: 5px;
        min-height: 43px; max-height: 43px;
    }}
    QPushButton#mouseShortcut:!checked:hover {{ background: {C['ui_island']}; }}
"""


def _pane_layout(pane, title):
    layout = QVBoxLayout(pane)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    heading = QLabel(title)
    heading.setObjectName("shortcutHeading")
    heading.setIndent(0)
    heading.setFixedHeight(40)
    layout.addWidget(heading)
    layout.addSpacing(4)
    return layout


def _populate_row(row, action, keys, gesture=None):
    layout = QHBoxLayout(row)
    layout.setContentsMargins(17 if gesture else 11, 0, 11, 0)
    layout.setSpacing(5)
    if action == "User guide":
        book = QLabel()
        book.setPixmap(menu_icon(BOOK_PATH, enabled_color=C["ui_menu_number"]).pixmap(16, 16))
        layout.addWidget(book)
    label = QLabel(action)
    label.setWordWrap(True)
    layout.addWidget(label, 1)
    layout.addSpacing(5)
    if gesture and keys:
        keys += "+"
    for token in keys.replace("+", " + ").split():
        key = QLabel(token)
        if token in ("+", "or"):
            key.setObjectName("joiner" if token == "+" else "alternative")
        else:
            key.setObjectName("keycap")
            key.setIndent(0)
            key.setAlignment(Qt.AlignmentFlag.AlignCenter)
            key.setMinimumWidth(25)
            key.setFixedHeight(24)
        layout.addWidget(key)
    if gesture:
        binding = QLabel(gesture.value)
        binding.setObjectName("gesture")
        layout.addWidget(binding)
    return label


def _keyboard_pane():
    pane = QWidget()
    layout = _pane_layout(pane, "Keyboard")
    for group, shortcuts in enumerate(_KEYBOARD_GROUPS):
        for index, (action, keys) in enumerate(shortcuts):
            row = QFrame()
            row.setObjectName("keyboardRow")
            row.setProperty("divider", group > 0 and index == 0)
            row.setMinimumHeight(34)
            row.setAccessibleName(f"{action}, {keys}")
            _populate_row(row, action, keys)
            layout.addWidget(row)
    layout.addStretch()
    return pane


class _MouseShortcut(QPushButton):
    def __init__(self, action, modifier, gesture):
        super().__init__()
        self.setObjectName("mouseShortcut")
        self.setAccessibleName(f"{action}, {modifier + '+' if modifier else ''}{gesture.value}")
        self.setAutoDefault(False)
        self.setCheckable(True)
        self.gesture = gesture
        self.label = _populate_row(self, action, modifier, gesture)
        for child in self.findChildren(QLabel):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.toggled.connect(self._set_emphasis)

    def _set_emphasis(self, checked):
        font = self.label.font()
        font.setWeight(QFont.Weight.DemiBold if checked else QFont.Weight.Normal)
        self.label.setFont(font)

    def paintEvent(self, event):  # noqa: N802
        super().paintEvent(event)
        if self.isChecked():
            painter = QPainter(self)
            paint_selection_bar(painter, self.rect())

    def keyPressEvent(self, event):  # noqa: N802
        buttons = self.group().buttons()
        current = buttons.index(self)
        targets = {
            Qt.Key.Key_Up: max(0, current - 1),
            Qt.Key.Key_Down: min(len(buttons) - 1, current + 1),
            Qt.Key.Key_Home: 0,
            Qt.Key.Key_End: len(buttons) - 1,
            Qt.Key.Key_Return: current,
            Qt.Key.Key_Enter: current,
        }
        if event.key() in targets:
            target = buttons[targets[event.key()]]
            target.setFocus()
            target.click()
        else:
            super().keyPressEvent(event)


class ShortcutReference(SplitDialog):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(SHORTCUTS_TITLE, parent, KEYBOARD_PATH)
        self.buttons.hide()
        self.title_label.setWordWrap(True)
        self.setMinimumSize(320, 320)
        self.resize(self.DEFAULT_WIDTH, 580)
        self.body_layout.parentWidget().setStyleSheet(_STYLE)

        self.mouse_pane = QFrame()
        self.mouse_pane.setObjectName("mousePane")
        layout = _pane_layout(self.mouse_pane, "Mouse")
        self.diagram = MouseDiagram()
        layout.addWidget(self.diagram)
        self.mouse_group = QButtonGroup(self)
        for action, modifier, gesture in _MOUSE_SHORTCUTS:
            button = _MouseShortcut(action, modifier, gesture)
            self.mouse_group.addButton(button)
            layout.addWidget(button)
        layout.addStretch()
        self.mouse_group.buttonToggled.connect(self._show_gesture)
        self.mouse_group.buttons()[0].setChecked(True)

        self.keyboard_pane = _keyboard_pane()
        self.keyboard_pane.setMinimumHeight(_PANE_HEIGHT)
        self.mouse_pane.setMinimumHeight(_PANE_HEIGHT)
        divider = QFrame()
        divider.setMinimumSize(1, 1)
        divider.setStyleSheet(f"background: {C['ui_border']};")
        contents = QWidget()
        self.panes = QBoxLayout(QBoxLayout.Direction.LeftToRight, contents)
        self.panes.setContentsMargins(0, 0, 0, 0)
        self.panes.setSpacing(0)
        self.panes.addWidget(self.keyboard_pane)
        self.panes.addWidget(divider)
        self.panes.addWidget(self.mouse_pane)
        self._arrange_panes(stacked=False)

        self.scroll = QScrollArea()
        self.scroll.setAccessibleName(SHORTCUTS_TITLE)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(contents)
        contents.setAutoFillBackground(False)
        self.body_layout.addWidget(self.scroll)
        self.mouse_group.buttonClicked.connect(self._reveal_shortcut)
        self.mouse_group.checkedButton().setFocus()

    def _show_gesture(self, button, checked):
        if checked:
            self.diagram.show_gesture(button.gesture)

    def _reveal_shortcut(self, button):
        self.scroll.ensureWidgetVisible(button, 0, 6)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        stacked = self.width() < 652
        if stacked != (self.panes.direction() == QBoxLayout.Direction.TopToBottom):
            self._arrange_panes(stacked)

    def _arrange_panes(self, stacked):
        inner = 6 if stacked else 10
        self.keyboard_pane.layout().setContentsMargins(10, 0, inner, 0)
        self.mouse_pane.layout().setContentsMargins(inner, 0, 10, 10)
        self.mouse_pane.setMinimumWidth(0 if stacked else 299)
        self.panes.setDirection(QBoxLayout.Direction.TopToBottom if stacked else QBoxLayout.Direction.LeftToRight)
        self.panes.setStretchFactor(self.keyboard_pane, 1 if stacked else 55)
        self.panes.setStretchFactor(self.mouse_pane, 1 if stacked else 45)
