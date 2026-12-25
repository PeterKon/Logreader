"""Logreader's built-in user guide."""

from collections.abc import Iterator

from PySide6.QtCore import QItemSelectionModel, QSize, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QBoxLayout,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from .menu_icons import BOOK_PATH
from .split_dialog import DialogSplitter, SplitDialog
from .theme import THEME_COLORS as C

GUIDE_TITLE = "User guide"

_GUIDE_STYLE = f"""
    QLabel {{ color: {C['ui_menu_text']}; font-size: 14px; }}
    QListWidget#guideTopics {{
        background: {C['ui_caption']}; color: {C['ui_text']}; font-size: 14px;
        border: none; outline: none; padding: 0;
    }}
    QListWidget#guideTopics::item {{ height: 34px; padding: 0 8px 0 17px; border-radius: 5px; }}
    QListWidget#guideTopics::item:disabled {{ padding: 4px 3px 0 5px; }}
    QListWidget#guideTopics::item:enabled:hover {{ background: {C['ui_button']}; }}
    QListWidget#guideTopics::item:enabled:selected {{ background: {C['selection']}; color: {C['ui_text']}; }}
    QFrame#pickerRow {{ border-bottom: 1px solid {C['ui_border']}; }}
    QComboBox {{
        color: {C['ui_text']}; background: {C['ui_canvas']}; font-size: 14px;
        border: 1px solid {C['ui_border_strong']}; border-radius: 4px; padding: 7px; combobox-popup: 0;
    }}
    QComboBox:focus {{ border-color: {C['ui_accent']}; }}
    QComboBox QAbstractItemView {{
        color: {C['ui_text']}; background: {C['ui_caption']}; font-size: 14px; outline: none;
        border: 1px solid {C['ui_border_strong']}; selection-background-color: {C['selection']};
    }}
    QComboBox QAbstractItemView::item {{ min-height: 30px; padding: 0 6px; }}
    QFrame#guideReading {{ background: {C['ui_canvas']}; border-bottom-right-radius: 7px; }}
    QScrollArea, QWidget#article {{ background: transparent; border: none; }}
    QLabel#articleTitle {{ color: {C['ui_text']}; font-size: 17px; font-weight: 600; }}
    QLabel#heading {{ color: {C['ui_text']}; font-weight: 600; }}
    QLabel#number {{ color: {C['ui_accent']}; font-weight: 600; }}
    QFrame#rule {{ background: {C['ui_border']}; }}
    QFrame#example {{ background: {C['background']}; border: 1px solid {C['ui_border']}; border-radius: 5px; }}
    QFrame#exampleSummary {{
        background: {C['summary_background']}; border-top-left-radius: 4px; border-top-right-radius: 4px;
    }}
    QLabel#log, QLabel#lineNumber, QLabel#total {{
        font-family: Consolas; font-size: 13px; color: {C['body']};
    }}
    QLabel#lineNumber {{ color: {C['muted']}; }}
    QLabel#total {{ color: {C['ui_text']}; font-weight: 700; }}
    QPushButton#samplePattern {{
        background: transparent; padding: 0; min-height: 0; min-width: 0; border: none; border-radius: 3px;
    }}
    QPushButton#samplePattern:hover, QPushButton#samplePattern:focus {{ background: {C['summary_hover']}; }}
    QPushButton#samplePattern:checked {{ background: {C['selection']}; }}
    QLabel#caption, QFrame#related QLabel {{ color: {C['ui_menu_number']}; font-size: 13px; }}
    QFrame#related {{ border-top: 1px solid {C['ui_border']}; }}
    QFrame#related QPushButton {{
        color: {C['ui_accent']}; background: transparent; font-size: 13px;
        border: none; padding: 3px 0; min-height: 0; min-width: 0;
    }}
    QFrame#related QPushButton:hover, QFrame#related QPushButton:focus {{ text-decoration: underline; }}
"""

