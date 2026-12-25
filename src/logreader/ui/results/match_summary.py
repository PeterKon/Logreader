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
    QMenu,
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
from ..tip_icons import MORE_PATH, PIN_PATH, SEARCH_PATH
from ..tooltips import TipEvents, set_tip
from ..widgets.menu_style import style_menu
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


def _overflow_icon() -> QIcon:
    dots = QPainterPath()
    for x in (2, 7, 12):
        dots.addEllipse(QPointF(x, 7), 0.75, 0.75)
    return menu_icon(dots, enabled_color=COLORS["ui_text"], stroke_width=1.5)


class SummaryPinButton(QToolButton):
    def __init__(self, editor, parent, *, pinned: bool):
        super().__init__(parent)
        self._editor = editor
        label = "Unpin match summary" if pinned else "Pin match summary"
        self.setAccessibleName(label)
        set_tip(self, "Let the summary scroll with the results." if pinned else
                "Keep the summary visible while scrolling.", PIN_PATH)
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
    _MENU_INSET = 10

    def sizeHint(self) -> QSize:  # noqa: N802
        action = self.defaultAction()
        gap = self.fontMetrics().horizontalAdvance(SUMMARY_ENTRY_GAP)
        width = action.label_width + action.count_width + gap
        parent = self.parentWidget()
        if isinstance(parent, QMenu):
            height = max(self.fontMetrics().height(), parent.fontMetrics().height())
            return QSize(max(180, width + 2 * self._MENU_INSET), height + 10)
        return QSize(width, super().sizeHint().height())

    def paintEvent(self, event):  # noqa: N802
        action = self.defaultAction()
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        option.text = ""
        painter = QStylePainter(self)
        parent = self.parentWidget()
        if isinstance(parent, QMenu):
            # QMenu clips its own items at the scroll arrows, but not child widgets.
            if not parent.rect().contains(self.geometry()):
                arrow = parent.style().pixelMetric(QStyle.PixelMetric.PM_MenuScrollerHeight, None, parent)
                painter.setClipRect(parent.contentsRect().adjusted(0, arrow, 0, -arrow).translated(-self.pos()))
            if parent.activeAction() is action:
                option.state |= QStyle.StateFlag.State_MouseOver
            x = self._MENU_INSET
            count_x = self.width() - x - action.count_width
        else:
            x = (self.width() - action.label_width - action.count_width) // 2
            count_x = x + action.label_width
        painter.drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option)
        y = (self.height() - self.fontMetrics().height()) // 2 + self.fontMetrics().ascent()
        font = self.font()
        font.setUnderline(self.isChecked())
        painter.setFont(font)
        painter.setPen(QColor(COLORS["hit_count"]))
        painter.drawText(x, y, action.label)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(COLORS["ui_text"]))
        painter.drawText(count_x, y, action.count)


class _PatternAction(QWidgetAction):
    def __init__(self, parent, font, name, count):
        super().__init__(parent)
        self.setCheckable(True)
        self.setFont(font)
        self.count = f"{count:,}"
        bold = QFont(font)
        bold.setBold(True)
        self.count_width = QFontMetrics(bold).horizontalAdvance(self.count)
        self.rename(name)

    def rename(self, name):
        metrics = QFontMetrics(self.font())
        self.label = metrics.elidedText(name, Qt.TextElideMode.ElideMiddle, 260)
        self.label_width = metrics.horizontalAdvance(self.label + " ")
        text = f"{self.label.replace('&', '&&')} {self.count}"
        self.setText(text)
        self.setIconText(text)
        set_tip(self, f"Find matches for “{name}”", SEARCH_PATH)

    def createWidget(self, parent):  # noqa: N802
        button = _PatternButton(parent)
        button.setFont(self.font())
        button.setDefaultAction(self)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        if isinstance(parent, QMenu):
            # Let the menu handle clicks, keyboard navigation and dismissal.
            button.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        else:
            TipEvents(button)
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
        self.toolbar.setIconSize(QSize(24, 16))
        layout.addWidget(self.toolbar, 1)
        more = self.toolbar.findChild(QToolButton, "qt_toolbar_ext_button")
        if more is not None:
            more.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            more.setIcon(_overflow_icon())
            more.setAccessibleName("More patterns")
            set_tip(more, "Show the remaining patterns and match counts.", MORE_PATH)
            more.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            more.setCursor(Qt.CursorShape.PointingHandCursor)
            if menu := more.menu():
                TipEvents(menu)
                style_menu(menu)

        self._group = QActionGroup(self)
        self._group.triggered.connect(lambda action: self.pattern_clicked.emit(action.data(), result_set_id))
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        self._actions = {}
        for key, name in presentation.match_labels.items():
            action = _PatternAction(self.toolbar, font, name, counts[key])
            action.setData(key)
            self._group.addAction(action)
            self._actions[key] = action
            self.toolbar.addAction(action)

    def rename_category(self, key, name):
        if action := self._actions.get(key):
            action.rename(name)

    def set_active_pattern(self, key):
        if key in self._actions:
            self._actions[key].setChecked(True)
        elif current := self._group.checkedAction():
            current.setChecked(False)
