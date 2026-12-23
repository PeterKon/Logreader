from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QActionGroup, QFontDatabase, QFontMetrics, QIcon
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QToolBar,
    QToolButton,
)

from ..theme import THEME_COLORS as COLORS
from .presentation import display_counts


class PinnedMatchSummary(QFrame):
    pattern_clicked = Signal(str, object)

    def __init__(self, presentation, result_set_id, parent):
        super().__init__(parent)
        self.setObjectName("pinnedMatchSummary")
        self.setAccessibleName("Match summary")
        self.setStyleSheet(f"""
            QFrame#pinnedMatchSummary {{
                background: {COLORS['summary_background']};
                border: none; border-bottom: 1px solid {COLORS['ui_border_strong']};
            }}
            QLabel {{
                color: {COLORS['summary_heading']}; font-weight: 600;
                padding-right: 15px; border-right: 1px solid {COLORS['ui_border_strong']};
            }}
            QToolBar {{ background: transparent; border: none; spacing: 8px; padding: 0; }}
            QToolButton {{
                color: {COLORS['hit_count']}; background: transparent;
                border: none; padding: 2px 4px;
            }}
            QToolButton:checked {{ background: {COLORS['summary_active']}; text-decoration: underline; }}
            QToolButton:hover, QToolButton:focus {{ background: {COLORS['summary_hover']}; }}
            QToolButton:pressed {{ background: {COLORS['summary_pressed']}; }}
            QToolButton#qt_toolbar_ext_button {{ padding: 0; }}
            QToolButton::menu-indicator {{ image: none; }}
            QMenu {{ menu-scrollable: 1; }}
        """)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 10, 4)
        layout.setSpacing(8)
        counts = display_counts(presentation.logical.analysis)
        total = sum(counts.values())
        self.total = QLabel(f"{total:,} {'match' if total == 1 else 'matches'}")
        layout.addWidget(self.total, 0, Qt.AlignmentFlag.AlignVCenter)

        # Keep one row at any window width. Qt moves excess actions into its popup.
        self.toolbar = QToolBar(self)
        self.toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.toolbar.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.toolbar.setIconSize(QSize(24, 12))
        layout.addWidget(self.toolbar, 1)
        more = self.toolbar.findChild(QToolButton, "qt_toolbar_ext_button")
        if more is not None:
            more.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            more.setIcon(QIcon())
            more.setText("•••")
            more.setAccessibleName("More patterns")
            more.setToolTip("Show more patterns")
            more.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            more.setCursor(Qt.CursorShape.PointingHandCursor)

        self._group = QActionGroup(self)
        self._group.triggered.connect(lambda action: self.pattern_clicked.emit(action.data(), result_set_id))
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        self._metrics = QFontMetrics(font)
        self._counts = counts
        self._actions = {}
        for key, name in presentation.match_labels.items():
            action = self.toolbar.addAction("")
            action.setData(key)
            action.setCheckable(True)
            self._group.addAction(action)
            self._actions[key] = action
            button = self.toolbar.widgetForAction(action)
            button.setFont(font)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.rename_category(key, name)

    def rename_category(self, key, name):
        action = self._actions.get(key)
        if action is None:
            return
        label = self._metrics.elidedText(name, Qt.TextElideMode.ElideMiddle, 260)
        text = f"{label.replace('&', '&&')} {self._counts[key]:,}"
        action.setText(text)
        action.setIconText(text)
        action.setToolTip(f"Find matches for {name}")

    def set_active_pattern(self, key):
        if key in self._actions:
            self._actions[key].setChecked(True)
        elif current := self._group.checkedAction():
            current.setChecked(False)