_TEXT_STYLE = f"""<style>
    b {{ color: {C['ui_text']}; font-weight: 600; }}
    code {{ color: {C['hit_count']}; font-family: Consolas; font-size: 13px; }}
    .sample {{ color: {C['body']}; font-family: Consolas; font-size: 13px; }}
    .match {{ color: {C['match']}; font-weight: 700; }}
    .found {{ color: {C['background']}; background-color: {C['search_current']}; font-weight: 700; }}
    .matched {{ color: {C['matched_text']}; }}
    .exclusive {{ color: {C['ui_exclusive']}; }}
    .excluded {{ color: {C['ui_excluded']}; }}
    .accent {{ color: {C['ui_accent']}; }}
</style>"""


def _label(text, role="paragraph"):
    label = QLabel()
    label.setObjectName(role)
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    label.setWordWrap(True)
    if role in ("paragraph", "number", "heading"):
        text = f'<p style="margin: 0; line-height: 110%;">{text}</p>'
    label.setText(_TEXT_STYLE + text)
    return label


def _add(layout, block):
    if isinstance(block, QLayout):
        layout.addLayout(block)
    else:
        layout.addWidget(_label(block) if isinstance(block, str) else block)


def _section(title, *blocks):
    layout = QVBoxLayout()
    layout.setSpacing(4)
    layout.addWidget(_label(title, "heading"))
    for i, block in enumerate(blocks):
        if i:
            layout.addSpacing(4)
        _add(layout, block)
    return layout


def _steps(*steps):
    grid = QGridLayout()
    grid.setContentsMargins(5, 0, 0, 0)
    grid.setSpacing(9)
    grid.setColumnStretch(1, 1)
    for i, step in enumerate(steps):
        grid.addWidget(_label(f"{i + 1}.", "number"), i, 0, Qt.AlignmentFlag.AlignTop)
        grid.addWidget(_label(step), i, 1)
    return grid


def _comparison(*rows):
    grid = QGridLayout()
    grid.setVerticalSpacing(9)
    grid.setHorizontalSpacing(12)
    grid.setColumnStretch(0, 24)
    grid.setColumnStretch(1, 76)
    for i in range(len(rows) + 1):
        rule = QFrame()
        rule.setObjectName("rule")
        rule.setFixedHeight(1)
        grid.addWidget(rule, 2 * i, 0, 1, 2)
    for i, (name, example) in enumerate(rows):
        term = _label(name, "heading")
        term.setWordWrap(False)
        grid.addWidget(term, 2 * i + 1, 0, Qt.AlignmentFlag.AlignTop)
        grid.addWidget(_label(example), 2 * i + 1, 1)
    return grid


def _link_button():
    button = QPushButton()
    button.setAutoDefault(False)
    button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


