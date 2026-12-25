"""Shared controls and source-view actions for the results panel."""

from __future__ import annotations

from array import array
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Literal
from uuid import uuid4

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QFontDatabase, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QStackedLayout,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..bookmarks import ResultsBookmarks
from ..menu_icons import DOWN_PATH, FILE_PATH, PROFILE_PATH
from ..source_view import SourceView
from ..theme import (
    THEME_COLORS,
    configure_action_button,
    configure_clear_button,
    diagonal_resize_icon,
)
from ..tip_icons import EXPAND_PATH, RESULTS_PATH, SEARCH_PATH, UP_PATH, WRAP_PATH
from ..tooltips import set_tip
from ..view_menu import toolbar_navigation_icons
from ..widgets.input_menus import InputContextMenu, ScrollbarContextMenu
from ..widgets.menu_style import style_menu
from ..widgets.search_widgets import SearchMarkerScrollBar
from .result_coordinates import TextPoint
from .results_model import ResultLocation, SourceLocation
from .results_style import _results_editor_style_sheet

CheckBoxFactory = Callable[[], QCheckBox]
SearchDestination = int | Literal["next", "previous"]


@dataclass(frozen=True, slots=True)
class PatternSearch:
    result_set_id: object
    key: str


class ResultsControls(QWidget):
    """Results search, bookmarks, wrapping and source controls."""

    maximized_changed = Signal(bool)
    rendering_completed = Signal(int, float)
    rendering_failed = Signal(int, str)
    bookmarks_cleared = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        checkbox_factory: CheckBoxFactory = QCheckBox,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("resultsPanel")
        self._maximized = False
        self._renderer = None
        self._source_active = False
        self._results_stale = False
        self._results_hidden = False
        self._rendering_paused = False
        self._snapshot_id = uuid4().hex
        self._return_position = None
        self._init_search()

        panel_layout = QVBoxLayout(self)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.setSpacing(0)
        header = self._build_header(checkbox_factory)
        panel_layout.addWidget(header)

        self._build_results_editor()
        self.source_view = SourceView(self)
        header.layout().insertWidget(2, self.source_view.navigation_controls, 0, Qt.AlignmentFlag.AlignLeft)
        self.source_view.navigation_controls.hide()
        self.source_view.search_status_changed.connect(self._source_search_count.setText)
        self.source_view.search_status_changed.connect(self._update_search_buttons)
        self._search_input.textChanged.connect(self._update_search_buttons)
        self._view_stack = self._build_view_stack()
        panel_layout.addLayout(self._view_stack, 1)
        self.bookmarks = ResultsBookmarks(self)
        panel_layout.insertWidget(1, self.bookmarks.bar)
        self.source_view.editor_changed.connect(self._connect_source_editor)
        self._connect_source_editor(self.source_view.editor)

    def _init_search(self) -> None:
        self._results_query: str | PatternSearch = ""
        self._search_matches = None
        self._current_search_match: int | None = None
        self._searched_query: str | PatternSearch | None = None
        self._search_from_viewport = True
        self._search_wheel_remainder = 0.0
        self._search_generation = 0
        self._search_work: Iterator[tuple[int, int, int] | None] | None = None
        self._pending_matches = None
        self._pending_blocks = array("I")
        self._pending_navigation: SearchDestination | None = None
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.timeout.connect(self._search_next_batch)

    def _build_header(self, checkbox_factory: CheckBoxFactory) -> QWidget:
        header = QWidget(self)
        header.setObjectName("resultsHeader")
        header.setMinimumHeight(36)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(8, 5, 8, 5)
        header_layout.setSpacing(8)

        self._add_view_buttons(header_layout)
        header_layout.addStretch()
        self._add_search_counts(header_layout)
        header_layout.addWidget(self._build_search_controls(header), 1)
        self._update_view_tips()
        self._add_wrapping_controls(header_layout, checkbox_factory)
        return header

    def _update_view_tips(self):
        if self._source_active:
            set_tip(self._source_button, "Return to results", RESULTS_PATH, shortcut="Mouse Back")
            set_tip(self._search_input, "Search all loaded lines", SEARCH_PATH, shortcut="Ctrl+F")
        else:
            set_tip(self._source_button, "View the original file", FILE_PATH, shortcut="Mouse Forward")
            set_tip(self._search_input, "Search within results", SEARCH_PATH, shortcut="Ctrl+F")

    def _add_view_buttons(self, header_layout: QHBoxLayout) -> None:
        self._expand_icon = diagonal_resize_icon()
        self._contract_icon = diagonal_resize_icon(contract=True)
        self._maximize_button = QPushButton()
        configure_action_button(self._maximize_button)
        self._update_maximize_button()
        self._maximize_button.setIconSize(QSize(18, 18))
        self._maximize_button.setObjectName("maximizeResultsButton")
        self._maximize_button.setFixedSize(38, 28)
        self._maximize_button.setStyleSheet("QPushButton#maximizeResultsButton { padding: 0; }")
        self._maximize_button.clicked.connect(self.toggle_maximized)
        header_layout.addWidget(self._maximize_button)
        # Add four transparent pixels between the 16 px symbol and the label.
        icon_size = QSize(20, 16)
        self._navigation_icons = toolbar_navigation_icons(width=icon_size.width())
        self._source_button = QPushButton("Go to results", header_layout.parentWidget())
        self._source_button.setObjectName("sourceToggleButton")
        self._source_button.setIcon(self._navigation_icons["source"])
        self._source_button.setIconSize(icon_size)
        results_width = self._source_button.sizeHint().width()
        self._source_button.setText("Go to source")
        self._source_button.setFixedWidth(max(results_width, self._source_button.sizeHint().width()))
        configure_action_button(self._source_button)
        self._source_button.clicked.connect(self.toggle_source)
        header_layout.addWidget(self._source_button)

    def _add_search_counts(self, header_layout: QHBoxLayout) -> None:
        self._search_count_label = QLabel()
        self._search_count_label.setObjectName("resultsSearchCount")
        self._source_search_count = QLabel()
        for label in (self._search_count_label, self._source_search_count):
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            label.setStyleSheet(f"color: {THEME_COLORS['ui_accent']}; font-weight: 600;")
            label.setMinimumWidth(84)
        count_size_policy = self._search_count_label.sizePolicy()
        count_size_policy.setRetainSizeWhenHidden(True)
        self._search_count_label.setSizePolicy(count_size_policy)
        self._count_stack = QStackedWidget()
        self._count_stack.setObjectName("searchCountStack")
        self._count_stack.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Preferred)
        self._count_stack.addWidget(self._search_count_label)
        self._count_stack.addWidget(self._source_search_count)
        self._search_count_label.hide()
        header_layout.addWidget(self._count_stack)

    def _build_search_controls(self, header: QWidget) -> QWidget:
        search_controls = QWidget(header)
        search_controls.setObjectName("resultsSearchControls")
        search_controls_layout = QHBoxLayout(search_controls)
        # Shrink the field before clipping the line number or match count.
        search_controls_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinAndMaxSize)
        search_controls_layout.setContentsMargins(0, 0, 0, 0)
        search_controls_layout.setSpacing(4)

        self._search_input = self._build_search_input()
        search_controls_layout.addWidget(self._search_input)

        search_controls_layout.addSpacing(3)
        self._previous_match_button = self._match_button("previous", self.find_previous)
        self._next_match_button = self._match_button("next", self.find_next)
        search_controls_layout.addWidget(self._previous_match_button)
        search_controls_layout.addWidget(self._next_match_button)
        return search_controls

    def _match_button(self, direction: str, navigate: Callable[[], None]) -> QPushButton:
        button = QPushButton()
        configure_action_button(button)
        button.setObjectName(f"{direction}MatchButton")
        label = f"{direction.capitalize()} match"
        button.setAccessibleName(label)
        if direction == "previous":
            set_tip(button, label, UP_PATH, shortcut="Shift+Wheel ↑")
        else:
            set_tip(button, label, DOWN_PATH, shortcut="Shift+Wheel ↓")
        button.setIcon(self._navigation_icons[direction])
        button.setIconSize(QSize(16, 16))
        button.setFixedSize(30, 28)
        button.setAutoRepeat(True)
        button.installEventFilter(self)
        button.clicked.connect(navigate)
        return button

    @Slot()
    def _update_search_buttons(self) -> None:
        # A button can submit newly typed text and navigate in one step.
        if self.source_active:
            source = self.source_view
            available = source.searched_query is None or source.is_searching or bool(source.matches)
        else:
            available = self.results_ready and (
                self._searched_query is None or self.is_searching or bool(self._search_matches)
            )
        enabled = available and bool(self._search_input.text())
        self._previous_match_button.setEnabled(enabled)
        self._next_match_button.setEnabled(enabled)

    def _build_search_input(self) -> QLineEdit:
        search_input = QLineEdit()
        search_input.setObjectName("resultsSearch")
        InputContextMenu(search_input, undo=True)
        search_input.setAccessibleName("Search results")
        search_input.setPlaceholderText("Press Enter to search…")
        configure_clear_button(search_input)
        search_input.setMinimumWidth(120)
        search_input.setMaximumWidth(220)
        self._pattern_indicator = QLabel("Pattern", search_input)
        self._pattern_indicator.setObjectName("searchPatternIndicator")
        self._pattern_indicator.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._pattern_indicator.setFixedHeight(16)
        self._pattern_indicator.setStyleSheet(
            f"background-color: {THEME_COLORS['ui_island']}; color: {THEME_COLORS['ui_accent']};"
            "border: none; border-radius: 3px; padding: 0 4px; font-size: 10px; font-weight: 600;"
        )
        indicator_layout = QHBoxLayout(search_input)
        indicator_layout.setContentsMargins(5, 0, 0, 0)
        indicator_layout.addWidget(self._pattern_indicator, 0,
                                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._pattern_indicator.hide()
        search_input.textChanged.connect(self._invalidate_search_results)
        search_input.returnPressed.connect(self.search_results)
        search_input.installEventFilter(self)
        self._find_shortcut = QShortcut(QKeySequence.StandardKey.Find, search_input)
        self._find_shortcut.activated.connect(self._focus_search_input)
        return search_input

    def _add_wrapping_controls(self, header_layout: QHBoxLayout, checkbox_factory: CheckBoxFactory) -> None:
        search_separator = QFrame()
        search_separator.setObjectName("resultsSearchSeparator")
        search_separator.setFrameShape(QFrame.Shape.VLine)
        search_separator.setFrameShadow(QFrame.Shadow.Plain)
        search_separator.setFixedWidth(1)
        search_separator.setMaximumHeight(22)
        search_separator.setStyleSheet(
            f"background-color: {THEME_COLORS['ui_border_strong']};"
            " border: none;"
        )
        header_layout.addWidget(search_separator)

        line_wrap_label = QLabel("Line wrapping")
        line_wrap_label.setObjectName("lineWrapLabel")
        header_layout.addWidget(line_wrap_label)

        self._line_wrap_check = checkbox_factory()
        self._line_wrap_check.setObjectName("lineWrapCheck")
        self._line_wrap_check.setAccessibleName("Line wrapping")
        set_tip(self._line_wrap_check, "Wrap long lines to fit the viewer.", WRAP_PATH)
        self._line_wrap_check.toggled.connect(self.set_line_wrapping)
        header_layout.addWidget(self._line_wrap_check)

    def _build_results_editor(self) -> None:
        self._editor = QPlainTextEdit(self)
        self._source_map = None
        self._editor.setObjectName("resultsView")
        self._editor.setReadOnly(True)
        # Rendering is programmatic; retaining undo commands only wastes memory.
        self._editor.setUndoRedoEnabled(False)
        self._editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._editor.setFont(
            QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        )
        self._editor.setStyleSheet(_results_editor_style_sheet())
        self._search_marker_scrollbar = SearchMarkerScrollBar(
            Qt.Orientation.Vertical,
            self._editor,
        )
        self._editor.setVerticalScrollBar(self._search_marker_scrollbar)
        for scrollbar in (
            self._search_marker_scrollbar,
            self._editor.horizontalScrollBar(),
        ):
            ScrollbarContextMenu(scrollbar)
            # User actions re-anchor navigation; ordinary value changes from
            # revealing a match or laying out the document must not do so.
            scrollbar.sliderPressed.connect(self._use_viewport_search_anchor)
            scrollbar.actionTriggered.connect(self._use_viewport_search_anchor)
        self._editor.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._editor.customContextMenuRequested.connect(self._results_context_menu)

    def _build_view_stack(self) -> QStackedLayout:
        stack = QStackedLayout()
        stack.addWidget(self._editor)
        stack.addWidget(self.source_view)
        self._analysis_message = QLabel(self)
        self._analysis_message.setObjectName("analysisMessage")
        self._analysis_message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._analysis_message.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._analysis_message.setStyleSheet(
            f"background: {THEME_COLORS['background']}; color: {THEME_COLORS['muted']};"
        )
        stack.addWidget(self._analysis_message)
        return stack

    def _connect_source_editor(self, source_editor):
        self._install_view_event_filters(self.source_view.surface)
        source_editor.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        source_editor.customContextMenuRequested.connect(self._source_context_menu)
        source_editor.gutter.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        source_editor.gutter.customContextMenuRequested.connect(
            lambda point: self._source_context_menu(
                source_editor.viewport().mapFromGlobal(source_editor.gutter.mapToGlobal(point))
            )
        )

    def _install_view_event_filters(self, surface):
        editor = surface.editor
        for widget in (editor, editor.viewport(), editor.gutter, surface.global_scroll):
            widget.installEventFilter(self)

    @property
    def source_active(self) -> bool:
        return self._source_active

    def set_source(
        self, lines: tuple[str, ...], total_line_count: int, *, snapshot_id: str | None = None,
    ) -> None:
        snapshot_id = snapshot_id if snapshot_id is not None else uuid4().hex
        self.source_view.set_source(lines, total_line_count, snapshot_id=snapshot_id)
        if self._snapshot_id != snapshot_id:
            self._reset_results(snapshot_id)
            self._ready_message = QLabel("Ready to analyze", self.surface)
            self._ready_message.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self._ready_message.setStyleSheet(f"color: {THEME_COLORS['muted']};")
            self.surface.layout().addWidget(self._ready_message, 0, 0, -1, -1, Qt.AlignmentFlag.AlignCenter)
        if self._source_active:
            self.source_view.ensure_view()
        self.bookmarks.refresh()

    def toggle_source(self) -> None:
        self.set_source_active(not self._source_active)


    def source_line_at(self, point) -> int | None:
        location = self.result_location_at(point)
        return location.source.line if location is not None else None


    def _results_context_menu(self, point) -> None:
        location = self.result_location_at(point)
        self._exec_line_context_menu(self._editor, point, location, show_source=True)

    def _exec_line_context_menu(self, editor, point, location, *, show_source=False) -> None:
        source = location.source if isinstance(location, ResultLocation) else location
        menu = editor.createStandardContextMenu()
        style_menu(menu)
        for action in menu.actions():
            if action.isSeparator():
                menu.removeAction(action)
        editor.set_context_target(editor.cursorForPosition(point).block() if source else None)
        try:
            if show_source:
                menu.addSeparator()
                action = menu.addAction("Show in source")
                action.setEnabled(source is not None)
                if source is not None:
                    action.triggered.connect(lambda: self.show_source_line(source.line)
                                             if source.snapshot_id == self._snapshot_id else None)
            if location is not None:
                menu.addSeparator()
                self.bookmarks.add_menu_actions(menu, location)
            menu.exec(editor.viewport().mapToGlobal(point))
        finally:
            editor.set_context_target(None)
            menu.deleteLater()

    def source_location_at(self, point) -> SourceLocation | None:
        editor = self.source_view.editor
        if not self.source_view.lines:
            return None
        block = editor.cursorForPosition(point).block()
        rect = editor.blockBoundingGeometry(block).translated(editor.contentOffset())
        if not rect.top() <= point.y() < rect.bottom():
            return None
        position = editor.location_at(block.position())
        if not isinstance(position, TextPoint) or not 0 <= position.row < len(self.source_view.lines):
            return None
        number = self.source_view.first_line + position.row
        return SourceLocation(self._snapshot_id, number)

    def _source_context_menu(self, point) -> None:
        self.source_view.clear_target()
        location = self.source_location_at(point)
        self._exec_line_context_menu(self.source_view.editor, point, location)

    @property
    def editor(self) -> QPlainTextEdit:
        """Return the read-only editor displaying formatted results."""

        return self._editor

    @property
    def is_maximized(self) -> bool:
        return self._maximized


    @Slot()
    def _focus_search_input(self) -> None:
        self._search_input.setFocus()
        self._search_input.selectAll()

    def focus_editor(self) -> None:
        self._search_input.deselect()
        self._search_input.clearFocus()
        target = (self.source_view.editor if self._source_active else
                  self._analysis_message if self._results_hidden else self._editor)
        target.setFocus()

    @Slot()
    def toggle_maximized(self) -> None:
        self.set_maximized(not self._maximized)

    def set_maximized(self, maximized: bool) -> None:
        """Update the results expansion state and notify the window shell."""

        if maximized == self._maximized:
            return

        self.source_view.clear_target()
        self._maximized = maximized
        self._update_maximize_button()
        self.maximized_changed.emit(maximized)

    def _update_maximize_button(self) -> None:
        label = "Show patterns and options" if self._maximized else "Hide patterns and options"
        self._maximize_button.setIcon(self._contract_icon if self._maximized else self._expand_icon)
        self._maximize_button.setAccessibleName(label)
        set_tip(self._maximize_button, label, PROFILE_PATH if self._maximized else EXPAND_PATH)


    @Slot()
    def _use_viewport_search_anchor(self) -> None:
        """Start the next navigation from the top visible text line."""

        self._search_from_viewport = True


    @property
    def is_searching(self) -> bool:
        return self._search_work is not None


    @Slot()
    def _search_next_batch(self) -> None:
        self._advance_search(self._search_generation)

    def _has_submitted_search(self) -> bool:
        if self._source_active:
            return bool(self.source_view.searched_query)
        return bool(self._searched_query) and self.results_ready

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.FontChange and isinstance(watched, QPlainTextEdit):
            source = self.source_view.editor
            active, other = (source, self._editor) if self.source_active else (self._editor, source)
            if watched is active:
                # Qt applies Ctrl+wheel and menu zoom to the active editor's font.
                self._set_editor_zoom(other, active.font().pointSizeF())
        if event.type() == QEvent.Type.Wheel and self._handle_search_wheel(event):
            return True
        if (event.type() == QEvent.Type.KeyPress and watched is self._search_input
                and event.modifiers() == Qt.KeyboardModifier.NoModifier
                and event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down) and self._has_submitted_search()):
            if event.key() == Qt.Key.Key_Up:
                self.find_previous()
            else:
                self.find_next()
            return True
        return super().eventFilter(watched, event)

    @staticmethod
    def _set_editor_zoom(editor, points: float) -> None:
        font = editor.font()
        if points > 0 and font.pointSizeF() != points:
            font.setPointSizeF(points)
            editor.setFont(font)

    def _handle_search_wheel(self, event) -> bool:
        if event.modifiers() != Qt.KeyboardModifier.ShiftModifier:
            self._search_wheel_remainder = 0.0
            return False
        if not self._has_submitted_search():
            return False

        editor = self.source_view.editor if self._source_active else self._editor
        delta = event.angleDelta()
        units_per_step = 120
        if delta.isNull():
            delta = event.pixelDelta()
            units_per_step = max(1, editor.fontMetrics().height())
        if abs(delta.y()) <= abs(delta.x()):
            self._search_wheel_remainder = 0.0
            return False
        editor._cancel_wheel()
        if event.phase() == Qt.ScrollPhase.ScrollBegin or self._search_wheel_remainder * delta.y() < 0:
            self._search_wheel_remainder = 0.0
        self._search_wheel_remainder += delta.y() / units_per_step
        steps = int(round(self._search_wheel_remainder, 9))
        self._search_wheel_remainder -= steps
        navigate = self.find_previous if steps > 0 else self.find_next
        for _ in range(abs(steps)):
            navigate()
        event.accept()
        return True


    @Slot()
    def find_next(self) -> None:
        """Move to the next result-search match, wrapping at the end."""

        if self._source_active:
            self.source_view.navigate(True)
        else:
            self._navigate_search("next")

    @Slot()
    def find_previous(self) -> None:
        """Move to the previous result-search match, wrapping at the start."""

        if self._source_active:
            self.source_view.navigate(False)
        else:
            self._navigate_search("previous")
