"""Logreader's built-in user guide."""

from collections.abc import Iterator

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QBoxLayout,
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..core import SearchPattern, analyze_lines
from .filter_panel import VisibleCheckBox
from .menu_icons import BOOK_PATH, FILE_PATH, menu_icon
from .theme import THEME_COLORS as C
from .topic_dialog import TopicDialog
from .widgets.search_widgets import search_count_text

GUIDE_TITLE = "User guide"

_GUIDE_STYLE = f"""
    QLabel {{ color: {C['ui_menu_text']}; font-size: 14px; }}
    QListWidget#guideTopics {{
        padding: 0 10px 12px; border-right: 1px solid {C['ui_border']};
        border-radius: 0; border-bottom-left-radius: 7px;
    }}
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
    QFrame#sampleChoices {{ background: {C['ui_caption']}; border: 1px solid {C['ui_border']}; border-radius: 6px; }}
    QPushButton#sampleContext, QPushButton#sampleSource {{
        font-size: 13px; min-width: 32px; min-height: 26px; padding: 0;
        background: transparent; border: 1px solid transparent; border-radius: 4px;
    }}
    QPushButton#sampleContext:checked, QPushButton#sampleSource {{
        background: {C['selection']}; border-color: {C['ui_accent']}; font-weight: 600;
    }}
    QPushButton#sampleSource {{ min-width: 110px; min-height: 30px; }}
    QPushButton#sampleContext:hover, QPushButton#sampleSource:hover {{ background: {C['ui_button_hover']}; }}
    QPushButton#sampleContext:focus, QPushButton#sampleSource:focus {{ border: 1px dashed {C['ui_text']}; }}
    QFrame#selectedLine {{ background: {C['summary_active']}; border-left: 3px solid {C['ui_accent']}; }}
    QCheckBox {{ color: {C['ui_menu_text']}; font-size: 13px; }}
    QCheckBox::indicator:checked {{ background: {C['ui_primary']}; }}
    QCheckBox::indicator:focus {{ border: 1px dashed {C['ui_text']}; }}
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
    grid.setVerticalSpacing(6)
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
            _label("12:04:01 &nbsp;Connecting to printer", "log"),
            self.line,
            _label("12:04:03 &nbsp;Trying again in 5 seconds", "log"),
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


_PRINTER_LOG = (
    "Loading network settings",
    "Firewall blocked port 9100",
    "Connecting to printer",
    "ERROR: Connection refused",
    "Trying again in 5 seconds",
    "Checking network",
    "Connecting to printer",
    "ERROR: Printer offline",
    "Switching to backup printer",
    "Print job complete",
)


class _LogExample(QWidget):
    def __init__(self, name, lines, first, *, selected=None):
        super().__init__()
        self.setAccessibleName(name)
        self.lines = dict(enumerate(lines, first))
        self.first = first
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(9)
        self.controls = QHBoxLayout()
        layout.addLayout(self.controls)
        frame = QFrame()
        frame.setObjectName("example")
        layout.addWidget(frame)
        body = QVBoxLayout(frame)
        body.setContentsMargins(0, 0, 0, 7)
        body.setSpacing(0)
        summary = QFrame()
        summary.setObjectName("exampleSummary")
        header = QHBoxLayout(summary)
        header.setContentsMargins(12, 8, 12, 8)
        self.total = _label("", "total")
        self.detail = _label("", "caption")
        self.detail.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(self.total)
        header.addWidget(self.detail, 1)
        body.addWidget(summary)
        body.addSpacing(7)
        self.rows = {}
        for number in self.lines:
            row = QFrame()
            if number == selected:
                row.setObjectName("selectedLine")
            cells = QHBoxLayout(row)
            cells.setSpacing(10)
            number_label = _label(str(number), "lineNumber")
            number_label.setWordWrap(False)
            message = _label("", "log")
            caption = _label("", "caption")
            caption.setWordWrap(False)
            cells.addWidget(number_label, 0, Qt.AlignmentFlag.AlignTop)
            cells.addWidget(message, 1)
            cells.addWidget(caption, 0, Qt.AlignmentFlag.AlignTop)
            body.addWidget(row)
            self.rows[number] = row, message, caption

    def _analyze(self, context: int, *filters: SearchPattern) -> tuple[list[int], set[int]]:
        patterns = (SearchPattern("error", "ERROR:", context=context), *filters)
        result = analyze_lines(self.lines.values(), patterns, line_offset=self.first - 1).category("error")
        shown = [line for excerpt in result.excerpts for line in excerpt.lines]
        return [line.number for line in shown], {line.number for line in shown if line.is_match}

    def _display(self, matches, captions, detail, *, title=None):
        self.total.setText(title or search_count_text(len(matches)))
        self.detail.setText(detail)
        previous = None
        for number, (row, message, caption) in self.rows.items():
            row.setVisible(number in captions)
            if number not in captions:
                continue
            gap = previous is not None and number > previous + 1
            row.layout().setContentsMargins(12, 12 if gap else 3, 12, 3)
            previous = number
            text = self.lines[number]
            if number in matches:
                text = text.replace("ERROR:", '<span class="match">ERROR:</span>')
                text = f'<span class="matched">{text}</span>'
            message.setText(_TEXT_STYLE + text)
            caption.setText(_TEXT_STYLE + captions[number])


class _ContextExample(_LogExample):
    def __init__(self):
        super().__init__("Example of context around two matches", _PRINTER_LOG, 39)
        self.controls.addWidget(_label("Context around matches", "sampleLabel"), 1)
        choices = QFrame()
        choices.setObjectName("sampleChoices")
        buttons = QHBoxLayout(choices)
        buttons.setContentsMargins(3, 3, 3, 3)
        buttons.setSpacing(3)
        self.group = QButtonGroup(self)
        for value in range(3):
            button = _link_button()
            button.setObjectName("sampleContext")
            button.setText(str(value))
            button.setAccessibleName(f"Context around matches: {value}")
            button.setCheckable(True)
            self.group.addButton(button, value)
            buttons.addWidget(button)
        self.controls.addWidget(choices)
        self.group.button(1).setChecked(True)
        self.group.idClicked.connect(self._show_context)
        self._show_context(1)

    def _show_context(self, context):
        shown, matches = self._analyze(context)
        captions = {}
        for number in shown:
            if number in matches:
                captions[number] = '<span class="matched">Match</span>'
            elif sum(abs(number - hit) <= context for hit in matches) > 1:
                captions[number] = '<span class="accent">Shared context</span>'
            else:
                captions[number] = "Context"
        self._display(matches, captions, f"{len(shown)} lines shown")


class _SourceExample(_LogExample):
    def __init__(self):
        super().__init__("Example of line 42 in results and source", _PRINTER_LOG[:7], 39, selected=42)
        icon = QLabel()
        icon.setPixmap(menu_icon(FILE_PATH, enabled_color=C["ui_menu_text"]).pixmap(16, 16))
        self.controls.addWidget(icon)
        self.controls.addWidget(_label("printer.log", "sampleLabel"), 1)
        self.switch = _link_button()
        self.switch.setObjectName("sampleSource")
        self.switch.setCheckable(True)
        self.switch.toggled.connect(self._show_source)
        self.controls.addWidget(self.switch)
        self._show_source(False)

    def _show_source(self, source):
        self.switch.setText("Go to results" if source else "Show in source")
        shown, matches = (self.lines, set()) if source else self._analyze(1)
        captions = {number: "Selected" if number == 42 else "" for number in shown}
        self._display(matches, captions, "Line 42", title="Source" if source else "Results")


class _FilterExample(_LogExample):
    def __init__(self):
        super().__init__("Which printer errors count as matches?", (
            "ERROR: Scanner offline",
            "ERROR: Printer offline",
            "ERROR: Test printer offline",
            "Printer ready",
        ), 31)
        self.exclusive = VisibleCheckBox("Exclusive “Printer”")
        self.exclude = VisibleCheckBox("Exclude “Test”")
        self.controls.setSpacing(14)
        for box in (self.exclusive, self.exclude):
            box.setChecked(True)
            self.controls.addWidget(box)
        self.controls.addStretch()
        self.context = VisibleCheckBox("Show results with 1 line of context")
        self.layout().addWidget(self.context, 0, Qt.AlignmentFlag.AlignLeft)
        for box in (self.exclusive, self.exclude, self.context):
            box.setCursor(Qt.CursorShape.PointingHandCursor)
            box.toggled.connect(self._refresh)
        self._refresh()

    def _refresh(self):
        filters = []
        if self.exclusive.isChecked():
            filters.append(SearchPattern("printer", "Printer", exclusive=True))
        if self.exclude.isChecked():
            filters.append(SearchPattern("test", "Test", exclude=True))
        context = self.context.isChecked()
        shown, matches = self._analyze(1, *filters)
        captions = {}
        for number in (shown if context else self.lines):
            if number in matches:
                captions[number] = '<span class="matched">Counted</span>'
            elif context:
                captions[number] = "Context only"
            elif "ERROR:" not in self.lines[number]:
                captions[number] = "No “ERROR:”"
            elif "Test" in self.lines[number]:
                captions[number] = "Has “Test”"
            else:
                captions[number] = "No “Printer”"
        self._display(matches, captions, "Results · ERROR:" if context else "Search pattern · ERROR:")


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
    captions.setSpacing(6)
    captions.addWidget(_label("1 - 4,000 skipped", "caption"))
    scanned = _label('<span class="accent">4,001 - 5,000 checked</span>', "caption")
    scanned.setWordWrap(False)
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


class UserGuideDialog(TopicDialog):
    def __init__(self, parent):
        super().__init__(GUIDE_TITLE, parent, BOOK_PATH, topics_name="Guide topics",
                         picker_name="Choose a guide topic", style=_GUIDE_STYLE)
        self.resize(QSize(self.DEFAULT_WIDTH, 680).boundedTo(self.screen().availableSize()))

        reading = QFrame()
        reading.setObjectName("guideReading")
        reading.setMinimumWidth(290)
        layout = QVBoxLayout(reading)
        layout.setContentsMargins(15, 0, 21, 0)
        layout.setSpacing(0)
        for heading, articles in _article_groups():
            self.topics.add_heading(heading)
            for name, article in articles.items():
                self._add_topic(name, article)
        self.picker.setMaxVisibleItems(self.picker.count())
        layout.addWidget(self.pages, 1)
        self.related = _RelatedTopics()
        for button in self.related.buttons:
            button.clicked.connect(lambda checked, link=button: self._select_topic(link.text()))
        layout.addWidget(self.related)

        self.sidebar = self.topics
        self.sidebar.setFixedWidth(230)
        panes = QHBoxLayout()
        panes.setSpacing(0)
        panes.addWidget(self.sidebar)
        panes.addWidget(reading, 1)
        self.body_layout.addLayout(panes, 1)
        self._select_topic(self.picker.currentText())

    def _show_topic(self, current, previous):
        super()._show_topic(current, previous)
        page = self.pages.currentWidget()
        page.verticalScrollBar().setValue(0)
        self.related.set_topics(page.related)


def _article_groups() -> Iterator[tuple[str | None, dict[str, _Article]]]:
    yield "Getting started", {
        "Analyze a log": _Article(
            "Analyze your first log", ("Reading results", "Built-in patterns"),
            "Logreader is an application that was created in order to make log analysis faster, more practical "
            "and with easily readable results.",
            "With this guide, you can get started using it.",
            _section(
                "Open your first file",
                _steps(
                    "Click <b>Open file</b> and choose the file you want to check. You can also drag the file "
                    "into Logreader.",
                    "Under <b>Common patterns</b>, you’ll see a list of words. Some boxes are already checked. "
                    "Leave them as they are for now.",
                    "Click <b>Analyze</b>.",
                ),
            ),
            "Logreader will look for the selected words and show you where it found them. You can change "
            "which words it looks for at any time.",
        ),
        "Reading results": _Article(
            "Understand matches and counts", ("Results and source", "Context and layout"),
            "The number next to each word at the top of the results tells you how many times Logreader "
            "found it. Each time counts as one <b>match</b>.",
            _section(
                "Why are there two matches on one line?",
                "In this example, <b>Error:</b> and <b>Refused</b> were both checked. Logreader found both "
                "words on line 42 and highlighted them in red. Both matches describe the same problem.",
                _ExampleResults(),
                "Click <b>ERROR:</b> or <b>REFUSED</b> in the example to find that word on line 42.",
            ),
            _section(
                "Why are there lines without any red text?",
                "The lines above and below a match show what happened before and after it. Line 41 shows "
                "what the program tried to do. Line 43 tells you it will try again.",
            ),
            _section(
                "What does “No matches found” mean?",
                "Logreader couldn’t find any of the words you selected in the part of the file it checked. "
                "The program may have described the problem using other words.",
            ),
        ),
        "Results and source": _Article(
            "Navigate between results and the original file", ("Text search", "Bookmarks and notes"),
            _section(
                "Find the next match",
                "Click a word or its number at the top of the results. Logreader will take you to where it "
                "found that word. Use the arrows next to the search box to move between matches.",
                "To keep the numbers visible while you scroll, open <b>View</b> and select "
                "<b>Pin match summary</b>.",
            ),
            _section(
                "See a message in the original file",
                "If you need to see more of what happened before or after a message, you can open the "
                "original file at that line.",
                _steps(
                    "Right-click the line in the results and choose <b>Show in source</b>.",
                    "When you’re finished reading, click <b>Go to results</b> to return to where you were.",
                ),
                _SourceExample(),
            ),
            _section(
                "Go to a particular line",
                "Click <b>Go to source</b>, enter the line number and click <b>Go to line</b>.",
            ),
        ),
        "Text search": _Article(
            "Search for a word or phrase", ("Plain text", "Results and source"),
            "If you want to search for something in the results themselves, you can do so from the search bar.",
            _steps(
                "Press <b>Ctrl+F</b>.",
                "Enter the word or phrase.",
                "Press <b>Enter</b>.",
            ),
            "Use the arrows next to the search box to move between the places where the text appears.",
            _section(
                "Where does Logreader search?",
                "In the results, Logreader searches all the lines shown, including the lines before and after "
                "each match.",
                "To search beyond the results, click <b>Go to source</b> first. Logreader will search all "
                "the lines it has loaded from the original file.",
            ),
            _section(
                "Want to include this word in your results?",
                "Add it under <b>Text and Regex</b>, then click <b>Analyze</b>.",
            ),
        ),
    }
    yield "Search patterns", {
        "Built-in patterns": _Article(
            "Choose built-in patterns", ("Plain text", "Line filters"),
            "Logreader calls each item it can look for a <b>pattern</b>. Check the boxes next to the items "
            "you want to find, then click <b>Analyze</b>.",
            _section(
                "Common patterns",
                "A pattern can be a single word such as <b>Failed</b>, <b>Timeout</b> or <b>Denied</b>.",
                "Some words appear twice. For example, <b>Error:</b> looks for the word followed by a colon. "
                "<b>Error</b> looks for the word without a colon.",
                _comparison(
                    ("Error:", '<span class="sample"><span class="match">ERROR:</span> Printer offline</span>'),
                    ("Error", '<span class="sample">An <span class="match">error</span> occurred</span>'),
                ),
                "Select both to find both types of messages.",
            ),
            _section(
                "Advanced patterns",
                "Advanced patterns are more complex sets of rules that try to find matches with regular expressions.",
                "Choose a type of problem. For example, select <b>Connection failures</b> under <b>Network</b> "
                "to find different ways a program might describe a connection problem.",
                "Do note that for very large files, these complex regular expressions can take some time to "
                "resolve, and as such, selecting a lot of these advanced patterns at once could make analysis slower.",
            ),
            _section(
                "What does 9/22 mean?",
                "You’ve selected 9 of the 22 choices. Use the checkbox next to <b>Common patterns</b> or "
                "<b>Advanced patterns</b> to select or clear everything in that tab. Click a group heading "
                "to change only the choices in that group.",
                "<b>Analyze</b> uses your selections from all three pattern tabs.",
            ),
        ),
        "Plain text": _Article(
            "Add your own words and phrases", ("Regex and presets", "Line filters"),
            "You can add your own words and phrases, such as <code>Paper jam</code>.",
            _steps(
                "Open <b>Text and Regex</b>.",
                "Under <b>Plain text matches</b>, enter <code>Paper jam</code>.",
                "Click <b>Add</b> or press <b>Enter</b>. The phrase will appear in the list.",
                "Click <b>Analyze</b>.",
            ),
            "Logreader looks for <code>Paper jam</code> along with everything else you selected. Text still "
            "in the box won’t be included until you add it to the list.",
            _section(
                "Change something you’ve added",
                "Right-click an item in the list to see your choices.",
                _comparison(
                    ("Edit…", "Change what Logreader looks for."),
                    ("Rename…", "Give your search a different name."),
                    ("Disable", "Temporarily stop looking for this item."),
                    ("Enable", "Start looking for it again."),
                ),
            ),
            _section(
                "Do capital letters matter?",
                "Normally, <code>Printer</code>, <code>printer</code> and <code>PRINTER</code> all match. "
                "Right-click the item and turn on <b>Case sensitive</b> to match the capital letters exactly.",
            ),
        ),
        "Regex and presets": _Article(
            "Find text that changes", ("Line filters", "Plain text"),
            "Under Regex matches, you can enter your own regular expressions in order to capture matches.",
            "Open <b>Text and Regex</b> and look under <b>Regex matches</b>.",
            _section(
                "Use a ready-made expression",
                "Click <b>Add preset</b> and choose what you want to find. For example, choose "
                "<b>Email addresses</b> to find email addresses without entering each one yourself.",
                "Click <b>Analyze</b> to see the results.",
            ),
            _section(
                "Create your own expression",
                "Regular expressions can easily be created by prompting an LLM and checked online with tools "
                "like regex101 if you want to verify what is captured.",
                "For creating your own, suppose your file contains Order 42 and Order 875.",
                _comparison(
                    ("Plain text matches", "<code>Order 42</code> finds the first example."),
                    ("Regex matches", "<code>Order [0-9]+</code> finds both examples."),
                ),
                "The <code>[0-9]+</code> part stands for one or more digits after the space.",
                _steps(
                    "Under <b>Regex matches</b>, enter <code>Order [0-9]+</code>.",
                    "Click <b>Add</b>, then click <b>Analyze</b>.",
                ),
            ),
        ),
        "Line filters": _Article(
            "Require or exclude text on a line", ("Context and layout", "Plain text"),
            "Imagine you’re looking for printer errors. You want to ignore other equipment and messages "
            "from a test printer.",
            _section(
                "Only count matches on lines that mention the printer",
                _steps(
                    "Under <b>Common patterns</b>, make sure <b>Error:</b> is checked.",
                    "Open <b>Text and Regex</b>. Under <b>Plain text matches</b>, enter <code>Printer</code> "
                    "and click <b>Add</b>.",
                    "Right-click <code>Printer</code> in the list and choose <b>Exclusive</b>.",
                ),
            ),
            _section(
                "Skip messages from the test printer",
                _steps(
                    "In the same box, enter <code>Test</code> and click <b>Add</b>.",
                    "Right-click <code>Test</code> in the list and choose <b>Exclude</b>.",
                    "Click <b>Analyze</b>.",
                ),
                _FilterExample(),
            ),
            _section(
                "What do the three choices mean?",
                _comparison(
                    ("Normal", "Count each match for this text."),
                    ('<span class="exclusive">Exclusive</span>', "Only count matches on lines containing this text."),
                    ('<span class="excluded">Exclude</span>', "Skip all matches on lines containing this text."),
                ),
                "<b>Exclusive</b> and <b>Exclude</b> affect all three pattern tabs. They don’t add matches "
                "of their own. If you set several items to <b>Exclusive</b>, a line only needs to contain "
                "one of them.",
            ),
            _section(
                "Why can I still see a line I asked Logreader to skip?",
                "If a line is close to another match, Logreader shows it in white color to help you read the "
                "surrounding messages, but counts no matches on that line.",
            ),
        ),
    }
    yield "Analysis options", {
        "Context and layout": _Article(
            "Adjust how results are displayed", ("Scan limit", "Results and source"),
            "Click <b>Options</b> to change how Logreader displays your results.",
            _section(
                "Show the lines before and after a match (context)",
                "Under <b>Context around matches</b>, you can change how many lines you want to see on "
                "either side of a match.",
                "For example, enter <b>2</b> to see up to two lines before the match and two lines after it. "
                "Nearby matches can share the same lines.",
                "Enter <b>0</b> to see only the lines containing matches.",
                _ContextExample(),
            ),
            _section(
                "Change the order of the results",
                "Leave <b>Combined view</b> checked to see all matches (results) appear in the same order as "
                "in the original file.",
                "Uncheck it to see all the matches for each pattern together.",
            ),
            _section(
                "Add space between results",
                "Turn on <b>Line spacing</b> to add a small gap between separate groups of lines.",
            ),
            "Click <b>Analyze</b> after changing your options.",
        ),
        "Scan limit": _Article(
            "Choose how many lines to scan", ("Context and layout", "Analyze all tabs"),
            "Some log files can be quite large, containing millions of lines. You may only be interested in "
            "what happened towards the end of the file.",
            "Open <b>Options</b> and use <b>Max lines scanned</b> to choose how many lines Logreader should "
            "check. When Logreader analyzes files, it uses this option to determine how many lines are read "
            "from the end of the file.",
            _section(
                "Which lines will Logreader check?",
                "If your file contains 5,000 lines and you enter 1,000, Logreader will skip the first 4,000 "
                "lines and check lines 4,001 through 5,000.",
                _scan_range(),
            ),
            _section(
                "Check the entire file",
                "Enter a number at least as large as the number of lines in the file.",
            ),
            "Click <b>Analyze</b> to apply the change. At the bottom of the window, you can see how many "
            "lines Logreader checked.",
        ),
        "Analyze all tabs": _Article(
            "Analyze multiple files at once", ("Profiles and defaults", "Scan limit"),
            "You can open several files at once. Each file gets its own tab showing its name. Click a tab "
            "to switch to that file.",
            "Click <b>Analyze</b> to check the current file. To check all open files at the same time, click "
            "the arrow next to <b>Analyze</b> and choose an option from the <b>Analyze ALL tabs using:</b> menu.",
            _section(
                "This tab's filters",
                "Choose this to look for the same things in every file. For example, you might want to find "
                "<code>Paper jam</code> in five different files.",
                "Logreader uses the patterns and rules from the current tab for this check only. Each file "
                "keeps its own settings for how many lines to check and how to display the results.",
                "Your selections in the other tabs stay the same.",
            ),
            _section(
                "Each tab's filters",
                "Choose this to look for different things in different files. For example, you might look "
                "for printer problems in one file and connection problems in another.",
                "Logreader checks each file using its own patterns and options.",
            ),
            _section(
                "See the results",
                "Each tab will contain the results for its own analysis, so you will need to toggle between "
                "the tabs to see their results.",
            ),
        ),
    }
    yield "Saving and sharing", {
        "Bookmarks and notes": _Article(
            "Bookmark a line and add a note", ("Sessions", "Troubleshooting"),
            "A bookmark helps you return to a line. Adding a note can help you remember why it matters.",
            _section(
                "Add a bookmark",
                _steps(
                    "Right-click a line in the results or the original file.",
                    "Choose <b>Add bookmark</b>.",
                    "Give the bookmark a name and click <b>Add</b>.",
                ),
                "Click a bookmark to go back. <b>Reorder</b> sorts bookmarks by line number.",
            ),
            _section(
                "Add a note",
                _steps(
                    "Right-click the bookmark and choose <b>Add note</b>.",
                    "Write your note and click <b>Save</b>.",
                ),
                "Right-click the bookmark and choose <b>Open note</b> to read or change it later.",
                "To keep your bookmarks and notes, choose <b>Save session…</b> from the <b>File</b> menu "
                "before closing Logreader.",
            ),
            _section(
                "Why does my bookmark only work in the original file?",
                "A bookmark made in the original file stays there. Right-click it and select "
                "<b>Convert when shown in results</b> to use it in the results when the line appears there.",
                "A <b>(c)</b> before the name means the line used to be in your results. You can now visit "
                "it only in the original file.",
            ),
        ),
        "Sessions": _Article(
            "Save and reopen a session", ("Export results", "Bookmarks and notes"),
            "If you want to close Logreader and continue another day, save a <b>session</b>.",
            "A session remembers your open files, patterns, options, bookmarks and notes. It also keeps "
            "anything from <b>Text and Regex</b>.",
            _section(
                "Save a session",
                _steps(
                    "Choose <b>Save session…</b> from the <b>File</b> menu.",
                    "Enter a name and click <b>Save</b>.",
                ),
                "<b>Keep your original log files.</b> A session saves their locations. It doesn’t include "
                "copies of the files or the results.",
            ),
            _section(
                "Continue where you left off",
                "Opening a session replaces the tabs you have open. If you want to keep your current work, "
                "choose <b>Save current session</b> when asked.",
                _steps(
                    "Choose <b>Open session…</b> from the <b>File</b> menu.",
                    "Select the session, check the list of files and click <b>Open</b>.",
                    "Click <b>Analyze</b> to see your results again.",
                ),
            ),
            _section(
                "Open your previous work automatically",
                "Under <b>Settings</b>, turn on <b>Reopen previous session on startup</b>.",
                "Turn on <b>Analyze files when opened</b> if you also want Logreader to check files "
                "automatically when they open.",
            ),
        ),
        "Export results": _Article(
            "Save results as a text file", ("Sessions", "Analyze all tabs"),
            "You can save your results as a text file that others can open without Logreader.",
            _steps(
                "Select the tab containing the results you want to save.",
                "Choose <b>Export results…</b> from the <b>File</b> menu.",
                "Choose where to save the file and click <b>Save</b>.",
            ),
            "The saved file contains all the results from that tab, including the original line numbers "
            "and the surrounding lines. A <code>&gt;</code> marks each line containing a match.",
            _section(
                "Share just a few lines",
                "Select the lines with your mouse and press <b>Ctrl+C</b> to copy them.",
            ),
        ),
        "Profiles and defaults": _Article(
            "Reuse patterns and settings", ("Analyze all tabs", "Sessions"),
            "If you often look for the same things, you can save your choices as a <b>profile</b>. "
            "It remembers what to look for and how to display the results. You can use it with different files.",
            _section(
                "Save your own profile",
                _steps(
                    "Choose the patterns and options you want to keep.",
                    "Choose <b>Save as new profile…</b> from the <b>Profiles</b> menu.",
                    "Give it a name and click <b>Save</b>.",
                ),
            ),
            _section(
                "Use a saved profile",
                "Choosing a profile replaces the patterns and options in the current tab.",
                "Open <b>Profiles</b>, choose <b>Saved profiles</b> and select the name you saved. "
                "Click <b>Analyze</b> to see the results.",
            ),
            _section(
                "Use a profile that comes with Logreader",
                "Open <b>Profiles</b> and choose <b>Presets</b>. For example, choose <b>HTTP errors</b> "
                "to look for website errors such as <code>404</code> or <code>500</code>. Click <b>Analyze</b>.",
            ),
            _section(
                "Change a saved profile",
                "If you see <b>(modified)</b> next to the name, your settings have changed since you saved "
                "the profile. Choose <b>Save changes…</b> to update it or <b>Save as new profile…</b> to "
                "keep both versions.",
            ),
            _section(
                "Use these settings whenever you open a new file",
                _steps(
                    "Open <b>Settings</b> and choose <b>Patterns and options</b>.",
                    "Click <b>Use settings from current tab</b>.",
                ),
                "New files will start with these choices. Do the same under <b>Zoom and line wrapping</b> "
                "to keep your preferred text size and line wrapping.",
            ),
        ),
    }
    yield None, {
        "Troubleshooting": _Article(
            "Troubleshooting", ("Line filters", "Scan limit"),
            _section(
                "Missing matches",
                "Check the following, then click <b>Analyze</b> again.",
                _steps(
                    "Check that the word you want is selected under <b>Common patterns</b>. If you entered "
                    "your own text, make sure you clicked <b>Add</b>.",
                    "In <b>Text and Regex</b>, right-click your search. Choose <b>Enable</b> if it’s disabled. "
                    "Check whether <b>Case sensitive</b> requires the capital letters to match.",
                    "Check whether an item set to <b>Exclusive</b> or <b>Exclude</b> is causing Logreader to "
                    "skip the line.",
                ),
                "Logreader needs at least one checked item under <b>Common patterns</b> or "
                "<b>Advanced patterns</b>, or a search set to <b>Normal</b> in <b>Text and Regex</b>.",
            ),
            _section(
                "Hidden patterns and options",
                "Open <b>View</b> and select <b>Show patterns and options</b>.",
            ),
            _section(
                "Missing lines",
                "Look at the bottom of the window to see how many lines Logreader checked. If it only checked "
                "part of the file, open <b>Options</b>, increase <b>Max lines scanned</b> and click <b>Analyze</b>.",
            ),
            _section(
                "File changed on disk",
                "Move your mouse over the file’s tab to see where the file is and whether it has changed.",
                "Press <b>F5</b> or choose <b>Reload file</b> under <b>File</b> to read the latest version. "
                "If Logreader can’t open the file again, you may still see the previous contents.",
            ),
            _section(
                "Missing session files",
                "If the file is available again in its original location, click <b>Retry</b>. If the file "
                "has moved, click <b>Replace file…</b> and select it in its new location.",
            ),
            _section(
                "Unresolved bookmarks",
                "Logreader can’t confirm that the bookmarked line is still the same. The file may have changed, "
                "or the line may be in a part of the file that Logreader hasn’t loaded.",
                "Check that you opened the correct file and that <b>Max lines scanned</b> includes the "
                "bookmarked line. You can still open and read the note attached to the bookmark.",
            ),
        ),
    }
