from PySide6.QtCore import QPointF, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QActionGroup,
    QColor,
    QFont,
    QFontDatabase,
    QFontMetrics,
    QIcon,
    QPainterPath,
    QTransform,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QStyle,
    QStyleOptionToolButton,
    QStylePainter,
    QToolBar,
    QToolButton,
    QWidgetAction,
)

from ..menu_icons import menu_icon, stroke
from ..theme import THEME_COLORS as COLORS
from .presentation import display_counts
from .result_formatting import SUMMARY_ENTRY_GAP
from .results_editor import SUMMARY_HEADING_GAP, SUMMARY_PADDING


def _pin_icon(pinned: bool) -> QIcon:
    pin = QPainterPath()
    stroke(pin, (3.5, 0.5), (10.5, 0.5), (9.25, 2), (9.75, 6),
           (11.5, 7.75), (11.5, 8.5), (2.5, 8.5), (2.5, 7.75), (4.25, 6), (4.75, 2))
    pin.closeSubpath()
    stroke(pin, (7, 8.5), (7, 13.5))
    if not pinned:
        pin = QTransform().rotate(45).map(pin)
        pin.translate(QPointF(7, 7) - pin.boundingRect().center())

    color = COLORS["ui_accent" if pinned else "ui_menu_text"]
    return menu_icon(pin, enabled_color=color, stroke_width=1.35)


class SummaryPinButton(QToolButton):
    def __init__(self, editor, parent, *, pinned: bool):
        super().__init__(parent)
        self._editor = editor
        label = "Unpin match summary" if pinned else "Pin match summary"
        self.setAccessibleName(label)
        self.setToolTip(label)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setIcon(_pin_icon(pinned))
        self.setIconSize(QSize(16, 16))
        self.setFixedSize(22, 20)
        self.setStyleSheet(f"""
            QToolButton {{ background: transparent; border: none; border-radius: 3px; padding: 0; }}
            QToolButton:hover, QToolButton:focus {{ background: {COLORS['summary_hover']}; }}
            QToolButton:pressed {{ background: {COLORS['summary_pressed']}; }}
        """)

    def wheelEvent(self, event):  # noqa: N802
        QApplication.sendEvent(self._editor.viewport(), event)

    def position_inline(self):
        # Keep the button above the mouse-transparent heading and clear of the pattern links.
        area = self._editor.structure_area
        text = area.match_heading_rect()
        if text.isEmpty():
            self.hide()
            return
        height = min(20, round(text.height()) + SUMMARY_HEADING_GAP)
        rect = QRect(round(text.right()) + 4, round(text.center().y() - height / 2), self.width(), height)
        if not area.rect().contains(rect):
            self.hide()
            return
        if height != self.height():
            self.setFixedHeight(height)
            side = min(16, height - 2)
            self.setIconSize(QSize(side, side))
        self.move(area.mapTo(self.parentWidget(), rect.topLeft()))
        self.show()


class _PatternButton(QToolButton):
    def set_entry(self, label, count):
        self._label = label + " "
        self._count = count
        self._label_width = self.fontMetrics().horizontalAdvance(self._label)
        bold = QFont(self.font())
        bold.setBold(True)
        self._count_width = QFontMetrics(bold).horizontalAdvance(count)
        gap = self.fontMetrics().horizontalAdvance(SUMMARY_ENTRY_GAP)
        self.setFixedWidth(self._label_width + self._count_width + gap)
        self.update()

    def paintEvent(self, event):  # noqa: N802
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        option.text = ""
        painter = QStylePainter(self)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option)
        x = (self.width() - self._label_width - self._count_width) // 2
        y = (self.height() - self.fontMetrics().height()) // 2 + self.fontMetrics().ascent()
        font = self.font()
        font.setUnderline(self.isChecked())
        painter.setFont(font)
        painter.setPen(QColor(COLORS["hit_count"]))
        painter.drawText(x, y, self._label)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(COLORS["ui_text"]))
        painter.drawText(x + self._label_width, y, self._count)


class _PatternAction(QWidgetAction):
    def createWidget(self, parent):  # noqa: N802
        if not isinstance(parent, QToolBar):
            return None  # Use the plain action text in the overflow menu.
        button = _PatternButton(parent)
        button.setDefaultAction(self)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        return button


class PinnedMatchSummary(QFrame):
    pattern_clicked = Signal(str, object)

    def __init__(self, editor, parent):
        super().__init__(parent)
        presentation = editor.presentation
        result_set_id = editor.result_set_id
        self.setObjectName("pinnedMatchSummary")
        self.setAccessibleName("Match summary")
        self.setStyleSheet(f"""
            QFrame#pinnedMatchSummary {{
                background: {COLORS['summary_background']};
                border: none; border-bottom: 1px solid {COLORS['ui_border_strong']};
            }}
            QLabel {{ color: {COLORS['summary_heading']}; font-weight: 600; }}
            QToolBar {{ background: transparent; border: none; spacing: 0; padding: 0; }}
            QToolButton {{
                color: {COLORS['hit_count']}; background: transparent;
                border: none; padding: 2px 0;
            }}
            QToolButton:checked {{ background: {COLORS['summary_active']}; }}
            QToolButton:hover, QToolButton:focus {{ background: {COLORS['summary_hover']}; }}
            QToolButton:pressed {{ background: {COLORS['summary_pressed']}; }}
            QToolButton#qt_toolbar_ext_button {{ padding: 0; }}
            QToolButton::menu-indicator {{ image: none; }}
            QMenu {{ menu-scrollable: 1; }}
        """)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(SUMMARY_PADDING, 4, 10, 4)
        layout.setSpacing(4)
        counts = display_counts(presentation.logical.analysis)
        total = sum(counts.values())
        self.total = QLabel(f"{total:,} {'match' if total == 1 else 'matches'}")
        layout.addWidget(self.total, 0, Qt.AlignmentFlag.AlignVCenter)
        self.pin_button = SummaryPinButton(editor, self, pinned=True)
        layout.addWidget(self.pin_button)
        divider = QFrame(self)
        divider.setFixedSize(1, self.total.sizeHint().height())
        divider.setStyleSheet(f"background: {COLORS['ui_border_strong']};")
        layout.addWidget(divider)
        layout.addSpacing(4)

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
            action = _PatternAction(self.toolbar)
            action.setData(key)
            action.setCheckable(True)
            self._group.addAction(action)
            self._actions[key] = action
            self.toolbar.addAction(action)
            button = self.toolbar.widgetForAction(action)
            button.setFont(font)
            self.rename_category(key, name)

    def rename_category(self, key, name):
        action = self._actions.get(key)
        if action is None:
            return
        label = self._metrics.elidedText(name, Qt.TextElideMode.ElideMiddle, 260)
        count = f"{self._counts[key]:,}"
        text = f"{label.replace('&', '&&')} {count}"
        action.setText(text)
        action.setIconText(text)
        action.setToolTip(f"Find matches for {name}")
        self.toolbar.widgetForAction(action).set_entry(label, count)

    def set_active_pattern(self, key):
        if key in self._actions:
            self._actions[key].setChecked(True)
        elif current := self._group.checkedAction():
            current.setChecked(False)
