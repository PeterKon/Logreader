import sys
from html import escape
from importlib.metadata import PackageNotFoundError, files
from pathlib import Path

from PySide6.QtCore import QMimeData, QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from .app_icon import about_menu_icon, application_icon
from .menu_icons import FOLDER_PATH, menu_icon
from .theme import THEME_COLORS as C
from .topic_dialog import TopicDialog

ABOUT_TITLE = "About Logreader"
NOTICES = "THIRD-PARTY-NOTICES.txt"
_OVERVIEW_SIZE = QSize(708, 344)
_DOCUMENT_HEIGHT = 780

_ABOUT_STYLE = f"""
    QFrame#aboutSidebar {{ border: none; border-right: 1px solid {C['ui_border']}; }}
    QStackedWidget#aboutPages {{ background: {C['ui_canvas']}; border-bottom-right-radius: 7px; }}
    QScrollArea, QWidget#overview {{ background: transparent; border: none; }}
    QLabel {{ color: {C['ui_menu_text']}; font-size: 14px; }}
    QLabel#aboutProduct {{ color: {C['ui_text']}; font-size: 24px; font-weight: 600; }}
    QLabel#aboutVersion {{ color: {C['ui_muted']}; }}
    QLabel#heading {{ color: {C['ui_text']}; font-weight: 600; }}
    QFrame#rule {{ background: {C['ui_border']}; }}
    QLabel#documentTitle {{
        color: {C['ui_text']}; font-size: 17px; font-weight: 600;
        margin-right: 14px; padding: 13px 0; border-bottom: 1px solid {C['ui_border']};
    }}
    QTextEdit {{
        color: {C['ui_menu_text']}; background: transparent; font-size: 14px;
        border: none; padding: 0; selection-background-color: {C['selection']};
        selection-color: {C['ui_text']};
    }}
    QPushButton#licensesLink {{
        color: {C['ui_accent']}; background: transparent; font-size: 13px;
        border: none; border-top: 1px solid {C['ui_border']}; border-radius: 0;
        margin: 0 7px; padding: 0; text-align: left; min-height: 49px; max-height: 49px;
    }}
    QPushButton#licensesLink:hover, QPushButton#licensesLink:focus {{ text-decoration: underline; }}
"""


def _legal_paths() -> tuple[Path, Path]:
    if getattr(sys, "frozen", False):
        release = Path(sys.executable).parent
        if (release / NOTICES).is_file():
            return release / "LICENSE", release / NOTICES
        bundle = Path(sys._MEIPASS)
        return bundle / "licenses/Logreader/LICENSE", bundle / NOTICES

    root = Path(__file__).resolve().parents[3]
    notice_path = Path("packaging/windows-x64") / NOTICES
    if not (root / notice_path).is_file():
        # A wheel's license files preserve their source paths under .dist-info/licenses.
        try:
            for entry in files("logreader-py") or ():
                if entry.parts[1:] == ("licenses", "LICENSE"):
                    root = Path(entry.locate()).parent
                    break
        except PackageNotFoundError:
            pass
    return root / "LICENSE", root / notice_path


class _DocumentReader(QTextEdit):
    def __init__(self, title: str, path: Path):
        super().__init__()
        self.setAccessibleName(title)
        self.setReadOnly(True)
        self.document().setDocumentMargin(0)
        self.source = None
        try:
            self.source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            self.setPlainText(f"Could not read {path.name} from this installation.")
            return

        # Reflow the hard-wrapped release files, keeping their headings and paragraphs.
        text = self.source.strip().removeprefix(title.upper() + "\n").lstrip()
        self.document().setDefaultStyleSheet(f"""
            p {{ margin: 0 10px 12px 0; line-height: 110%; }}
            .intro {{ color: {C['ui_pattern_heading']}; font-size: 13px; }}
            .heading {{ color: {C['ui_text']}; font-weight: 600; margin-top: 16px; margin-bottom: 4px; }}
        """)
        blocks = []
        for paragraph in text.split("\n\n"):
            lines = paragraph.strip().splitlines()
            if not lines:
                continue
            if len(lines) > 1 and set(lines[1]) == {"-"}:
                blocks.append(f'<p class="heading">{escape(lines[0])}</p>')
                lines = lines[2:]
            elif len(lines) == 1 and (paragraph.startswith("    ") or lines[0].partition(".")[0].isdigit()):
                blocks.append(f'<p class="heading">{escape(lines[0])}</p>')
                continue
            style = "intro" if not blocks else "body"
            separator = "<br>" if paragraph.startswith("Reference:") else " "
            blocks.append(f'<p class="{style}">{separator.join(map(escape, lines))}</p>')
        self.setHtml("".join(blocks))

    def createMimeDataFromSelection(self):  # noqa: N802
        cursor = self.textCursor()
        if (self.source and cursor.selectionStart() == 0
                and cursor.selectionEnd() == self.document().characterCount() - 1):
            data = QMimeData()
            data.setText(self.source)
            return data
        return super().createMimeDataFromSelection()


