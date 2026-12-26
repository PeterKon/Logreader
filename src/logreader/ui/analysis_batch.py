"""All-tabs commands and progress for one group of file scans."""

from dataclasses import dataclass, field

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QPushButton, QSizePolicy

from ..document_session import AnalysisPhase, LoadPhase
from .document_page import DocumentPage
from .menu_icons import DOWN_PATH, FILTER_PATH, TAB_FILTERS_PATH, TABS_PATH, menu_icon
from .theme import THEME_COLORS, configure_action_button
from .title_bar import TITLE_MENU_STYLE_SHEET, TitleMenu


class AnalyzeMenuButton(QPushButton):
    requested = Signal(bool)

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("analyzeMenuButton")
        self.setAccessibleName("Analyze all tabs")
        self.setFixedWidth(26)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        self.setIcon(menu_icon(DOWN_PATH, enabled_color=THEME_COLORS["ui_accent"]))
        configure_action_button(self)
        self.setEnabled(False)
        self.hide()

        self.popup_menu = TitleMenu(self)
        self.popup_menu.setObjectName("analyzeAllMenu")
        self.popup_menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.popup_menu.setStyleSheet(TITLE_MENU_STYLE_SHEET + f"""
            QMenu {{
                background: {THEME_COLORS['ui_surface']};
                border: 1px solid {THEME_COLORS['ui_border_strong']};
                border-radius: 6px; min-height: 92px; font-size: 13px;
            }}
            QMenu::item {{
                min-width: 158px; margin: 0 3px; padding: 6px 11px 7px; border-radius: 4px;
            }}
            QMenu::item:disabled {{
                background: {THEME_COLORS['ui_caption']}; color: {THEME_COLORS['ui_text']};
                margin: 0 0 2px; padding: 5px 0 5px 14px;
                border-bottom: 1px solid {THEME_COLORS['ui_border']};
                border-radius: 0; border-top-left-radius: 5px; border-top-right-radius: 5px;
            }}
            QMenu::icon {{ left: 7px; }}
            QMenu::icon:disabled {{ left: 10px; }}
        """)
        heading = self.popup_menu.addAction(
            menu_icon(TABS_PATH, disabled_color=THEME_COLORS["ui_text"], stroke_width=1.1),
            "Analyze ALL tabs using:",
        )
        heading.setEnabled(False)
        font = heading.font()
        font.setWeight(QFont.Weight.DemiBold)
        heading.setFont(font)
        for text, icon, shared in (
            ("This tab's filters", FILTER_PATH, True),
            ("Each tab's filters", TAB_FILTERS_PATH, False),
        ):
            action = self.popup_menu.addAction(
                menu_icon(icon, enabled_color=THEME_COLORS["ui_accent"], stroke_width=1.1), text,
            )
            action.triggered.connect(lambda _checked=False, shared=shared: self.requested.emit(shared))
        self.clicked.connect(self._show_menu)
        self.popup_menu.aboutToHide.connect(lambda: self.setDown(False))

    def _show_menu(self) -> None:
        self.setDown(True)
        point = QPoint(self.width() - self.popup_menu.sizeHint().width(), self.height() + 3)
        self.popup_menu.popup(self.mapToGlobal(point))


@dataclass
class AnalysisBatch:
    pages: list[DocumentPage]
    skipped: dict[DocumentPage, str] = field(default_factory=dict)

    @property
    def pending(self) -> list[DocumentPage]:
        # A hidden tab may stay in RENDERING until selected. Its count is ready.
        return [page for page in self.pages if page not in self.skipped and (
            page.session.load_phase is LoadPhase.LOADING or page.session.phase is AnalysisPhase.ANALYZING
        )]

    def status(self) -> str:
        if pending := self.pending:
            active = next((page for page in pending if page.session.phase is AnalysisPhase.ANALYZING
                           and not page.analysis_queued), pending[0])
            total = len(self.pages)
            return f"Analyzing {total - len(pending) + 1} of {total} files · {active.session.path.name}"
        counts = [page.match_count for page in self.pages
                  if page not in self.skipped and page.match_count is not None]
        total = sum(counts)
        files = "1 file" if len(counts) == 1 else f"{len(counts)} files"
        hits = "1 match" if total == 1 else f"{total:,} matches"
        message = f"{files} analyzed · {sum(n > 0 for n in counts)} with matches · {hits}"
        failed = len(self.pages) - len(counts)
        return f"{message} · {failed} failed" if failed else message
