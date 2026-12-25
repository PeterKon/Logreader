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
    QListWidget#guideTopics::item {{ height: 28px; padding: 0 6px 0 14px; border-radius: 5px; }}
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


def _rule_examples():
    frame = QFrame()
    frame.setObjectName("example")
    frame.setAccessibleName("Which printer errors count as matches?")
    grid = QGridLayout(frame)
    grid.setContentsMargins(12, 10, 12, 10)
    grid.setSpacing(6)
    grid.setColumnStretch(0, 3)
    grid.setColumnStretch(1, 2)
    for i, (line, result) in enumerate((
        ('<span class="match">ERROR:</span> Printer offline', '<span class="matched">Counted</span>'),
        ("ERROR: Scanner offline", "Skipped (no “Printer”)"),
        ("ERROR: Test printer offline", "Skipped (has “Test”)"),
    )):
        grid.addWidget(_label(line, "log"), i, 0)
        caption = _label(result, "caption")
        caption.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        grid.addWidget(caption, i, 1)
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
        item.setSizeHint(QSize(0, 30))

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
        self.resize(QSize(self.DEFAULT_WIDTH, 680).boundedTo(self.screen().availableSize()))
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
        compact = self.width() <= 530
        move_focus = self.topics.hasFocus() if compact else self.picker.hasFocus()
        left = self.splitter.widget(0)
        if not compact:
            left.setMinimumWidth(max(230, round(self.width() * .26)))
            left.setMaximumWidth(round(self.width() * .48))
        left.setVisible(not compact)
        self.picker_row.setVisible(compact)
        if move_focus:
            (self.picker if compact else self.topics).setFocus()