class AboutDialog(TopicDialog):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(ABOUT_TITLE, parent, about_menu_icon(), topics_name="About sections",
                         picker_name="Choose a section", style=_ABOUT_STYLE)
        self.sidebar = QFrame()
        self.sidebar.setObjectName("aboutSidebar")
        self.sidebar.setFixedWidth(188)
        navigation = QVBoxLayout(self.sidebar)
        navigation.setContentsMargins(10, 0, 10, 0)
        navigation.setSpacing(0)
        navigation.addWidget(self.topics, 1)

        self.pages.setObjectName("aboutPages")
        panes = QHBoxLayout()
        panes.setSpacing(0)
        panes.addWidget(self.sidebar)
        panes.addWidget(self.pages, 1)
        self.body_layout.addLayout(panes, 1)

        license_path, notices_path = _legal_paths()
        self.topics.add_heading("Application")
        self._add_topic("Overview", self._overview())
        self.topics.add_heading("Documents")
        self._add_topic("License", self._document("GNU General Public License", license_path))
        notices = self._document("Windows release notices", notices_path)
        self._add_topic("Third-party notices", notices)

        licenses = notices_path.parent / "licenses"
        self.compact_link = None
        if licenses.is_dir():
            navigation.addWidget(self._folder_link(licenses))
            self.compact_link = self._folder_link(licenses)
            notices.layout().addWidget(self.compact_link)

        self.pages.currentChanged.connect(self._resize_for_section)
        self.topics.itemClicked.connect(self._section_clicked)
        self.picker.activated.connect(self._resize_for_section)
        self._select_topic("Overview")
        self._resize_for_section()

    def show_and_activate(self) -> None:
        if not self.isVisible():
            self._select_topic("Overview")
            parent = self.parentWidget()
            frame = parent.frameGeometry()
            bounds = parent.screen().availableGeometry()
            x = frame.left() + (frame.width() - _OVERVIEW_SIZE.width()) // 2
            y = frame.top() + frame.height() // 3 - _OVERVIEW_SIZE.height() // 2
            # Leave room for either document to expand downwards.
            self.move(x, max(bounds.top(), min(y, bounds.bottom() + 1 - _DOCUMENT_HEIGHT)))
        super().show_and_activate()
        self._resize_for_section()

    def _section_clicked(self, item) -> None:
        if item is self.topics.currentItem():
            self._resize_for_section()

    def _resize_for_section(self) -> None:
        height = _OVERVIEW_SIZE.height() if self.pages.currentIndex() == 0 else _DOCUMENT_HEIGHT
        bounds = self.screen().availableGeometry()
        self.resize(QSize(_OVERVIEW_SIZE.width(), height).boundedTo(bounds.size()))
        if self.isVisible():
            x = min(self.x(), bounds.right() + 1 - self.width())
            y = min(self.y(), bounds.bottom() + 1 - self.height())
            self.move(max(x, bounds.left()), max(y, bounds.top()))

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if self.compact_link is not None:
            self.compact_link.setVisible(self.sidebar.isHidden())

    @staticmethod
    def _folder_link(path: Path) -> QPushButton:
        icon = menu_icon(FOLDER_PATH, enabled_color=C["ui_accent"], stroke_width=1.25)
        button = QPushButton(icon, "Open licenses folder")
        button.setObjectName("licensesLink")
        button.setAutoDefault(False)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))))
        return button

    @staticmethod
    def _overview() -> QScrollArea:
        page = QScrollArea()
        page.setWidgetResizable(True)
        page.setAccessibleName("Overview")
        contents = QWidget()
        contents.setObjectName("overview")
        layout = QVBoxLayout(contents)
        layout.setContentsMargins(20, 20, 21, 20)
        layout.setSpacing(0)

        identity = QHBoxLayout()
        identity.setSpacing(16)
        identity.addStretch()
        logo = QLabel()
        logo.setPixmap(application_icon().pixmap(QSize(82, 82), 2))
        identity.addWidget(logo)
        product = QVBoxLayout()
        product.setSpacing(2)
        product.addStretch()
        name = QLabel("Logreader")
        name.setObjectName("aboutProduct")
        product.addWidget(name)
        version = QLabel(f"Version {__version__}")
        version.setObjectName("aboutVersion")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        version.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        product.addWidget(version)
        product.addStretch()
        identity.addLayout(product)
        identity.addStretch()
        layout.addLayout(identity)
        layout.addSpacing(14)
        rule = QFrame()
        rule.setObjectName("rule")
        rule.setFixedHeight(1)
        layout.addWidget(rule)

        for title, text in (
            ("License", "You may modify and redistribute Logreader under the "
                        "GNU General Public License version 3 only."),
            ("Warranty", "Logreader comes without warranty to the extent permitted by law."),
        ):
            layout.addSpacing(18)
            heading = QLabel(title)
            heading.setObjectName("heading")
            layout.addWidget(heading)
            layout.addSpacing(4)
            label = QLabel(text)
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(label)
        layout.addStretch()
        page.setWidget(contents)
        return page

    @staticmethod
    def _document(title: str, path: Path) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(19, 0, 5, 12)
        layout.setSpacing(10)
        label = QLabel(title)
        label.setObjectName("documentTitle")
        label.setIndent(0)
        label.setWordWrap(True)
        layout.addWidget(label)

        layout.addWidget(_DocumentReader(title, path))
        return page