class _ExampleResults(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("example")
        self.setAccessibleName("Example results with two matches on line 42")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        summary = QFrame()
        summary.setObjectName("exampleSummary")
        summary_layout = QVBoxLayout(summary)
        summary_layout.setContentsMargins(8, 7, 8, 7)
        summary_layout.setSpacing(1)
        total = _label("2 matches:", "total")
        total.setContentsMargins(4, 2, 0, 2)
        summary_layout.addWidget(total)
        patterns = QHBoxLayout()
        patterns.setSpacing(7)
        self.buttons = []
        for word in ("ERROR:", "REFUSED"):
            button = _link_button()
            button.setObjectName("samplePattern")
            button.setAccessibleName(f"Find {word} on line 42")
            button.setCheckable(True)
            button.clicked.connect(self._highlight)
            button_layout = QHBoxLayout(button)
            button_layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
            button_layout.setContentsMargins(4, 3, 4, 3)
            label = _label(f"<code>{word}</code> <b>1</b>", "log")
            label.setWordWrap(False)
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            button_layout.addWidget(label)
            patterns.addWidget(button)
            self.buttons.append(button)
        patterns.addStretch()
        summary_layout.addLayout(patterns)
        layout.addWidget(summary)

        log = QGridLayout()
        log.setContentsMargins(12, 13, 12, 14)
        log.setHorizontalSpacing(10)
        log.setVerticalSpacing(5)
        log.setColumnStretch(1, 1)
        self.line = _label("", "log")
        self._highlight()
        for i, line in enumerate((
            _label("12:04:01 &nbsp;Connecting to database", "log"),
            self.line,
            _label("12:04:03 &nbsp;Retrying in 5 s", "log"),
        )):
            log.addWidget(_label(str(i + 41), "lineNumber"), i, 0, Qt.AlignmentFlag.AlignTop)
            log.addWidget(line, i, 1)
        layout.addLayout(log)

    def _highlight(self):
        for button in self.buttons:
            if button is not self.sender():
                button.setChecked(False)
        error, refused = ("found" if button.isChecked() else "match" for button in self.buttons)
        self.line.setText(
            _TEXT_STYLE + f'<span class="matched">12:04:02 &nbsp;<span class="{error}">ERROR:</span> '
            f'Connection <span class="{refused}">refused</span></span>'
        )


def _rule_examples():
    frame = QFrame()
    frame.setObjectName("example")
    frame.setAccessibleName("Outcomes for three log lines")
    grid = QGridLayout(frame)
    grid.setContentsMargins(12, 10, 12, 10)
    grid.setSpacing(6)
    grid.setColumnStretch(0, 1)
    for i, (line, result) in enumerate((
        ('api <span class="match">ERROR</span> /orders', '<span class="matched">Match</span>'),
        ("web ERROR /orders", "Missing api"),
        ("api ERROR /health", "Excluded"),
    )):
        grid.addWidget(_label(line, "log"), i, 0)
        grid.addWidget(_label(result, "caption"), i, 1, Qt.AlignmentFlag.AlignRight)
    return frame


def _scan_range():
    layout = QVBoxLayout()
    layout.setSpacing(5)
    bar = QHBoxLayout()
    bar.setSpacing(2)
    for color, width in (("ui_border_strong", 4), ("ui_accent", 1)):
        segment = QFrame()
        segment.setStyleSheet(f"background: {C[color]}; border-radius: 2px;")
        segment.setFixedHeight(10)
        bar.addWidget(segment, width)
    layout.addLayout(bar)
    captions = QHBoxLayout()
    captions.addWidget(_label("1 - 4,000 skipped", "caption"))
    scanned = _label('<span class="accent">4,001 - 5,000 scanned</span>', "caption")
    scanned.setAlignment(Qt.AlignmentFlag.AlignRight)
    captions.addWidget(scanned)
    layout.addLayout(captions)
    return layout


class _Article(QScrollArea):
    def __init__(self, title, related, *blocks):
        super().__init__()
        self.related = related
        self.setAccessibleName(title)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        contents = QWidget()
        contents.setObjectName("article")
        layout = QVBoxLayout(contents)
        layout.setContentsMargins(0, 11, 0, 20)
        layout.setSpacing(16)
        layout.addWidget(_label(title, "articleTitle"))
        for block in blocks:
            _add(layout, block)
        layout.addStretch()
        self.setWidget(contents)


class _RelatedTopics(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("related")
        self.setMinimumWidth(1)
        self.label = QLabel("Related")
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 12, 0, 14)
        self.row.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.row.addWidget(self.label, 0, Qt.AlignmentFlag.AlignLeft)
        self.links = QHBoxLayout()
        self.links.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.buttons = (_link_button(), _link_button())
        for button in self.buttons:
            self.links.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        self.row.addLayout(self.links)

    def set_topics(self, topics):
        for button, topic in zip(self.buttons, topics, strict=True):
            button.setText(topic)
        self._wrap()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._wrap()

    def _wrap(self):
        links_width = sum(button.sizeHint().width() for button in self.buttons) + 17
        row_width = self.label.sizeHint().width() + 18 + links_width
        for layout, width, gap in ((self.links, links_width, 17), (self.row, row_width, 18)):
            fits = width <= self.width()
            layout.setDirection(QBoxLayout.Direction.LeftToRight if fits else QBoxLayout.Direction.TopToBottom)
            layout.setSpacing(gap if fits else 2)


class _TopicDivider(QStyledItemDelegate):
    def paint(self, painter, option, index):
        rect = option.rect.adjusted(8, 0, -8, 0)
        painter.fillRect(rect.left(), rect.center().y(), rect.width(), 1, QColor(C["ui_border"]))


class _TopicList(QListWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("guideTopics")
        self.setAccessibleName("Guide topics")
        self.setWordWrap(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)

    def add_heading(self, title: str | None):
        item = QListWidgetItem(title or "", self)
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        if title is None:
            item.setSizeHint(QSize(0, 16))
            self.setItemDelegateForRow(self.row(item), _TopicDivider(self))
            return
        font = self.font()
        font.setPixelSize(13)
        font.setWeight(QFont.Weight.DemiBold)
        item.setFont(font)
        item.setForeground(QColor(C["ui_pattern_heading"]))
        item.setSizeHint(QSize(0, 32))

    def moveCursor(self, action, modifiers):  # noqa: N802
        index = super().moveCursor(action, modifiers)
        # Home and Page Up/Down can land on a disabled heading.
        if index.isValid() and not index.flags() & Qt.ItemFlag.ItemIsEnabled:
            return index.siblingAtRow(index.row() + 1)
        return index

    def scrollTo(self, index, hint=QListWidget.ScrollHint.EnsureVisible):  # noqa: N802
        previous = index.siblingAtRow(index.row() - 1)
        if previous.isValid() and not previous.flags() & Qt.ItemFlag.ItemIsEnabled:
            super().scrollTo(previous, hint)
        super().scrollTo(index, hint)

    def selectionCommand(self, index, event=None):  # noqa: N802
        # The displayed article always has a selected topic, even after a Ctrl-click.
        flags = QItemSelectionModel.SelectionFlag
        return flags.ClearAndSelect if index.isValid() else flags.NoUpdate

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if self.currentItem() is not None:
            self.scrollToItem(self.currentItem())


class UserGuideDialog(SplitDialog):
    def __init__(self, parent):
        super().__init__(GUIDE_TITLE, parent, BOOK_PATH)
        self.buttons.hide()
        self.setMinimumSize(320, 320)
        self.resize(self.DEFAULT_WIDTH, 580)
        self.body_layout.setSpacing(0)
        self.body_layout.parentWidget().setStyleSheet(_GUIDE_STYLE)

        self.topics = _TopicList()
        self.picker_row = QFrame()
        self.picker_row.setObjectName("pickerRow")
        picker_layout = QHBoxLayout(self.picker_row)
        picker_layout.setContentsMargins(14, 9, 14, 11)
        self.picker = QComboBox()
        self.picker.setAccessibleName("Choose a guide topic")
        self.picker.textActivated.connect(self._select_topic)
        picker_layout.addWidget(self.picker)
        self.picker_row.hide()
        self.body_layout.addWidget(self.picker_row)

        reading = QFrame()
        reading.setObjectName("guideReading")
        reading.setMinimumWidth(290)
        layout = QVBoxLayout(reading)
        layout.setContentsMargins(15, 0, 21, 0)
        layout.setSpacing(0)
        self.pages = QStackedWidget()
        for heading, articles in _article_groups():
            self.topics.add_heading(heading)
            for name, article in articles.items():
                item = QListWidgetItem(name, self.topics)
                item.setData(Qt.ItemDataRole.UserRole, self.pages.addWidget(article))
                self.picker.addItem(name)
        self.picker.setMaxVisibleItems(self.picker.count())
        layout.addWidget(self.pages, 1)
        self.related = _RelatedTopics()
        for button in self.related.buttons:
            button.clicked.connect(lambda checked, link=button: self._select_topic(link.text()))
        layout.addWidget(self.related)

        self.splitter = DialogSplitter(self.topics, reading, handle_name="Topic list width", proportions=(1, 2))
        self.body_layout.addWidget(self.splitter, 1)
        self.topics.currentItemChanged.connect(self._show_topic)
        self._select_topic(self.picker.currentText())

    def _show_topic(self, current, previous):
        for item in (previous, current):
            if item is not None:
                font = self.topics.font()
                font.setWeight(QFont.Weight.DemiBold if item is current else QFont.Weight.Normal)
                item.setFont(font)
        row = current.data(Qt.ItemDataRole.UserRole)
        self.picker.setCurrentIndex(row)
        self.pages.setCurrentIndex(row)
        page = self.pages.currentWidget()
        page.verticalScrollBar().setValue(0)
        self.related.set_topics(page.related)

    def _select_topic(self, name):
        item, = self.topics.findItems(name, Qt.MatchFlag.MatchExactly)
        self.topics.setCurrentItem(item)
        (self.picker if self.picker.isVisible() else self.topics).setFocus()

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            target = self.focusWidget()
            if target is self.splitter.handle(1):
                self.splitter.reset_sizes()
                return
            if isinstance(target, QPushButton):
                target.click()
                return
        super().keyPressEvent(event)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        compact = self.width() <= 510
        move_focus = self.topics.hasFocus() if compact else self.picker.hasFocus()
        left = self.splitter.widget(0)
        if not compact:
            left.setMinimumWidth(max(210, round(self.width() * .26)))
            left.setMaximumWidth(round(self.width() * .48))
        left.setVisible(not compact)
        self.picker_row.setVisible(compact)
        if move_focus:
            (self.picker if compact else self.topics).setFocus()


def _article_groups() -> Iterator[tuple[str | None, dict[str, _Article]]]:
    yield "Analyzing logs", {
        "Analyze a log": _Article(
            "Find errors in a log", ("Built-in patterns", "Results and source"),
            _steps(
                "Choose <b>Open file</b> or drop a log into Logreader.",
                "Under <b>Common patterns</b>, select <b>Error:</b> and <b>Refused</b>.",
                "Click <b>Analyze</b>.",
            ),
            _ExampleResults(),
            _section(
                "Why are there two matches?",
                "Logreader counts each occurrence. Line 42 contains two matches, shown in red. Lines 41 and 43 "
                "provide context.",
            ),
            _section(
                "Follow a match",
                "Select a pattern in the summary to find its matches. To see the original line, right-click the "
                "result and choose <b>Show in source</b>.",
            ),
        ),
        "Analyze all tabs": _Article(
            "Analyze several files at once", ("Profiles and defaults", "Context and scan limits"),
            "Open or drop two or more logs. Each file opens in its own tab. <b>Analyze</b> scans the current tab.",
            "Click the arrow next to <b>Analyze</b> to see the two choices under <b>Analyze all tabs</b>.",
            _section(
                "Use this tab's filters",
                "Apply the current tab’s patterns, including its exclusive rules and exclusions, to every file "
                "for one run. Each tab keeps its own context, scan limit and display options.",
            ),
            _section(
                "Use each tab's filters",
                "Run each file with its own patterns and options. For example, look for HTTP errors in a web log "
                "and database issues in a server log.",
            ),
            _section(
                "Review the results",
                "The status bar shows totals across files. Select a tab to read its results. A shared run leaves "
                "each tab’s pattern selections intact.",
            ),
        ),
    }
    yield "Patterns and options", {
        "Built-in patterns": _Article(
            "Choose built-in patterns", ("Text and Regex", "Profiles and defaults"),
            _section(
                "Common patterns",
                "Look for words such as <b>Failed</b> or <b>Timeout</b>. Select both <b>Error:</b> and "
                "<b>Error</b> to cover messages with and without a colon.",
            ),
            _comparison(
                ("Error:", '<span class="sample"><span class="match">ERROR:</span> Connection refused</span>'),
                ("Error", '<span class="sample">An <span class="match">error</span> occurred</span>'),
            ),
            _section(
                "Advanced patterns",
                "Choose a category under <b>Network</b>, <b>Application</b>, <b>Database</b> or <b>System</b>. "
                "For example, use <b>HTTP 5xx</b> to find server errors in HTTP responses.",
            ),
            _section(
                "What does 9/22 mean?",
                "Nine of 22 common patterns are selected. Use the tab’s checkbox to select or clear all 22. "
                "Click a group heading to change only that group.",
                "<b>Analyze</b> uses enabled patterns from all three pattern tabs.",
            ),
        ),
        "Text and Regex": _Article(
            "Add text or a regular expression", ("Exclusive and Exclude", "Built-in patterns"),
            "Open <b>Text and Regex</b>. Use plain text for a phrase or a regular expression for text that "
            "varies.",
            _comparison(
                ("Plain text matches", "<code>request=42</code> finds that sequence."),
                ("Regex matches", "<code>request=[0-9]+</code> finds a request number, "
                 "such as <code>request=875</code>."),
            ),
            _steps(
                "Type a pattern and click <b>Add</b> or press <b>Enter</b>. Text left in the input box is a "
                "draft.",
                "You can also use <b>Add preset</b> for common formats such as <b>IPv4 addresses</b>.",
                "Click <b>Analyze</b> to apply the enabled patterns.",
            ),
            _section(
                "Change one pattern",
                "Right-click a row to turn on <b>Case sensitive</b> or choose <b>Disable</b> to skip it. "
                "<b>Edit…</b> changes the pattern. <b>Rename…</b> changes the label of a custom pattern.",
            ),
        ),
        "Exclusive and Exclude": _Article(
            "Require or exclude text on a line", ("Text and Regex", "Context and scan limits"),
            "Right-click a pattern in <b>Text and Regex</b> to set its role. These three rules find API errors "
            "and skip health checks.",
            _comparison(
                ("Normal", "<code>ERROR</code> produces a match."),
                ('<span class="exclusive">Exclusive</span>', "Require <code>api</code> on the same line. "
                 "With several exclusive patterns, the line must match at least one."),
                ('<span class="excluded">Exclude</span>', "Skip all matches on lines containing <code>health</code>."),
            ),
            _rule_examples(),
            _section(
                "Why can an excluded line still appear?",
                "It can appear as context for a nearby match. Only built-in and <b>Normal</b> patterns create "
                "matches.",
            ),
        ),
        "Context and scan limits": _Article(
            "Set the scan range and context", ("Results and source", "Troubleshooting"),
            "Open <b>Options</b> in the current tab. After changing a value, click <b>Analyze</b> to update the "
            "results.",
            _section(
                "Max lines scanned",
                "Logreader scans the end of the file. With a limit of 1,000 lines in a file of 5,000, the scan "
                "starts at line 4,001.",
            ),
            _scan_range(),
            _section(
                "Context around matches",
                "Set how many lines to show before and after a match. Use <b>0</b> for matching lines only. "
                "Nearby matches can share the same context.",
            ),
            _section(
                "Combined view and Line spacing",
                "Keep <b>Combined view</b> on for one list in file order. Turn it off to group results by "
                "pattern. <b>Line spacing</b> adds a gap between separate groups of lines.",
            ),
        ),
    }
    yield "Reviewing results", {
        "Results and source": _Article(
            "Trace a result to its source", ("Context and scan limits", "Bookmarks and notes"),
            _section(
                "Find more matches for a pattern",
                "Select its name or count in the match summary. Use the arrows beside the search box to move "
                "between its matches. Choose <b>View</b> › <b>Pin match summary</b> to keep the counts visible "
                "as you scroll.",
            ),
            _section(
                "Open the original line",
                _steps(
                    "Right-click a result and choose <b>Show in source</b>.",
                    "To jump to another line, enter its original number and click <b>Go to line</b>.",
                    "Click <b>Go to results</b> to return to your place.",
                ),
            ),
            _section(
                "Where does Ctrl+F search?",
                "In results, it searches the displayed log text, including context. Choose <b>Go to source</b> "
                "to search all loaded lines. Enter the text and press <b>Enter</b>. Each view remembers its own "
                "search.",
                "Use <b>Analyze</b> when you want new results from your patterns.",
            ),
        ),
        "Bookmarks and notes": _Article(
            "Bookmark a line and add a note", ("Results and source", "Sessions and exports"),
            _steps(
                "Right-click a line in results or source and choose <b>Add bookmark</b>. Give it a name.",
                "Right-click the bookmark and choose <b>Add note</b>. Use <b>Open note</b> to read or edit it "
                "later.",
                "Select the bookmark to revisit the line. <b>Reorder</b> sorts bookmarks by source line number.",
            ),
            _section(
                "Why does a bookmark only work in source?",
                "A bookmark made in source stays there unless you choose <b>Convert when shown in results</b>. A "
                "<b>(c)</b> prefix means a previously bookmarked result now appears only in source.",
            ),
            _section(
                "What does Unresolved mean?",
                "The saved line has changed or is outside the loaded range. Check the file and scan limit. You "
                "can still open the bookmark’s note.",
                "Use <b>File</b> › <b>Save session…</b> to keep bookmarks and notes with your tabs.",
            ),
        ),
    }
    yield "Saving and reusing work", {
        "Profiles and defaults": _Article(
            "Reuse patterns and options", ("Analyze all tabs", "Sessions and exports"),
            _section(
                "Start with a preset",
                "Choose <b>Profiles</b> › <b>Presets</b> › <b>HTTP errors</b> to look for HTTP 4xx and 5xx "
                "responses. A profile replaces the current tab’s patterns and options. Click <b>Analyze</b> to "
                "update the results.",
            ),
            _section(
                "Save your own profile",
                _steps(
                    "Adjust the patterns and options, then choose <b>Profiles</b> › <b>Save as new profile…</b>.",
                    "In another tab, choose it under <b>Saved profiles</b>.",
                    "When a saved profile shows <b>(modified)</b>, use <b>Save changes…</b> to update it. Use "
                    "<b>Save as new profile…</b> to keep both versions.",
                ),
            ),
            _section(
                "Start new files with these settings",
                "Choose <b>Settings</b> › <b>Patterns and options</b> › <b>Use settings from current tab</b>. "
                "This affects new files. Set <b>Zoom and line wrapping</b> separately in the same menu.",
            ),
        ),
        "Sessions and exports": _Article(
            "Save your work or share results", ("Profiles and defaults", "Bookmarks and notes"),
            _section(
                "Continue an investigation",
                "<b>File</b> › <b>Save session…</b> keeps the open tabs, file paths, filters, drafts, bookmarks "
                "and notes. A session contains no copies of the logs or results. Keep the original files "
                "available.",
            ),
            _section(
                "Reopen a session",
                "Choose <b>File</b> › <b>Open session…</b> and review the tabs in the preview. Opening a session "
                "replaces your current tabs. Choose <b>Save current session</b> first to keep them.",
                "Click <b>Analyze</b> to rebuild results unless <b>Analyze files when opened</b> is on. To "
                "resume next time, enable <b>Reopen previous session on startup</b> in <b>Settings</b>.",
            ),
            _section(
                "Share a report",
                "Choose <b>File</b> › <b>Export results…</b> for the active tab’s full text report, including "
                "line numbers and context. A <code>&gt;</code> marks each matching line. To share just a few "
                "lines, select and copy them.",
            ),
        ),
    }
    yield None, {
        "Troubleshooting": _Article(
            "Missing matches or files", ("Exclusive and Exclude", "Context and scan limits"),
            _section(
                "No matches found",
                "Enable a built-in or <b>Normal</b> pattern. In <b>Text and Regex</b>, check <b>Case "
                "sensitive</b>, <b>Exclusive</b> and <b>Exclude</b>. Click <b>Analyze</b> again.",
                "If the controls are hidden, choose <b>View</b> › <b>Show patterns and options</b>.",
            ),
            _section(
                "Earlier lines are missing",
                "Check the scanned line count in the status bar. Under <b>Options</b>, increase <b>Max lines "
                "scanned</b> to cover the lines you need, then click <b>Analyze</b>.",
            ),
            _section(
                "File changed on disk",
                "Hover over the tab to check its path and status. Choose <b>File</b> › <b>Reload file</b> or "
                "press <b>F5</b>. If the file is unavailable, the tab can still show the previous contents.",
            ),
            _section(
                "A saved session can’t find a file",
                "Choose <b>Retry</b> if the file is back at the same path. If it moved, choose <b>Replace "
                "file…</b> and select its new location.",
            ),
        ),
    }