def _article_groups() -> Iterator[tuple[str | None, dict[str, _Article]]]:
    yield "Getting started", {
        "Find errors in a file": _Article(
            "Find errors in a file", ("Understand the results", "Words and error types"),
            "A log file contains messages that a program writes while it runs. These messages can help you "
            "understand what happened when something went wrong.",
            "Logreader helps you find these messages without having to read the entire file yourself.",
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
        "Understand the results": _Article(
            "Understand the results", ("Explore the results", "Lines around a match"),
            "The number next to each word at the top of the results tells you how many times Logreader "
            "found it. Each time counts as one <b>match</b>.",
            _section(
                "Why are there two matches on one line?",
                "In this example, <b>Error:</b> and <b>Refused</b> are both checked. Logreader found both "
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
        "Explore the results": _Article(
            "Find your way around the results", ("Find a word or phrase", "Bookmarks and notes"),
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
            ),
            _section(
                "Go to a particular line",
                "Click <b>Go to source</b>, enter the line number and click <b>Go to line</b>.",
            ),
        ),
        "Find a word or phrase": _Article(
            "Search for a word or phrase", ("Add your own words", "Explore the results"),
            "If you already know what you’re looking for, you can search for it directly.",
            _steps(
                "Press <b>Ctrl+F</b>.",
                "Enter the word or phrase.",
                "Press <b>Enter</b>.",
            ),
            "Use the arrows next to the search box to move between the places where the text appears.",
            _section(
                "Where does Logreader search?",
                "In the results, Logreader searches the lines shown there, including the lines before and "
                "after each match.",
                "To search beyond the results, click <b>Go to source</b> first. Logreader will search all "
                "the lines it has loaded from the original file.",
                "Logreader remembers your search separately in each view.",
            ),
            _section(
                "Want to include this word in your results?",
                "Add it under <b>Text and Regex</b>, then click <b>Analyze</b>.",
            ),
        ),
    }
    yield "Choose what to look for", {
        "Words and error types": _Article(
            "Choose words and types of problems", ("Add your own words", "Ignore messages"),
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
                "Choose a type of problem. For example, select <b>Connection failures</b> under <b>Network</b> "
                "to find different ways a program might describe a connection problem.",
            ),
            _section(
                "What does 9/22 mean?",
                "You’ve selected 9 of the 22 choices. Use the checkbox next to <b>Common patterns</b> or "
                "<b>Advanced patterns</b> to select or clear everything in that tab. Click a group heading "
                "to change only the choices in that group.",
                "<b>Analyze</b> uses your selections from all three pattern tabs.",
            ),
        ),
        "Add your own words": _Article(
            "Add your own words", ("Find text that changes", "Ignore messages"),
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
        "Find text that changes": _Article(
            "Find text that changes", ("Ignore messages", "Add your own words"),
            "Sometimes part of a message changes each time. For example, you might want to find order "
            "numbers without knowing the numbers in advance.",
            "Open <b>Text and Regex</b> and look under <b>Regex matches</b>.",
            _section(
                "Use a ready-made search",
                "Click <b>Add preset</b> and choose what you want to find. For example, choose "
                "<b>Email addresses</b> to find email addresses without entering each one yourself.",
                "Click <b>Analyze</b> to see the results.",
            ),
            _section(
                "Create your own search",
                "Suppose your file contains <code>Order 42</code> and <code>Order 875</code>.",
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
        "Ignore messages": _Article(
            "Ignore messages you’re not interested in", ("Lines around a match", "Add your own words"),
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
                _rule_examples(),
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
                "The line may be close to another match. Logreader shows it to help you read the surrounding "
                "messages, but counts no matches on that line.",
            ),
        ),
    }
    yield "Change how much you see", {
        "Lines around a match": _Article(
            "Show more or fewer lines", ("How much to check", "Explore the results"),
            "Click <b>Options</b> to change how Logreader displays your results.",
            _section(
                "Show the lines before and after a match",
                "Under <b>Context around matches</b>, enter how many lines you want to see on either side "
                "of a match.",
                "For example, enter <b>2</b> to see up to two lines before the match and two lines after it. "
                "Nearby matches can share the same lines.",
                "Enter <b>0</b> to see only the lines containing matches.",
            ),
            _section(
                "Change the order of the results",
                "Leave <b>Combined view</b> checked to see messages in the same order as in the original file.",
                "Uncheck it to see all the matches for each pattern together.",
            ),
            _section(
                "Add space between results",
                "Turn on <b>Line spacing</b> to add a small gap between separate groups of lines.",
            ),
            "Click <b>Analyze</b> after changing your options.",
        ),
        "How much to check": _Article(
            "Choose how much of the file to check", ("Lines around a match", "Check all open files"),
            "Some log files contain millions of lines. You may only be interested in what happened towards "
            "the end of the file.",
            "Open <b>Options</b> and use <b>Max lines scanned</b> to choose how many lines Logreader should "
            "check. It takes these lines from the end of the file.",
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
    }
    yield "Work with several files", {
        "Check all open files": _Article(
            "Check several files at once", ("Reuse your settings", "How much to check"),
            "You can open several files at once. Each file gets its own tab showing its name. Click a tab "
            "to switch to that file.",
            "Clicking <b>Analyze</b> checks the file you’re looking at. To check all your open files, click "
            "the arrow next to <b>Analyze</b>. You’ll see two choices under <b>Analyze all tabs</b>.",
            _section(
                "Use this tab's filters",
                "Choose this to look for the same things in every file. For example, you might want to find "
                "<code>Paper jam</code> in five different files.",
                "Logreader uses the words and rules from the current tab for this check only. Each file "
                "keeps its own settings for how many lines to check and how to display the results.",
                "Your selections in the other tabs stay the same.",
            ),
            _section(
                "Use each tab's filters",
                "Choose this to look for different things in different files. For example, you might look "
                "for printer problems in one file and connection problems in another.",
                "Logreader checks each file using its own selections and options.",
            ),
            _section(
                "See the results",
                "The bottom of the window shows how many files Logreader checked, how many had matches and "
                "how many matches it found in total. Click a file’s tab to read its results.",
            ),
        ),
    }
    yield "Keep and share your work", {
        "Bookmarks and notes": _Article(
            "Mark a line and add a note", ("Save your work", "If something goes wrong"),
            "A bookmark helps you return to a line. Add a note to remember why it matters.",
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
        "Save your work": _Article(
            "Save your work for later", ("Save or share results", "Bookmarks and notes"),
            "If you want to close Logreader and continue another day, save a <b>session</b>.",
            "A session remembers your open files, patterns, options, bookmarks and notes. It also keeps "
            "text you typed in <b>Text and Regex</b> but haven’t added yet.",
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
        "Save or share results": _Article(
            "Save or share your results", ("Save your work", "Check all open files"),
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
        "Reuse your settings": _Article(
            "Use the same settings again", ("Check all open files", "Save your work"),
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
        "If something goes wrong": _Article(
            "If something goes wrong", ("Ignore messages", "How much to check"),
            _section(
                "I can’t find the message I’m looking for",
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
                "I can’t see the patterns or options",
                "Open <b>View</b> and select <b>Show patterns and options</b>.",
            ),
            _section(
                "The beginning of my file is missing",
                "Look at the bottom of the window to see how many lines Logreader checked. If it only checked "
                "part of the file, open <b>Options</b>, increase <b>Max lines scanned</b> and click <b>Analyze</b>.",
            ),
            _section(
                "My file has changed since I opened it",
                "Move your mouse over the file’s tab to see where the file is and whether it has changed.",
                "Press <b>F5</b> or choose <b>Reload file</b> under <b>File</b> to read the latest version. "
                "If Logreader can’t open the file again, you may still see the previous contents.",
            ),
            _section(
                "My saved session can’t find a file",
                "If the file is available again in its original location, click <b>Retry</b>. If the file "
                "has moved, click <b>Replace file…</b> and select it in its new location.",
            ),
            _section(
                "My bookmark says “Unresolved”",
                "Logreader can’t confirm that the bookmarked line is still the same. The file may have changed, "
                "or the line may be in a part of the file that Logreader hasn’t loaded.",
                "Check that you opened the correct file and that <b>Max lines scanned</b> includes the "
                "bookmarked line. You can still open and read the note attached to the bookmark.",
            ),
        ),
    }
