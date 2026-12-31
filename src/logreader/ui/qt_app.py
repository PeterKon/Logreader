"""Minimal PySide6 desktop frontend for Logreader."""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from time import time_ns

from PySide6.QtCore import (
    QEvent,
    QObject,
    QPointF,
    QProcess,
    QSignalBlocker,
    QSize,
    Qt,
    QThreadPool,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QActionGroup,
    QColor,
    QDesktopServices,
    QKeySequence,
    QPainter,
    QPalette,
    QPen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFileDialog,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QMenu,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QStyle,
    QStyleOptionTab,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from ..appearance import (
    DEFAULT_FONT_FAMILY,
    FONT_GROUPS,
    AppearanceSettings,
    default_appearance_path,
    load_default_appearance,
    save_default_appearance,
)
from ..config import APP_VERSION, LogreaderConfig
from ..document_session import AnalysisPhase, FileStatus, LoadPhase
from ..filter_snapshot import FilterSnapshot
from ..preferences import Preferences, load_preferences, save_preferences
from ..profiles import (
    InvalidProfileRegex,
    default_profile_path,
    load_default_profile,
    save_default_profile,
)
from ..recent_files import clear_recent_files, recent_files, record_recent_file
from ..session_snapshot import SavedSession, SessionTab
from ..sessions import SessionStore, previous_session_path, save_previous_session
from ..workers.file_check import FileCheck
from ..workers.work_queue import WorkScheduler
from .about import ABOUT_TITLE, AboutDialog
from .analysis_batch import AnalysisBatch, AnalyzeMenuButton
from .app_icon import (
    about_menu_icon,
    application_icon,
    application_logo,
    set_windows_app_id,
)
from .dialog_icons import ALERT_PATH, CLOCK_PATH, REGEX_PATH, RESET_PATH, ZOOM_PATH
from .dialog_messages import (
    access_denied,
    regex_advice,
    session_advice,
    settings_rows,
    with_reason,
)
from .dialogs import Button, confirm_action, show_warning
from .document_page import DocumentPage
from .drop_overlay import DropOverlay
from .file_labels import TabLabel, tab_labels
from .menu_icons import (
    BOOK_PATH,
    ERASER_PATH,
    FILE_PATH,
    FOLDER_PATH,
    KEYBOARD_PATH,
    PROFILE_PATH,
    SAVE_PATH,
    SESSION_PATH,
    menu_icon,
)
from .profile_menu import ProfileMenuController
from .session_menu import SessionMenuController
from .shortcut_reference import SHORTCUTS_TITLE, ShortcutReference
from .theme import (
    THEME_COLORS,
    analyze_icon,
    configure_action_button,
    register_viewer_fonts,
    viewer_font_available,
)
from .tip_icons import CLOSE_PATH
from .title_bar import TitleBarWindow, TitleMenu
from .tooltips import file_tip, set_tip, show_tip
from .unavailable_file import ALREADY_OPEN
from .user_guide import GUIDE_TITLE, UserGuideDialog
from .view_menu import view_menu_icons
from .widgets.menu_style import MenuCheckbox, MenuTheme, add_menu_heading
from .window_frame import TitleBarShadow, apply_title_bar_colors

COLORS = {role: QColor(value) for role, value in THEME_COLORS.items()}
APPEARANCE_MENU_TITLE = "Font, zoom and line wrapping"

INTERFACE_STYLE_SHEET = f"""
QMainWindow {{
    background-color: {THEME_COLORS['ui_canvas']};
    color: {THEME_COLORS['ui_text']};
}}
QWidget#centralWidget {{
    background-color: {THEME_COLORS['ui_canvas']};
    color: {THEME_COLORS['ui_text']};
}}
QStackedWidget#documentWorkspace,
QStackedWidget#documentPages,
QTabBar#documentTabs {{
    background-color: {THEME_COLORS['ui_canvas']};
}}
QTabBar#documentTabs::tab {{
    background-color: {THEME_COLORS['ui_button']};
    color: {THEME_COLORS['ui_muted']};
    border: 1px solid {THEME_COLORS['ui_border']};
    padding: 6px 12px;
}}
QTabBar#documentTabs::tab:selected {{
    background-color: {THEME_COLORS['ui_island']};
    color: {THEME_COLORS['ui_text']};
    border-bottom: 2px solid {THEME_COLORS['ui_accent']};
}}
QTabBar#documentTabs::tab:hover {{
    background-color: {THEME_COLORS['ui_button_hover']};
}}
QLineEdit#customPattern, QLineEdit#regexPattern {{
    placeholder-text-color: rgba({COLORS['ui_muted'].red()}, {COLORS['ui_muted'].green()}, {COLORS['ui_muted'].blue()}, 153);
}}
QWidget#customSearchesPage QLineEdit:enabled:!hover:!focus,
QWidget#customSearchesPage QListWidget[empty="true"] {{
    border-color: {THEME_COLORS['ui_field_border']};
}}
QWidget#filterHeader {{
    border-bottom: 1px solid {THEME_COLORS['ui_border']};
}}
QFrame#analyzeCell {{
    background-color: {THEME_COLORS['ui_button']};
    border: none;
}}
QTabBar#filterTabs::tab {{
    background-color: {THEME_COLORS['ui_button']};
    color: {THEME_COLORS['ui_muted']};
    border-right: 1px solid {THEME_COLORS['ui_border']};
    border-bottom: 2px solid transparent;
    padding: 8px 12px;
}}
QTabBar#filterTabs::tab:first,
QTabBar#filterTabs::tab:middle {{
    padding-left: 2px;
}}
QTabBar#filterTabs::tab:selected {{
    background-color: {THEME_COLORS['ui_island']};
    color: {THEME_COLORS['ui_text']};
    border-bottom-color: {THEME_COLORS['ui_accent']};
}}
QTabBar#filterTabs::tab:hover {{
    background-color: {THEME_COLORS['ui_button_hover']};
}}
QTabBar#filterTabs[optionsActive="true"]::tab:selected {{
    background-color: {THEME_COLORS['ui_button']};
    color: {THEME_COLORS['ui_muted']};
    border-bottom-color: transparent;
}}
QTabBar#filterTabs[optionsActive="true"]::tab:selected:hover {{
    background-color: {THEME_COLORS['ui_button_hover']};
}}
QPushButton#optionsTab {{
    background-color: {THEME_COLORS['ui_button']};
    color: {THEME_COLORS['ui_muted']};
    border: none;
    border-right: 1px solid {THEME_COLORS['ui_border']};
    border-bottom: 2px solid transparent;
    border-radius: 0;
    min-height: 0;
    padding: 8px 12px;
}}
QPushButton#optionsTab:checked {{
    background-color: {THEME_COLORS['ui_island']};
    color: {THEME_COLORS['ui_text']};
    border-bottom-color: {THEME_COLORS['ui_accent']};
}}
QPushButton#optionsTab:hover {{
    background-color: {THEME_COLORS['ui_button_hover']};
}}
QPushButton#optionsTab:focus {{
    color: {THEME_COLORS['ui_accent']};
}}
QLabel#filterTabCount {{
    color: {THEME_COLORS['ui_disabled_text']};
}}
QLabel#filterSectionTitle {{
    color: {THEME_COLORS['ui_accent']};
}}
QWidget#optionsPage QLabel#filterSectionTitle {{
    font-weight: 600;
}}
QLabel#contextLabel, QLabel#limitLabel,
QLabel#filterExclusions {{
    color: {THEME_COLORS['ui_muted']};
}}
QWidget#resultsHeader {{
    background-color: {THEME_COLORS['ui_canvas']};
    border: none;
    border-bottom: 1px solid {THEME_COLORS['ui_border']};
    border-top: 1px solid {THEME_COLORS['ui_border']};
}}
QWidget#resultsHeader QPushButton,
QWidget#resultsHeader QLineEdit {{
    font-size: 13px;
    min-height: 28px;
    padding: 0 7px;
}}
QPushButton#maximizeResultsButton {{
    background-color: transparent;
    border-color: transparent;
}}
QWidget#resultsHeader QPushButton#maximizeResultsButton,
QWidget#resultsSearchControls QPushButton {{
    padding: 0;
}}
QPushButton#sourceToggleButton, QPushButton#sourceGoToLineButton {{
    font-weight: 600;
}}
QPushButton#maximizeResultsButton:hover {{
    background-color: {THEME_COLORS['ui_button_hover']};
}}
QPushButton#maximizeResultsButton:pressed {{
    background-color: {THEME_COLORS['ui_button_pressed']};
}}
QPushButton#maximizeResultsButton:focus {{
    border-color: {THEME_COLORS['ui_accent']};
}}
QLineEdit#sourceGoToLine, QLineEdit#resultsSearch {{
    background-color: {THEME_COLORS['ui_viewer_field']};
    selection-background-color: {THEME_COLORS['ui_primary']};
    border-radius: 5px;
    border-top-right-radius: 0;
    border-bottom-right-radius: 0;
}}
QLineEdit#sourceGoToLine[invalid="true"] {{
    border-color: {THEME_COLORS['ui_excluded']};
}}
QPushButton#sourceGoToLineButton, QWidget#resultsSearchControls QPushButton {{
    border-left: none;
    border-radius: 0;
}}
QPushButton#sourceGoToLineButton, QWidget#resultsSearchControls QPushButton#nextMatchButton {{
    border-top-right-radius: 5px;
    border-bottom-right-radius: 5px;
}}
QPushButton#sourceGoToLineButton {{
    min-width: 63px;
}}
QPushButton#sourceGoToLineButton:enabled:hover,
QWidget#resultsSearchControls QPushButton:enabled:hover {{
    border-left: 1px solid {THEME_COLORS['ui_accent']};
}}
QPushButton#sourceGoToLineButton:enabled:hover {{
    padding-left: 6px;
}}
QWidget#resultsSearchControls QPushButton:enabled:hover {{
    padding-right: 1px;
}}
QWidget#resultsSearchControls QPushButton:disabled {{
    background-color: {THEME_COLORS['ui_button_pressed']};
    border-color: {THEME_COLORS['ui_field_border']};
}}
QLabel#lineWrapLabel {{
    color: {THEME_COLORS['ui_menu_text']};
    font-size: 13px;
    padding: 0 4px 0 5px;
}}
QCheckBox#lineWrapCheck {{
    spacing: 0;
}}
QCheckBox#lineWrapCheck::indicator:enabled:unchecked {{
    background-color: {THEME_COLORS['ui_viewer_field']};
    border-color: {THEME_COLORS['ui_viewer_check_border']};
}}
QCheckBox#lineWrapCheck::indicator:enabled:unchecked:hover,
QCheckBox#lineWrapCheck::indicator:enabled:unchecked:focus {{
    border-color: {THEME_COLORS['ui_accent']};
}}
QLabel {{
    background-color: transparent;
    border: none;
    color: {THEME_COLORS['ui_text']};
}}
QLabel#emptyTabLabel, QLabel#emptySubtitle, QLabel#emptyVersionLabel {{
    color: {THEME_COLORS['ui_muted']};
}}
QLabel#regexPresetLabel {{
    color: rgba({COLORS['ui_muted'].red()}, {COLORS['ui_muted'].green()}, {COLORS['ui_muted'].blue()}, 170);
}}
QGroupBox#filterGroup,
QGroupBox#pairedPatternGroup,
QGroupBox#textPatternGroup,
QGroupBox#networkPatternGroup,
QGroupBox#applicationPatternGroup,
QGroupBox#databasePatternGroup,
QGroupBox#systemRuntimePatternGroup,
QGroupBox#customPatternGroup,
QGroupBox#regexPatternGroup,
QGroupBox#resultsOptionsGroup,
QGroupBox#scanOptionsGroup {{
    background-color: {THEME_COLORS['ui_surface']};
    border: none;
    color: {THEME_COLORS['ui_text']};
}}
QPushButton {{
    background-color: {THEME_COLORS['ui_button']};
    border: 1px solid {THEME_COLORS['ui_border_strong']};
    border-radius: 5px;
    color: {THEME_COLORS['ui_text']};
    min-height: 20px;
    padding: 3px 10px;
}}
QPushButton:hover {{
    background-color: {THEME_COLORS['ui_button_hover']};
    border-color: {THEME_COLORS['ui_accent']};
}}
QPushButton:focus {{
    border-color: {THEME_COLORS['ui_accent']};
}}
QPushButton:pressed {{
    background-color: {THEME_COLORS['ui_button_pressed']};
}}
QPushButton:disabled {{
    background-color: {THEME_COLORS['ui_disabled']};
    border-color: {THEME_COLORS['ui_border']};
    color: {THEME_COLORS['ui_disabled_text']};
}}
QPushButton#openButton {{
    background-color: {THEME_COLORS['ui_button']};
    border: none;
    border-left: 1px solid {THEME_COLORS['ui_border']};
    border-bottom: 1px solid {THEME_COLORS['ui_border']};
    border-radius: 0;
    padding: 7px 12px;
}}
QPushButton#openButton:hover {{
    background-color: {THEME_COLORS['ui_button_hover']};
    border-color: {THEME_COLORS['ui_accent']};
}}
QPushButton#openButton:pressed {{
    background-color: {THEME_COLORS['ui_button_pressed']};
}}
QPushButton[patternGroupToggle="true"],
QPushButton#regexPresetButton {{
    background-color: transparent;
    border: none;
    border-radius: 0;
    color: {THEME_COLORS['ui_pattern_heading']};
    min-height: 0;
    padding: 0;
}}
QPushButton[patternGroupToggle="true"]:hover,
QPushButton[patternGroupToggle="true"]:focus {{
    color: {THEME_COLORS['ui_accent']};
}}
QPushButton#regexPresetButton {{
    color: {THEME_COLORS['ui_text']};
    padding-right: 14px;
}}
QPushButton#regexPresetButton:hover,
QPushButton#regexPresetButton:focus {{
    color: {THEME_COLORS['ui_accent']};
    text-decoration: underline;
}}
QPushButton[patternGroupToggle="true"]:disabled,
QPushButton#regexPresetButton:disabled {{
    color: {THEME_COLORS['ui_disabled_text']};
}}
QPushButton#regexPresetButton::menu-indicator {{
    subcontrol-origin: padding;
    subcontrol-position: right center;
}}
QPushButton#customPatternAddButton,
QPushButton#regexPatternAddButton {{
    background-color: {THEME_COLORS['ui_island']};
}}
QPushButton#analyzeButton, QPushButton#analyzeMenuButton {{
    background-color: {THEME_COLORS['ui_button']};
    border: none;
    border-radius: 0;
    color: {THEME_COLORS['ui_accent']};
    font-weight: 500;
    min-height: 0;
    padding: 8px 12px;
}}
QPushButton#analyzeMenuButton {{
    padding: 0;
}}
QPushButton#analyzeButton:hover,
QPushButton#analyzeButton:focus,
QPushButton#analyzeMenuButton:hover,
QPushButton#analyzeMenuButton:focus,
QPushButton#analyzeMenuButton:pressed {{
    background-color: {THEME_COLORS['ui_button_hover']};
}}
QPushButton#analyzeButton:pressed {{
    background-color: {THEME_COLORS['ui_button_pressed']};
}}
QPushButton#analyzeButton:disabled, QPushButton#analyzeMenuButton:disabled {{
    background-color: {THEME_COLORS['ui_button']};
    color: {THEME_COLORS['ui_disabled_text']};
}}
QPushButton#customPatternAddButton,
QPushButton#regexPatternAddButton {{
    min-width: 42px;
}}
QPushButton#customPatternRemoveButton,
QPushButton#regexPatternRemoveButton {{
    background-color: transparent;
    border: 1px solid {THEME_COLORS['ui_border_strong']};
    border-radius: 3px;
    color: {THEME_COLORS['ui_muted']};
    max-height: 16px;
    max-width: 24px;
    min-height: 16px;
    min-width: 24px;
    padding: 0;
}}
QPushButton#customPatternRemoveButton:hover,
QPushButton#regexPatternRemoveButton:hover {{
    background-color: #4a2028;
    border-color: #ff7b72;
    color: #ffffff;
}}
QLineEdit,
QSpinBox {{
    background-color: {THEME_COLORS['ui_island']};
    border: 1px solid {THEME_COLORS['ui_border_strong']};
    border-radius: 4px;
    color: {THEME_COLORS['ui_text']};
    min-height: 20px;
    padding: 3px 6px;
    selection-background-color: {THEME_COLORS['selection']};
    selection-color: #ffffff;
}}
QSpinBox {{
    padding-right: 24px;
}}
QLineEdit#customPattern:enabled,
QLineEdit#regexPattern:enabled,
QSpinBox#contextSpin:enabled,
QSpinBox#limitSpin:enabled,
QSpinBox#contextSpin QLineEdit:enabled,
QSpinBox#limitSpin QLineEdit:enabled {{
    background-color: {THEME_COLORS['ui_field']};
}}
QLineEdit:hover {{
    border-color: {THEME_COLORS['ui_muted']};
}}
QLineEdit:focus,
QSpinBox:focus {{
    border-color: {THEME_COLORS['ui_accent']};
}}
QLineEdit:disabled,
QSpinBox:disabled {{
    background-color: {THEME_COLORS['ui_disabled']};
    color: {THEME_COLORS['ui_disabled_text']};
}}
QSpinBox::up-button,
QSpinBox::down-button {{
    background-color: {THEME_COLORS['ui_island']};
    border: 1px solid {THEME_COLORS['ui_border_strong']};
    subcontrol-origin: border;
    width: 20px;
}}
QSpinBox::up-button {{
    border-top-right-radius: 3px;
    subcontrol-position: top right;
}}
QSpinBox::down-button {{
    border-top: none;
    border-bottom-right-radius: 3px;
    subcontrol-position: bottom right;
}}
QSpinBox::up-button:hover,
QSpinBox::down-button:hover {{
    background-color: {THEME_COLORS['ui_button_hover']};
    border: 1px solid {THEME_COLORS['ui_accent']};
}}
QSpinBox::up-arrow {{
    height: 6px;
    image: none;
    width: 9px;
}}
QSpinBox::down-arrow {{
    height: 6px;
    image: none;
    width: 9px;
}}
QListWidget {{
    background-color: {THEME_COLORS['ui_field']};
    border: 1px solid {THEME_COLORS['ui_border_strong']};
    border-radius: 4px;
    color: {THEME_COLORS['ui_text']};
    outline: none;
    selection-background-color: {THEME_COLORS['selection']};
    selection-color: #ffffff;
}}
QListWidget:focus {{
    border-color: {THEME_COLORS['ui_accent']};
}}
QListWidget::item:hover {{
    background-color: {THEME_COLORS['ui_button_pressed']};
}}
QListWidget::item:selected {{
    background-color: {THEME_COLORS['selection']};
    color: #ffffff;
}}
QListWidget QScrollBar:vertical {{
    background-color: {THEME_COLORS['ui_field']};
    width: 10px;
    margin: 0;
}}
QListWidget QScrollBar::handle:vertical {{
    background-color: {THEME_COLORS['scrollbar_handle']};
    border-radius: 4px;
    min-height: 20px;
    margin: 2px;
}}
QListWidget QScrollBar::handle:vertical:hover {{
    background-color: {THEME_COLORS['scrollbar_handle_hover']};
}}
QListWidget QScrollBar::add-line:vertical,
QListWidget QScrollBar::sub-line:vertical {{
    height: 0;
}}
QCheckBox {{
    background-color: transparent;
    color: {THEME_COLORS['ui_text']};
    spacing: 6px;
}}
QCheckBox::indicator {{
    background-color: {THEME_COLORS['ui_field']};
    border: 1px solid {THEME_COLORS['ui_border_strong']};
    border-radius: 3px;
    height: 14px;
    width: 14px;
}}
QCheckBox::indicator:hover {{
    border-color: {THEME_COLORS['ui_accent']};
}}
QCheckBox::indicator:checked,
QCheckBox#lineWrapCheck::indicator:enabled:checked:hover,
QCheckBox[patternTabToggle="true"]::indicator:checked:hover {{
    background-color: {THEME_COLORS['ui_button_pressed']};
    border-color: {THEME_COLORS['ui_accent']};
}}
QCheckBox[islandIndicator="true"]::indicator:unchecked {{
    background-color: {THEME_COLORS['ui_island']};
}}
QCheckBox#separateEntriesCheck::indicator:unchecked,
QCheckBox#combinedViewCheck::indicator:unchecked,
QGroupBox#pairedPatternGroup QCheckBox::indicator:unchecked,
QGroupBox#textPatternGroup QCheckBox::indicator:unchecked,
QGroupBox#networkPatternGroup QCheckBox::indicator:unchecked,
QGroupBox#applicationPatternGroup QCheckBox::indicator:unchecked,
QGroupBox#databasePatternGroup QCheckBox::indicator:unchecked,
QGroupBox#systemRuntimePatternGroup QCheckBox::indicator:unchecked {{
    background-color: {THEME_COLORS['ui_field']};
}}
QCheckBox::indicator:disabled {{
    background-color: {THEME_COLORS['ui_disabled']};
    border-color: {THEME_COLORS['ui_border']};
}}
QCheckBox:hover,
QCheckBox:focus {{
    color: #ffffff;
}}
QCheckBox[patternTabToggle="true"] {{
    padding-left: 10px;
}}
QCheckBox[patternTabToggle="true"]::indicator {{
    width: 13px;
    height: 13px;
}}
QCheckBox#lineWrapCheck::indicator:enabled:checked,
QCheckBox[patternTabToggle="true"]::indicator {{
    background-color: {THEME_COLORS['ui_field']};
    border-color: {THEME_COLORS['ui_border_strong']};
}}
QCheckBox#lineWrapCheck::indicator:enabled:checked:focus:!hover,
QCheckBox[patternTabToggle="true"]::indicator:focus:!hover {{
    border-style: dashed;
}}
QCheckBox[patternTabToggle="true"]::indicator:hover {{
    border-color: {THEME_COLORS['ui_accent']};
}}
QCheckBox[patternTabToggle="true"]::indicator:!checked:!hover:!focus {{
    border-color: #80{THEME_COLORS['ui_border_strong'][1:]};
    background-clip: padding;
}}
QCheckBox:disabled {{
    color: {THEME_COLORS['ui_disabled_text']};
}}
QStatusBar {{
    background-color: {THEME_COLORS['ui_canvas']};
    border-top: none;
    color: {THEME_COLORS['ui_muted']};
}}
QStatusBar::item {{
    border: none;
}}
QLabel#resultsLoadingStatus {{
    color: {THEME_COLORS['ui_muted']};
}}
QToolTip {{
    background-color: {THEME_COLORS['ui_island']};
    border: 1px solid {THEME_COLORS['ui_border_strong']};
    color: {THEME_COLORS['ui_text']};
    font-weight: 400;
    padding: 4px;
}}
"""


def _document_path(source_path: str | Path) -> Path:
    path = Path(source_path)
    try:
        return path.resolve()
    except (OSError, RuntimeError, ValueError):
        return Path(os.path.abspath(path))


@dataclass(frozen=True)
class DocumentTab:
    path: Path
    label: TabLabel
    status: str
    file_status: FileStatus


class DocumentTabBar(QTabBar):
    """Keep long filenames from consuming the neighboring tabs' label space."""

    MIN_TAB_WIDTH = 100
    MARKER_SIZE = 7

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            index = self.tabAt(event.pos())
            if index >= 0 and (data := self.tabData(index)) is not None:
                show_tip(self, file_tip(data.path, data.file_status), self.tabRect(index))
                return True
        return super().event(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            event.accept()
            return
        super().mousePressEvent(event)

    def tabSizeHint(self, index: int) -> QSize:  # noqa: N802 - Qt API name
        size = super().tabSizeHint(index)
        size.setWidth(self.MIN_TAB_WIDTH if self.expanding() else min(size.width(), 280))
        return size

    def minimumTabSizeHint(self, index: int) -> QSize:  # noqa: N802
        # Let the bar scroll before long labels shrink to a single letter and an ellipsis.
        size = super().tabSizeHint(index)
        size.setWidth(min(size.width(), self.MIN_TAB_WIDTH))
        return size

    def initStyleOption(self, option, index: int) -> None:  # noqa: N802
        super().initStyleOption(option, index)
        data = self.tabData(index)
        if data is None or option.text == self.tabText(index):
            return
        label, status = data.label, data.status
        visible = option.text.removesuffix("…").replace("&&", "&")
        if not label.detail_start and label.difference < len(visible):
            return
        rect = self.style().subElementRect(QStyle.SubElement.SE_TabBarTabText, option, self)
        text = label.shortened(option.fontMetrics, rect.width(), status)
        option.text = text.replace("&", "&&")

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(COLORS["ui_file_changed"], 1.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        radius = (self.MARKER_SIZE - pen.widthF()) / 2
        for index in range(self.count()):
            data = self.tabData(index)
            if data is None or data.file_status is FileStatus.CURRENT:
                continue
            tab = self.tabRect(index)
            if not event.rect().intersects(tab):
                continue
            option = QStyleOptionTab()
            self.initStyleOption(option, index)
            rect = self.style().subElementRect(QStyle.SubElement.SE_TabBarTabText, option, self)
            # Use the gap before the close button so a change never shifts the tabs.
            width = option.fontMetrics.horizontalAdvance(option.text.replace("&&", "&"))
            right = rect.x() + (rect.width() + width) // 2
            painter.save()
            painter.translate(right + 2 + self.MARKER_SIZE / 2, tab.height() / 2 - 5)
            if data.file_status is FileStatus.UNAVAILABLE:
                painter.drawLine(QPointF(0, -radius), QPointF(0, 0.4))
                painter.drawPoint(QPointF(0, radius))
            else:
                for _ in range(3):
                    painter.drawLine(QPointF(0, -radius), QPointF(0, radius))
                    painter.rotate(60)
            painter.restore()


class TabScrollButton(QAbstractButton):
    def __init__(self, parent: QWidget, direction: int) -> None:
        super().__init__(parent)
        self.direction = direction
        self.setAccessibleName("Scroll tabs left" if direction < 0 else "Scroll tabs right")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAutoRepeat(True)
        self.setAutoRepeatInterval(120)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.hide()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        background = "ui_canvas"
        if self.isDown():
            background = "ui_button_pressed"
        elif self.isEnabled() and self.underMouse():
            background = "ui_button_hover"
        painter.fillRect(self.rect(), COLORS[background])
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(COLORS["ui_text" if self.isEnabled() else "ui_border_strong"], 1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.translate(self.rect().center())
        painter.drawLine(-2 * self.direction, -4, 2 * self.direction, 0)
        painter.drawLine(-2 * self.direction, 4, 2 * self.direction, 0)


class DocumentTabStrip(QWidget):
    """Clip the bar and its close buttons between two independent scroll controls."""

    ARROW_WIDTH = 26

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._viewport = QWidget(self)
        self.tabs = DocumentTabBar(self._viewport)
        self.tabs.setExpanding(False)
        self.tabs.setUsesScrollButtons(False)
        self.tabs.currentChanged.connect(self.reveal_current)
        self._first = 0
        self._visible = 0
        self.left = TabScrollButton(self, -1)
        self.right = TabScrollButton(self, 1)
        self.left.clicked.connect(lambda: self._scroll_to(self._first - 1))
        self.right.clicked.connect(lambda: self._scroll_to(self._first + 1))
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(0, self.tabs.sizeHint().height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.refresh()

    def refresh(self) -> None:
        count = self.tabs.count()
        width = self.width()
        current = self.tabs.currentIndex()
        keep_current = self._first <= current < self._first + self._visible
        overflow = count > 1 and self.tabs.minimumSizeHint().width() > width
        self.left.setVisible(overflow)
        self.right.setVisible(overflow)
        self.tabs.setExpanding(overflow)
        if overflow:
            available = max(1, width - 2 * self.ARROW_WIDTH)
            self._visible = max(1, available // self.tabs.MIN_TAB_WIDTH)
            slot_width = available // self._visible
            # Divide any spare pixels between the arrows, keeping both edge tabs whole.
            width = self._visible * slot_width
            margin = (self.width() - width) // 2
            self.left.setGeometry(0, 0, margin, self.height())
            self.right.setGeometry(margin + width, 0, self.width() - margin - width, self.height())
        else:
            self._visible = count
            margin = 0
        self._viewport.setGeometry(margin, 0, width, self.height())
        self.tabs.resize(count * slot_width if overflow else width, self.height())
        if keep_current:
            self.reveal_current()
        else:
            self._scroll_to(self._first)

    def reveal_current(self) -> None:
        current = self.tabs.currentIndex()
        self._scroll_to(min(current, max(self._first, current - self._visible + 1)))

    def _scroll_to(self, first: int) -> None:
        last = self.tabs.count() - self._visible
        self._first = max(0, min(first, last))
        self.tabs.move(-self.tabs.tabRect(self._first).left(), 0)
        self.left.setEnabled(self._first > 0)
        self.right.setEnabled(self._first < last)


class DocumentTabMenu(TitleMenu):
    def event(self, event) -> bool:
        if (event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease,
                             QEvent.Type.MouseButtonDblClick)
                and event.button() != Qt.MouseButton.LeftButton):
            event.accept()
            return True
        return super().event(event)


class TabCloseButton(QAbstractButton):
    """A standalone cross with a generous hit target and no button frame."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("tabCloseButton")
        self.setFixedSize(20, 20)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        set_tip(self, "Close tab", CLOSE_PATH, shortcut="Ctrl+W")

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt API name
        return QSize(20, 20)

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(COLORS["ui_text" if self.underMouse() else "ui_muted"], 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(6, 6, 14, 14)
        painter.drawLine(14, 6, 6, 14)


class LogreaderWindow(TitleBarWindow):
    """Small desktop shell around the shared Logreader engine."""

    analysis_finished = Signal()

    def __init__(self, *, show_performance: bool = False) -> None:
        super().__init__()
        register_viewer_fonts()
        self._menu_theme = MenuTheme(self)
        self.setWindowIcon(application_icon())
        self._show_performance = show_performance
        self._apply_interface_palette()
        self.setStyleSheet(INTERFACE_STYLE_SHEET)
        self._set_window_title("Logreader")
        self.resize(975, 1097)
        self.setMinimumWidth(820)
        self._scheduler = WorkScheduler(self)
        self._analysis_batch: AnalysisBatch | None = None
        self._build_interface()
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        self._next_tab_shortcut = QShortcut(QKeySequence("Ctrl+Tab"), self)
        self._next_tab_shortcut.activated.connect(lambda: self._cycle_document(1))
        self._previous_tab_shortcut = QShortcut(QKeySequence("Ctrl+Shift+Tab"), self)
        self._previous_tab_shortcut.activated.connect(lambda: self._cycle_document(-1))
        self._close_tab_shortcut = QShortcut(QKeySequence("Ctrl+W"), self)
        self._close_tab_shortcut.activated.connect(
            lambda: self.close_tab(self._tabs.currentIndex())
        )
        self._shutting_down = False
        self._file_check: FileCheck | None = None
        self._file_check_timer = QTimer(self)
        self._file_check_timer.setInterval(4000)
        self._file_check_timer.timeout.connect(self._check_open_files)
        self._reopened_previous_session = False
        QApplication.instance().aboutToQuit.connect(self._shutdown_documents)
        self._loading_status = QLabel()
        self._loading_status.setObjectName("resultsLoadingStatus")
        self._loading_status.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._loading_opacity = QGraphicsOpacityEffect(self._loading_status)
        self._loading_opacity.setOpacity(1.0)
        self._loading_status.setGraphicsEffect(self._loading_opacity)
        self.statusBar().addPermanentWidget(self._loading_status)
        self._drop_overlay = DropOverlay(self)
        self._drop_leave_timer = QTimer(self)
        self._drop_leave_timer.setSingleShot(True)
        self._drop_leave_timer.timeout.connect(self._drop_overlay.hide)
        self.setAcceptDrops(True)
        QApplication.instance().installEventFilter(self)
        self.install_title_bar()
        self._pending_file_opens: dict[DocumentPage, int | None] = {}
        self._last_open_time = 0
        try:
            self.preferences = load_preferences()
        except (ValueError, OSError) as error:
            self.preferences = Preferences(remember_recent_files=False)
            advice = ("The saved settings use an unsupported format. " if str(error).startswith("Unsupported")
                      else "The saved settings couldn’t be read. ")
            show_warning(self, "Could not load settings", str(error), icon=CLOCK_PATH,
                         subject="Recent file history is off",
                         advice=advice + "Logreader will use defaults for the other settings.")
        self._session_menu = SessionMenuController(self, self.title_menus.findChild(QMenu, "fileMenu"))
        self._build_view_menu()
        self._build_settings_menu()
        self._profiles_menu = ProfileMenuController(
            self, self.title_menus.findChild(QMenu, "profilesMenu"), lambda: self._document,
            self.document_pages,
        )
        self._user_guide: UserGuideDialog | None = None
        self._shortcut_reference: ShortcutReference | None = None
        self._about_dialog: AboutDialog | None = None
        help_menu = self.title_menus.findChild(QMenu, "helpMenu")
        help_menu.clear()
        help_menu.addAction(menu_icon(BOOK_PATH), GUIDE_TITLE).triggered.connect(self._show_user_guide)
        self._guide_shortcut = QShortcut(QKeySequence("F1"), self)
        self._guide_shortcut.activated.connect(self._show_user_guide)
        help_menu.addAction(menu_icon(KEYBOARD_PATH), SHORTCUTS_TITLE).triggered.connect(
            self._show_shortcut_reference
        )
        help_menu.addAction(about_menu_icon(), ABOUT_TITLE).triggered.connect(self._show_about)
        if self.preferences.reopen_previous_session:
            self._reopen_previous_session()

    @Slot()
    def _show_user_guide(self) -> None:
        if self._user_guide is None:
            self._user_guide = UserGuideDialog(self)
        self._user_guide.show_and_activate()

    @Slot()
    def _show_shortcut_reference(self) -> None:
        if self._shortcut_reference is None:
            self._shortcut_reference = ShortcutReference(self)
        self._shortcut_reference.show_and_activate()

    @Slot()
    def _show_about(self) -> None:
        if self._about_dialog is None:
            self._about_dialog = AboutDialog(self)
        self._about_dialog.show_and_activate()

    def _build_settings_menu(self) -> None:
        settings = self._settings_menu = self.title_menus.findChild(QMenu, "settingsMenu")
        settings.clear()

        def add_preference(key, label):
            action = settings.addAction(label)
            action.setData(key)
            action.setCheckable(True)
            action.setChecked(getattr(self.preferences, key))
            action.triggered.connect(self._change_preference)
            MenuCheckbox(settings, action, leading=True)

        add_menu_heading(settings, "Defaults for new files")
        self._default_actions = []
        self._add_default_menu(
            settings, "Patterns and options", menu_icon(PROFILE_PATH), dialog_icon=PROFILE_PATH, path=default_profile_path,
            capture=lambda page: page.filter_panel.capture_snapshot(), save=save_default_profile,
        )
        self._add_default_menu(
            settings, APPEARANCE_MENU_TITLE, self._view_icons["zoom"], dialog_icon=ZOOM_PATH, path=default_appearance_path,
            capture=lambda page: page.results_view.capture_appearance(), save=save_default_appearance,
        )
        self._update_default_actions()

        add_menu_heading(settings, "General")
        add_preference("analyze_on_open", "Analyze files when opened")
        add_preference("reopen_previous_session", "Reopen previous session on startup")

        add_menu_heading(settings, "History")
        add_preference("remember_recent_files", "Remember recent files")
        clear = settings.addAction(menu_icon(ERASER_PATH), "Clear recent files")
        clear.triggered.connect(self._clear_recent_files)
        settings.aboutToShow.connect(lambda: clear.setEnabled(bool(recent_files())))

    @Slot(bool)
    def _change_preference(self, checked: bool) -> None:
        action = self.sender()
        key = action.data()
        updated = replace(self.preferences, **{key: checked})
        try:
            save_preferences(updated)
        except (ValueError, OSError) as error:
            action.setChecked(getattr(self.preferences, key))
            self._settings_menu.close()
            show_warning(self, "Could not save settings", str(error), subject=action.text(), icon=PROFILE_PATH,
                         advice=with_reason(error, "Logreader kept the previous setting. "
                                                  "Check that you can write to the settings folder."))
            return
        self.preferences = updated
        if key == "remember_recent_files" and not checked:
            self._pending_file_opens.clear()
        if key == "reopen_previous_session" and not checked:
            try:
                previous_session_path().unlink(missing_ok=True)
            except (ValueError, OSError) as error:
                self._settings_menu.close()
                show_warning(self, "Could not remove previous session", str(error), icon=SESSION_PATH,
                             subject="Previous session.lrsess", advice=with_reason(
                                 error, "Reopening at startup is off. The previous session file remains on disk."))

    @Slot()
    def _clear_recent_files(self) -> None:
        count = len(recent_files())
        if not confirm_action(
            self, "Clear recent files", "Clear list", icon=ERASER_PATH, target_icon=CLOCK_PATH, cancel=Button.Cancel,
            target=f"{count} recent file{'s' if count != 1 else ''}",
            message="Remove these entries from the File menu? Your files and saved sessions will be kept.",
        ):
            return
        try:
            clear_recent_files()
        except (ValueError, OSError) as error:
            advice = ("The history is in use. Wait a moment and try clearing the list again."
                      if "locked" in str(error).lower() else with_reason(
                          error, "Check that you can write to the history folder, then try clearing the list again."))
            show_warning(self, "Could not clear recent files", str(error), icon=CLOCK_PATH,
                         subject="Recent files", advice=advice)
            return
        self._pending_file_opens.clear()

    def _add_default_menu(self, settings, title, icon, *, dialog_icon, path, capture, save):
        submenu = TitleMenu(title, settings)
        submenu.setIcon(icon)
        settings.addMenu(submenu)
        overwrite = submenu.addAction(menu_icon(SAVE_PATH), "Use settings from current tab")
        overwrite.triggered.connect(lambda: self._save_defaults(title, dialog_icon, capture, save))
        restore = submenu.addAction(self._view_icons["reset"], "Restore factory defaults")
        restore.triggered.connect(lambda: self._restore_factory_defaults(title, dialog_icon, path))
        self._default_actions.append((overwrite, restore, path))
        submenu.aboutToShow.connect(self._update_default_actions)

    def _update_default_actions(self) -> None:
        for overwrite, restore, path in self._default_actions:
            overwrite.setEnabled(self._document is not None)
            try:
                has_override = path().is_file()
            except (ValueError, OSError):
                has_override = False
            restore.setEnabled(has_override)

    def _save_defaults(self, title, icon, capture, save) -> None:
        page = self._document
        if page is None:
            return
        try:
            settings = capture(page)
            if not confirm_action(
                self, "Set defaults for new files", "Set defaults", destructive=False, width=486,
                icon=icon,
                target=page.session.path.name, target_icon=FILE_PATH, detail=title, rows=settings_rows(settings),
                consequence="Only newly opened files will use these settings.",
            ):
                return
            save(settings)
        except (ValueError, OSError) as error:
            if isinstance(error, InvalidProfileRegex):
                advice = f"{regex_advice(error.__cause__)} Check entry {error.index} in Regex matches and try again."
            else:
                advice = with_reason(error, "The defaults for new files haven’t changed. "
                                            "Check that you can write to the settings folder.")
            show_warning(self, "Could not save defaults", str(error), subject=title, advice=advice, icon=icon)
            return
        self._update_default_actions()

    def _restore_factory_defaults(self, title, icon, path) -> None:
        appearance = path is default_appearance_path
        effect = (f"Open tabs will use {DEFAULT_FONT_FAMILY} and keep their zoom and line wrapping."
                  if appearance else "Open tabs will keep their settings.")
        if not confirm_action(
            self, "Restore factory defaults", "Restore defaults", icon=RESET_PATH, target=title, target_icon=icon,
            message=f"Replace your saved defaults for new files with the factory settings? {effect}",
        ):
            return
        try:
            path().unlink(missing_ok=True)
        except (ValueError, OSError) as error:
            show_warning(self, "Could not restore factory defaults", str(error), subject=title, icon=icon,
                         advice=with_reason(error, "New files will still use your saved defaults. "
                                                   "Check the permissions on the settings file."))
            return
        if appearance:
            self._apply_font_to_tabs(DEFAULT_FONT_FAMILY)
        self._update_default_actions()

    def _build_view_menu(self) -> None:
        self._view_icons = view_menu_icons()
        menu = self._view_menu = self.title_menus.findChild(QMenu, "viewMenu")
        menu.clear()

        def add_toggle(label, callback):
            action = menu.addAction(label)
            action.setCheckable(True)
            action.triggered.connect(callback)
            MenuCheckbox(menu, action, leading=True)
            return action

        add_menu_heading(menu, "Workspace")
        self._toggle_source_action = menu.addAction("Go to source")
        self._toggle_source_action.triggered.connect(self._toggle_source)
        self._show_patterns_action = add_toggle("Show patterns and options", self._show_patterns)
        self._pin_summary_action = add_toggle("Pin match summary", self._pin_summary)

        add_menu_heading(menu, "Text")
        self._line_wrapping_action = add_toggle("Line wrapping", self._set_line_wrapping)
        self._font_menu = TitleMenu("Font", menu)
        self._font_menu.setObjectName("fontMenu")
        self._font_menu.setIcon(self._view_icons["font"])
        menu.addMenu(self._font_menu)
        self._font_actions = QActionGroup(self._font_menu)
        for heading, presets in FONT_GROUPS.items():
            add_menu_heading(self._font_menu, heading)
            for family, points in presets.items():
                action = self._font_menu.addAction(f"{family} ({points}pt)")
                action.setCheckable(True)
                action.setData(family)
                self._font_actions.addAction(action)
                MenuCheckbox(self._font_menu, action, leading=True)
        self._font_actions.triggered.connect(self._select_font)

        self._zoom_menu = TitleMenu("Zoom", menu)
        self._zoom_menu.setObjectName("zoomMenu")
        self._zoom_menu.setIcon(self._view_icons["zoom"])
        menu.addMenu(self._zoom_menu)
        self._zoom_in_action = self._zoom_menu.addAction("Zoom in\tCtrl + Wheel ↑")
        self._zoom_in_action.setIcon(self._view_icons["zoom_in"])
        self._zoom_in_action.triggered.connect(lambda: self._zoom_active_view(1))
        self._zoom_out_action = self._zoom_menu.addAction("Zoom out\tCtrl + Wheel ↓")
        self._zoom_out_action.setIcon(self._view_icons["zoom_out"])
        self._zoom_out_action.triggered.connect(lambda: self._zoom_active_view(-1))
        self._reset_zoom_action = self._zoom_menu.addAction("Reset zoom")
        self._reset_zoom_action.setIcon(self._view_icons["reset"])
        self._reset_zoom_action.triggered.connect(self._reset_zoom)
        menu.aboutToShow.connect(self._update_view_menu)
        self._update_view_menu()

    @Slot()
    def _update_view_menu(self) -> None:
        page = self._document
        view = page.results_view if page is not None else None
        source = view is not None and view.source_active
        self._toggle_source_action.setEnabled(view is not None)
        self._toggle_source_action.setText(
            "Go to results\tMouse Back" if source else "Go to source\tMouse Forward"
        )
        self._toggle_source_action.setIcon(self._view_icons["results" if source else "source"])
        self._show_patterns_action.setEnabled(view is not None)
        self._show_patterns_action.setChecked(view is not None and not view.is_maximized)
        self._pin_summary_action.setEnabled(view is not None and view.can_pin_summary)
        self._pin_summary_action.setChecked(view is not None and view.summary_pinned)
        available = view is not None and view.appearance_available
        self._line_wrapping_action.setEnabled(available)
        self._line_wrapping_action.setChecked(view is not None and view.line_wrapping)
        self._font_menu.setEnabled(available)
        family = view.font_family if view is not None else None
        for action in self._font_actions.actions():
            action.setEnabled(available and viewer_font_available(action.data()))
            action.setChecked(action.isEnabled() and action.data() == family)
        self._zoom_menu.setEnabled(available)
        for action in (self._zoom_in_action, self._zoom_out_action, self._reset_zoom_action):
            action.setEnabled(available)

    @Slot()
    def _toggle_source(self) -> None:
        if self._document is not None:
            self._document.results_view.toggle_source()

    @Slot(bool)
    def _show_patterns(self, checked: bool) -> None:
        if self._document is not None:
            self._document.results_view.set_maximized(not checked)

    @Slot(bool)
    def _pin_summary(self, checked: bool) -> None:
        if self._document is not None:
            self._document.results_view.set_summary_pinned(checked)

    @Slot(bool)
    def _set_line_wrapping(self, checked: bool) -> None:
        if self._document is not None:
            self._document.results_view.set_line_wrapping(checked)

    def _select_font(self, action) -> None:
        if self._document is None or not action.isEnabled():
            return
        family = action.data()
        try:
            # Save only the font choice, leaving the tab's own zoom and wrapping local.
            defaults = load_default_appearance() or AppearanceSettings()
            save_default_appearance(defaults.with_font(family))
        except (ValueError, OSError) as error:
            self._update_view_menu()
            self._font_menu.close()
            show_warning(self, "Could not save font", str(error), subject=family, icon=ZOOM_PATH,
                         advice=with_reason(error, "Logreader kept the previous font. "
                                                  "Check that you can read and write your appearance settings."))
            return
        self._apply_font_to_tabs(family)
        self._update_default_actions()

    def _apply_font_to_tabs(self, family: str) -> None:
        for page in self.document_pages():
            page.results_view.change_font_family(family)

    def _zoom_active_view(self, steps: int) -> None:
        if self._document is not None:
            self._document.results_view.zoom(steps)

    @Slot()
    def _reset_zoom(self) -> None:
        if self._document is not None:
            self._document.results_view.reset_zoom()

    @Slot()
    def _update_title_bar(self) -> None:
        apply_title_bar_colors(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Handle window-wide input and menu events."""

        kind = event.type()
        if kind in (
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonDblClick,
            QEvent.Type.MouseButtonRelease,
        ) and self._handle_navigation_button(watched, event):
            return True

        if (
            kind in (QEvent.Type.MouseButtonRelease, QEvent.Type.KeyPress)
            and watched in (
                getattr(self, "_view_menu", None),
                getattr(self, "_font_menu", None),
                getattr(self, "_zoom_menu", None),
                getattr(self, "_settings_menu", None),
            )
            and self._handle_menu_input(watched, event)
        ):
            return True

        if watched is self._empty_page and kind in (
            QEvent.Type.Resize, QEvent.Type.Move, QEvent.Type.Show,
        ):
            self._center_empty_page_heading()

        if watched is self:
            self._handle_window_event(kind)

        if (
            kind in (
                QEvent.Type.DragEnter, QEvent.Type.DragMove,
                QEvent.Type.Drop, QEvent.Type.DragLeave,
            )
            and isinstance(watched, QWidget)
            and watched.window() is self
        ):
            self._handle_file_drag(event)
            return True
        return super().eventFilter(watched, event)

    def _handle_navigation_button(self, watched: QObject, event: QEvent) -> bool:
        button = event.button()
        if button not in (Qt.MouseButton.BackButton, Qt.MouseButton.ForwardButton):
            return False
        if not isinstance(watched, QWidget) or watched.window() is not self:
            return False
        page = self._document
        if page is None:
            return False
        if event.type() == QEvent.Type.MouseButtonRelease:
            page.results_view.set_source_active(button == Qt.MouseButton.ForwardButton)
        event.accept()
        return True

    def _handle_menu_input(self, menu: QMenu, event: QEvent) -> bool:
        if event.type() == QEvent.Type.MouseButtonRelease:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            action = menu.actionAt(event.position().toPoint())
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            action = menu.activeAction()
        else:
            return False

        # Trigger these actions without closing the menu.
        if action is None or not action.isEnabled():
            return False
        if not action.isCheckable() and action not in (
            self._toggle_source_action,
            self._zoom_in_action, self._zoom_out_action, self._reset_zoom_action,
        ):
            return False
        action.trigger()
        event.accept()
        return True

    def _center_empty_page_heading(self) -> None:
        # Balance the file bar so the open/drop heading is centered in the
        # full content area above the status bar.
        top = self._empty_page.mapTo(
            self.centralWidget(), self._empty_page.rect().topLeft(),
        ).y()
        self._empty_page.setContentsMargins(12, 0, 12, max(0, top))

    def _handle_window_event(self, kind: QEvent.Type) -> None:
        if kind == QEvent.Type.WindowActivate:
            self._check_open_files()
        elif kind in (
            QEvent.Type.Show, QEvent.Type.WinIdChange,
            QEvent.Type.ActivationChange, QEvent.Type.ThemeChange,
        ):
            # Apply after Qt has updated activation and native frame styling.
            QTimer.singleShot(0, self._update_title_bar)
        elif kind == QEvent.Type.Resize:
            self._drop_overlay.setGeometry(self.rect())
        elif kind == QEvent.Type.Hide:
            self._drop_overlay.hide()

    def _handle_file_drag(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.DragLeave:
            # A new child target can receive DragEnter in the same event loop.
            self._drop_leave_timer.start(0)
            return
        self._drop_leave_timer.stop()
        local_paths = (
            Path(url.toLocalFile())
            for url in event.mimeData().urls()
            if url.isLocalFile()
        )
        paths = [path for path in local_paths if path.is_file()]
        if not paths or not event.possibleActions() & Qt.DropAction.CopyAction:
            self._drop_overlay.hide()
            event.ignore()
            return

        if event.type() == QEvent.Type.Drop:
            self._drop_overlay.hide()
            if not self.load_files(paths):
                event.ignore()
                return
        else:
            # Repeated URLs share a tab, and dropping an open file reuses its tab.
            unique = list(dict.fromkeys(paths))
            existing = len(unique) == 1 and os.path.normcase(str(unique[0])) in self._documents_by_path
            self._drop_overlay.show_files(unique, existing=existing)
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()

    def _build_interface(self) -> None:
        self._documents_by_path: dict[str, DocumentPage] = {}
        central = QWidget(self)
        central.setObjectName("centralWidget")
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._tab_controls = self._build_tab_controls(central)
        root.addWidget(self._tab_controls)
        self._analyze_button = self._build_analyze_button(central)
        self._analyze_menu_button = AnalyzeMenuButton(central)
        self._analyze_menu_button.requested.connect(self.analyze_all)
        self._workspace = self._build_workspace(central)
        self._tabs.currentChanged.connect(self._current_document_changed)
        root.addWidget(self._workspace, 1)
        self.setCentralWidget(central)
        self._title_bar_shadow = TitleBarShadow(central)

    def _build_tab_controls(self, central: QWidget) -> QWidget:
        self._tab_strip = DocumentTabStrip(central)
        self._tabs = self._tab_strip.tabs
        self._tabs.setObjectName("documentTabs")
        self._tabs.setDrawBase(False)
        self._tabs.setElideMode(Qt.TextElideMode.ElideRight)
        self._tabs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._tabs.customContextMenuRequested.connect(self._show_tab_menu)
        self._tab_strip.hide()
        controls = QWidget(central)
        tab_row = QHBoxLayout(controls)
        tab_row.setContentsMargins(0, 0, 0, 0)
        tab_row.setSpacing(8)
        self._empty_tab_label = QLabel("No file selected")
        self._empty_tab_label.setObjectName("emptyTabLabel")
        self._empty_tab_label.setContentsMargins(12, 0, 0, 0)
        self._empty_tab_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        tab_row.addWidget(self._empty_tab_label, 1)
        tab_row.addWidget(self._tab_strip, 1)
        self._open_button = QPushButton("&Open file")
        configure_action_button(self._open_button)
        self._open_button.setObjectName("openButton")
        self._open_button.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self._open_button.clicked.connect(self.open_file)
        tab_row.addWidget(self._open_button, 0, Qt.AlignmentFlag.AlignRight)
        return controls

    def _build_analyze_button(self, central: QWidget) -> QPushButton:
        button = QPushButton("&Analyze", central)
        button.setObjectName("analyzeButton")
        configure_action_button(button)
        button.setIcon(analyze_icon())
        button.setIconSize(QSize(16, 16))
        button.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Preferred)
        button.setEnabled(False)
        button.clicked.connect(self.analyze_current)
        button.hide()
        return button

    def _build_workspace(self, central: QWidget) -> QStackedWidget:
        workspace = QStackedWidget(central)
        workspace.setObjectName("documentWorkspace")
        self._empty_page = self._build_empty_page(workspace)
        workspace.addWidget(self._empty_page)
        self._pages = QStackedWidget(workspace)
        self._pages.setObjectName("documentPages")
        workspace.addWidget(self._pages)
        return workspace

    def _build_empty_page(self, workspace: QStackedWidget) -> QWidget:
        page = QWidget(workspace)
        page.setObjectName("emptyDocumentPage")
        page.setContentsMargins(12, 12, 12, 12)
        empty_layout = QGridLayout(page)
        empty_layout.setContentsMargins(0, 0, 0, 0)
        empty_layout.setSpacing(8)
        empty_layout.setRowStretch(0, 1)
        empty_layout.setRowStretch(2, 1)
        empty_layout.addLayout(self._build_empty_page_branding(), 0, 0)
        self._empty_heading = QLabel("Open or drop log-files")
        self._empty_heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_font = self._empty_heading.font()
        empty_font.setPointSizeF(empty_font.pointSizeF() + 2)
        empty_font.setBold(True)
        self._empty_heading.setFont(empty_font)
        empty_layout.addWidget(self._empty_heading, 1, 0)
        self._empty_subtitle = QLabel("Each file opens in its own tab.")
        self._empty_subtitle.setObjectName("emptySubtitle")
        self._empty_subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self._empty_subtitle, 2, 0, Qt.AlignmentFlag.AlignTop)
        return page

    def _build_empty_page_branding(self) -> QVBoxLayout:
        branding_layout = QVBoxLayout()
        branding_layout.setSpacing(8)
        branding_layout.addStretch(1)
        self._empty_logo = QLabel()
        self._empty_logo.setObjectName("emptyLogo")
        self._empty_logo.setAccessibleName("Logreader turtle")
        logo = application_logo()
        self._empty_logo.setPixmap(logo)
        self._empty_logo.setScaledContents(True)
        if not logo.isNull():
            self._empty_logo.setFixedSize(150, round(150 * logo.height() / logo.width()))
        branding_layout.addWidget(self._empty_logo, 0, Qt.AlignmentFlag.AlignHCenter)
        branding_layout.addSpacing(8)
        brand_row = QHBoxLayout()
        brand_row.setSpacing(8)
        brand_row.addStretch(1)
        self._empty_name_label = QLabel("Logreader")
        name_font = self._empty_name_label.font()
        name_font.setPointSizeF(name_font.pointSizeF() + 8)
        name_font.setBold(True)
        self._empty_name_label.setFont(name_font)
        brand_row.addWidget(self._empty_name_label, 0, Qt.AlignmentFlag.AlignBaseline)
        self._empty_version_label = QLabel(APP_VERSION.removeprefix("Logreader "))
        self._empty_version_label.setObjectName("emptyVersionLabel")
        version_font = self._empty_version_label.font()
        version_font.setPointSizeF(version_font.pointSizeF() + 1)
        self._empty_version_label.setFont(version_font)
        brand_row.addWidget(self._empty_version_label, 0, Qt.AlignmentFlag.AlignBaseline)
        brand_row.addStretch(1)
        branding_layout.addLayout(brand_row)
        branding_layout.addSpacing(16)
        return branding_layout

    @property
    def _document(self) -> DocumentPage | None:
        """The selected page; document callbacks never use this lookup."""
        return self._pages.currentWidget()

    def document_pages(self) -> tuple[DocumentPage, ...]:
        return tuple(self._pages.widget(i) for i in range(self._pages.count()))

    def _select_document(self, page: DocumentPage) -> None:
        self._tabs.setCurrentIndex(self._pages.indexOf(page))

    def _cycle_document(self, step: int) -> None:
        count = self._tabs.count()
        if count > 1:
            self._tabs.setCurrentIndex((self._tabs.currentIndex() + step) % count)

    def _show_tab_menu(self, position) -> None:
        index = self._tabs.tabAt(position)
        if index < 0:
            return
        page = self._pages.widget(index)
        menu = DocumentTabMenu(self.title_menus)
        menu.setStyleSheet(
            "QMenu { min-width: 0; }"
            "QMenu::item { min-width: 160px; }"
        )
        close = menu.addAction("Close tab")
        others = menu.addAction("Close all other tabs")
        right = menu.addAction("Close all tabs to the right")
        others.setEnabled(self._tabs.count() > 1)
        right.setEnabled(index < self._tabs.count() - 1)
        menu.addSeparator()
        reload_file = menu.addAction("Reload file")
        copy_path = menu.addAction("Copy file path")
        show_in_explorer = menu.addAction("Show in File Explorer")

        def update_reload_action() -> None:
            reload_file.setEnabled(not page.session.is_busy)

        update_reload_action()
        busy_connection = page.busy_changed.connect(update_reload_action)
        try:
            selected = menu.exec(self._tabs.mapToGlobal(position))
            # Resolve the document again in case tabs changed while the menu was open.
            index = next((i for i in range(self._pages.count())
                          if self._pages.widget(i) is page), -1)
            if index < 0:
                return
            if selected is close:
                self.close_tab(index)
            elif selected is others:
                self._close_tabs(tuple(other for other in self.document_pages() if other is not page))
            elif selected is right:
                self._close_tabs(self.document_pages()[index + 1:])
            elif selected is reload_file:
                page.reload_file()
            elif selected is copy_path:
                QApplication.clipboard().setText(str(page.session.path))
            elif selected is show_in_explorer:
                self._show_in_file_explorer(page.session.path)
        finally:
            QObject.disconnect(busy_connection)
            menu.deleteLater()

    def _show_in_file_explorer(self, path: Path) -> None:
        if sys.platform == "win32" and os.path.isfile(path):
            explorer = QProcess()
            explorer.setProgram(str(Path(os.environ["SystemRoot"]) / "explorer.exe"))
            # Explorer treats unquoted commas as separators even in paths without spaces.
            explorer.setNativeArguments(f'/select,"{path}"')
            if not explorer.startDetached():
                show_warning(self, "Could not open File Explorer", explorer.errorString(),
                             subject=str(path), icon=FOLDER_PATH,
                             advice="Windows could not start File Explorer. "
                                    "Use Copy file path from the tab menu to locate the file.")
        elif not os.path.isdir(path.parent) or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent))):
            show_warning(self, "Could not open folder", str(path.parent),
                         subject=str(path.parent), icon=FOLDER_PATH, details=False,
                         advice="Check that the folder still exists and you have access to it.")

    def close_tab(self, index: int) -> None:
        if 0 <= index < self._tabs.count():
            self._close_tabs((self._pages.widget(index),))

    def _close_tabs(self, pages: tuple[DocumentPage, ...]) -> None:
        if not self._session_menu.confirm_close(pages):
            return
        closing = set(pages)
        for index in range(self._tabs.count() - 1, -1, -1):
            if self._pages.widget(index) in closing:
                self._remove_tab(index)

    def _remove_tab(self, index: int) -> None:
        """Remove a tab after the close, exit or session replacement was confirmed."""
        page = self._pages.widget(index)
        key = os.path.normcase(str(page.session.path))
        batch = self._analysis_batch
        if batch is not None and page in batch.pages:
            batch.pages.remove(page)
            batch.skipped.discard(page)
            if len(batch.pages) < 2:
                self._analysis_batch = None
        self._documents_by_path.pop(key, None)
        self._pending_file_opens.pop(page, None)
        close_button = self._tabs.tabButton(index, QTabBar.ButtonPosition.RightSide)
        self._tabs.setTabButton(index, QTabBar.ButtonPosition.RightSide, None)
        if close_button is not None:
            close_button.deleteLater()
        # Do not present an intermediate state with mismatched tab/page indexes.
        with QSignalBlocker(self._tabs), QSignalBlocker(self._pages):
            self._pages.removeWidget(page)
            self._tabs.removeTab(index)
        if not self._tabs.count():
            self._file_check_timer.stop()
        self._refresh_tab_labels()
        self._current_document_changed(self._tabs.currentIndex())
        page.dispose()

    def _save_session_on_exit(self) -> None:
        if not self.preferences.reopen_previous_session:
            return
        if self._tabs.count():
            save_previous_session(*self.capture_session())
        elif self._reopened_previous_session:
            # Only discard an empty workspace if we successfully reopened it.
            previous_session_path().unlink(missing_ok=True)

    @Slot()
    def _shutdown_documents(self, *, can_cancel: bool = False) -> bool:
        # Window close, aboutToQuit and the event-loop cleanup can all run.
        if self._shutting_down:
            return True
        self._shutting_down = True
        if (can_cancel and not self.preferences.reopen_previous_session
                and not self._session_menu.confirm_close(self.document_pages())):
            self._shutting_down = False
            return False
        try:
            self._save_session_on_exit()
        except (ValueError, OSError) as error:
            if not self._confirm_exit_failure(error, can_cancel):
                self._shutting_down = False
                return False
        self._scheduler.shutdown()
        while self._tabs.count():
            self._remove_tab(self._tabs.count() - 1)
        return True

    def _confirm_exit_failure(self, error, can_cancel: bool) -> bool:
        count = self._tabs.count()
        if count:
            title = "Could not save session" if can_cancel else "Could not save previous session"
            action = "Close without saving"
            subject = f"{count:,} open tab{'s' if count != 1 else ''}" if can_cancel else "Automatic save"
            message = ("If you close Logreader now, these tabs won’t be saved for the next time you open it."
                       if can_cancel else "These tabs won’t be saved for the next time you open Logreader.")
        else:
            title = "Could not remove previous session"
            action = "Close anyway"
            subject = "Previous session.lrsess"
            message = "All tabs are closed. The previous session may reopen the next time you start Logreader."
        if not can_cancel:
            show_warning(self, title, str(error), subject=subject, icon=SESSION_PATH, advice=with_reason(error, message))
            return True
        return confirm_action(
            self, title, action, icon=ALERT_PATH, target=subject, target_icon=SESSION_PATH, width=488,
            detail="Access denied" if access_denied(error) else str(error), message=message, cancel=Button.Cancel,
        )

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self._shutdown_documents(can_cancel=True):
            event.ignore()
            return
        if self._user_guide is not None:
            self._user_guide.close()
        if self._shortcut_reference is not None:
            self._shortcut_reference.close()
        if self._about_dialog is not None:
            self._about_dialog.close()
        super().closeEvent(event)

    @Slot(int)
    def _current_document_changed(self, index: int) -> None:
        self._pages.setCurrentIndex(index)
        self._tab_strip.setVisible(self._tabs.count() > 0)
        page = self._document
        for page_index in range(self._pages.count()):
            other = self._pages.widget(page_index)
            if other is not page:
                other.set_render_active(False)
        if page is not None:
            page.filter_panel.set_analysis_buttons(self._analyze_button, self._analyze_menu_button)
            page.set_render_active(True)
        else:
            for button in (self._analyze_button, self._analyze_menu_button):
                button.setParent(self.centralWidget())
                button.hide()
        self._workspace.setCurrentWidget(self._pages if page else self._empty_page)
        self._update_file_controls_visibility()
        self._refresh_status()
        self._present_analysis_busy()

        self._update_view_menu()
        self._update_default_actions()

    def _set_window_title(self, title: str) -> None:
        # Qt appends the application display name to native Windows captions
        # unless it is already at the end of the title.
        QApplication.instance().setApplicationDisplayName(title)
        self.setWindowTitle(title)

    @Slot()
    def _update_file_controls_visibility(self) -> None:
        page = self._document
        self._empty_tab_label.setVisible(page is None)
        self._empty_version_label.setVisible(page is None)

    @Slot()
    def _present_document_status(self) -> None:
        page = self.sender()
        self._refresh_tab_status(page)
        batch = self._analysis_batch
        if page is self._document or (batch and page in batch.pages):
            self._refresh_status()

    def _refresh_status(self) -> None:
        page = self._document
        batch = self._analysis_batch
        message = page.active_status_message if page else ""
        if batch and page in batch.pages and not page.results_view.source_active and not page.failure_message:
            message = batch.failure_message() or message
        self.statusBar().showMessage(message)
        self._refresh_loading_status()

    @Slot()
    def _present_loading_status(self) -> None:
        page = self._document
        if page is not None and self.sender() is page.results_view:
            self._refresh_loading_status()

    @Slot()
    def _refresh_loading_status(self) -> None:
        page = self._document
        view = page.results_view if page and not page.results_view.source_active else None
        self._loading_status.setText(view.loading_status if view else "")
        self._loading_opacity.setOpacity(view.loading_fade.currentValue() if view else 1.0)

    @Slot()
    def _check_open_files(self) -> None:
        if self._file_check is not None or self._shutting_down:
            return
        paths = {
            page.session.snapshot_id: page.session.path
            for page in self._documents_by_path.values()
            if page.session.has_document and page.session.file_stat is not None
        }
        if paths:
            self._file_check = FileCheck(paths)
            self._file_check.signals.finished.connect(self._finish_file_check)
            QThreadPool.globalInstance().start(self._file_check)

    @Slot(object)
    def _finish_file_check(self, results: dict[str, os.stat_result | None]) -> None:
        self._file_check = None
        # A tab may have been closed, replaced or reloaded since the check began.
        for page in self._documents_by_path.values():
            session = page.session
            if session.snapshot_id in results and session.update_file_status(results[session.snapshot_id]):
                self._refresh_tab_status(page)

    def _tab_status(self, page: DocumentPage) -> str:
        if page.session.load_phase is LoadPhase.LOADING:
            return " (Queued)" if page.load_queued else " (Loading…)"
        batch = self._analysis_batch
        if page.session.load_phase is LoadPhase.FAILED or (batch and page in batch.skipped):
            return " (Failed)"
        if page.session.phase is AnalysisPhase.ANALYZING:
            return " (…)"
        return ""

    def _refresh_tab_status(self, page: DocumentPage) -> None:
        index = self._pages.indexOf(page)
        if index < 0:
            return
        data = self._tabs.tabData(index)
        if data is None or data.path != page.session.path:
            self._refresh_tab_labels()
            return
        updated = replace(data, status=self._tab_status(page), file_status=page.session.file_status)
        if updated != data:
            self._set_tab_label(index, updated)
        if updated.status != data.status:
            self._tab_strip.refresh()

    def _set_tab_label(self, index: int, data: DocumentTab) -> None:
        self._tabs.setTabData(index, data)
        text = data.label.text + data.status
        self._tabs.setTabText(index, text.replace("&", "&&"))
        notice = ""
        if data.file_status is FileStatus.CHANGED:
            notice = "\nFile changed on disk. Press F5 to reload."
        elif data.file_status is FileStatus.UNAVAILABLE:
            notice = "\nFile unavailable. Showing the last loaded contents."
        self._tabs.setTabToolTip(index, str(data.path) + notice)
        self._tabs.setAccessibleTabName(index, text + notice)
        self._tabs.update(self._tabs.tabRect(index))

    def _refresh_tab_labels(self) -> None:
        pages = [self._pages.widget(index) for index in range(self._tabs.count())]
        paths = [page.session.path for page in pages]
        for index, (page, label) in enumerate(zip(pages, tab_labels(paths), strict=True)):
            path = page.session.path
            self._set_tab_label(index, DocumentTab(path, label, self._tab_status(page), page.session.file_status))
            close = self._tabs.tabButton(index, QTabBar.ButtonPosition.RightSide)
            if close is not None:
                close.setAccessibleName(f"Close {path.name}")
        self._tab_strip.refresh()

    def _apply_interface_palette(self) -> None:
        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Window, COLORS["ui_canvas"])
        palette.setColor(QPalette.ColorRole.WindowText, COLORS["ui_text"])
        palette.setColor(QPalette.ColorRole.Base, COLORS["ui_field"])
        palette.setColor(QPalette.ColorRole.AlternateBase, COLORS["ui_island"])
        palette.setColor(QPalette.ColorRole.Text, COLORS["ui_text"])
        palette.setColor(QPalette.ColorRole.Button, COLORS["ui_button"])
        palette.setColor(QPalette.ColorRole.ButtonText, COLORS["ui_text"])
        palette.setColor(QPalette.ColorRole.Highlight, COLORS["ui_primary"])
        palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
        palette.setColor(QPalette.ColorRole.PlaceholderText, COLORS["ui_muted"])
        palette.setColor(
            QPalette.ColorGroup.Disabled,
            QPalette.ColorRole.Text,
            COLORS["ui_disabled_text"],
        )
        palette.setColor(
            QPalette.ColorGroup.Disabled,
            QPalette.ColorRole.ButtonText,
            COLORS["ui_disabled_text"],
        )
        self.setPalette(palette)

    def build_config(self) -> LogreaderConfig:
        """Build the shared configuration represented by the controls."""

        return self._document.build_config() if self._document else LogreaderConfig()

    def _open_file_directory(self) -> Path:
        page = self._document
        if page is not None and page.session.path is not None:
            folder = page.session.path.parent
            if os.path.isdir(folder):
                return folder
        if self.preferences.remember_recent_files:
            paths = recent_files()
            if paths and os.path.isdir(paths[0].parent):
                return paths[0].parent
        return Path.home()

    def open_file(self) -> None:
        """Prompt for a local log file and stage it for analysis."""

        filenames, _ = QFileDialog.getOpenFileNames(
            self,
            "Open log files",
            str(self._open_file_directory()),
            "Log and text files (*.log *.txt);;All files (*)",
        )
        if filenames:
            self.load_files(filenames)

    def load_file(self, source_path: str | Path) -> bool:
        """Open one path through the shared multi-file pipeline."""
        return self.load_files([source_path])

    def load_files(self, source_paths: Sequence[str | Path]) -> bool:
        """Append new documents in input order and select the first requested one."""
        first = None
        defaults = None
        appearance = None
        default_error = None
        for source_path in source_paths:
            path = _document_path(source_path)
            page = self._documents_by_path.get(os.path.normcase(str(path)))
            if page is None:
                if defaults is None:
                    try:
                        defaults = load_default_profile()
                    except (ValueError, OSError) as error:
                        default_error = str(error)
                        defaults = FilterSnapshot()
                    appearance = self._read_default_appearance()
                page = self._new_document(appearance)
                page.filter_panel.restore_snapshot(defaults)
                page.load_file(path, max_lines_scanned=defaults.max_lines_scanned)
                self._add_document(page)
            else:
                if page.session.load_phase is LoadPhase.FAILED:
                    page.load_file(path)
                self._note_file_open(page)
            if first is None:
                first = page
        if first is not None:
            self._select_document(first)
        if default_error is not None:
            self._show_default_failure("Patterns and options", PROFILE_PATH, default_error)
        return first is not None

    def _show_default_failure(self, title, icon, message):
        show_warning(self, "Could not load defaults", message, subject=title, icon=icon,
                     advice="New files will use the factory settings. "
                            "You can change them in Settings under Defaults for new files.")

    def capture_session(self) -> tuple[tuple[SessionTab, ...], int]:
        """Capture the tabs in display order and the selected index for SessionStore.save."""
        if not self._tabs.count():
            raise ValueError("Open a file before saving a session.")
        tabs = tuple(page.capture_session_tab() for page in self.document_pages())
        return tabs, self._tabs.currentIndex()

    @staticmethod
    def validate_session(session: SavedSession | dict) -> SavedSession:
        if not isinstance(session, SavedSession):
            session = SavedSession.from_dict(session)
        # Apply the same path resolution as Open file, then recheck uniqueness.
        return replace(session, tabs=tuple(
            replace(tab, path=_document_path(tab.path)) for tab in session.tabs
        ))

    def _reopen_previous_session(self) -> None:
        try:
            path = previous_session_path()
            if path.is_file():
                self.restore_session(SessionStore.load(path), record_recent=False)
                # The next automatic save will omit tabs the user closes individually.
                for page in self.document_pages():
                    page.mark_bookmarks_saved(())
                self._reopened_previous_session = True
        except (ValueError, OSError, RuntimeError) as error:
            show_warning(self, "Could not reopen previous session", str(error), subject="Previous session",
                         icon=SESSION_PATH, advice=session_advice(error, previous=True))

    def restore_session(self, session: SavedSession | dict, *, record_recent: bool = True) -> None:
        """Prepare the saved tabs before disposing the workspace they will replace."""
        session = self.validate_session(session)
        appearance = self._read_default_appearance()
        pages = []
        try:
            for tab in session.tabs:
                page = self._new_document(appearance)
                pages.append(page)
                page.restore_session_tab(tab)
        except Exception:
            for page in pages:
                page.dispose()
            raise

        while self._tabs.count():
            self._remove_tab(self._tabs.count() - 1)
        for page in pages:
            self._add_document(page, record_recent=record_recent)
        self._tabs.setCurrentIndex(session.selected_tab)

    def _note_file_open(self, page: DocumentPage) -> None:
        if not self.preferences.remember_recent_files:
            return
        # Rank by the open request, even if a later file finishes loading first.
        self._last_open_time = max(time_ns(), self._last_open_time + 1)
        if page.session.has_document:
            record_recent_file(page.session.path, self._last_open_time)
        else:
            self._pending_file_opens[page] = self._last_open_time

    @Slot()
    def _finish_file_open(self) -> None:
        page = self.sender()
        if page not in self._pending_file_opens:
            return
        if page.session.has_document:
            opened = self._pending_file_opens.pop(page)
            record_recent_file(page.session.path, opened if opened is not None else time_ns())
        else:
            # An unavailable file can be retried later from the same tab.
            self._pending_file_opens[page] = None

    def _read_default_appearance(self) -> AppearanceSettings | None:
        try:
            return load_default_appearance()
        except (ValueError, OSError) as error:
            self._show_default_failure(APPEARANCE_MENU_TITLE, ZOOM_PATH, str(error))
            return None

    def _new_document(self, appearance: AppearanceSettings | None) -> DocumentPage:
        page = DocumentPage(
            self._pages, scheduler=self._scheduler,
            analyze_on_open=self.preferences.analyze_on_open,
            show_performance=self._show_performance, claim_replacement=self._claim_replacement,
        )
        page.set_render_active(False)
        if appearance is not None:
            page.results_view.set_default_appearance(appearance)
        # Discard measurements cached before the filters inherited the window style.
        # A slow load can otherwise expose the taller layout on the first paint.
        for layout in reversed(page.filter_panel.findChildren(QLayout)):
            layout.invalidate()
        page.controls_layout.invalidate()
        page.layout().invalidate()
        return page

    def _add_document(self, page: DocumentPage, *, record_recent: bool = True) -> None:
        path = page.session.path
        page.load_finished.connect(self._finish_file_open)
        if record_recent:
            self._note_file_open(page)
        page.status_changed.connect(self._present_document_status)
        page.results_view.loading_status_changed.connect(self._present_loading_status)
        page.results_view.loading_fade.valueChanged.connect(self._refresh_loading_status)
        page.results_view.maximized_changed.connect(self._update_view_menu)
        page.results_view.view_options_changed.connect(self._update_view_menu)
        page.results_view.view_state_changed.connect(self._refresh_loading_status)
        page.results_view.results_prepared.connect(self._session_menu.update_state)
        page.busy_changed.connect(self._present_analysis_busy)
        page.analysis_requested.connect(self._reset_analysis_batch)
        page.profile_state_changed.connect(self._profiles_menu.update_state)
        page.replace_file_requested.connect(self._choose_replacement)
        page.filters_invalid.connect(self._present_filter_error)
        page.analysis_failed.connect(self._present_analysis_failure)
        page.analysis_finished.connect(self.analysis_finished.emit)
        self._documents_by_path[os.path.normcase(str(path))] = page
        self._pages.addWidget(page)
        # Keep the neutral target eligible when Qt restores focus on tab return.
        page.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        page.setFocus(Qt.FocusReason.OtherFocusReason)
        index = self._tabs.addTab(path.name)
        if index == 0:
            self._file_check_timer.start()
        close_button = TabCloseButton(self._tabs)
        close_button.clicked.connect(
            lambda _checked=False, document=page: self.close_tab(self._pages.indexOf(document))
        )
        self._tabs.setTabButton(index, QTabBar.ButtonPosition.RightSide, close_button)
        self._refresh_tab_labels()
        self._present_analysis_busy()

    @Slot()
    def _choose_replacement(self) -> None:
        page = self.sender()
        if not page.unavailable_session_file:
            return
        expected = page.session.path
        generation = page.session.request_generation
        filename, _ = QFileDialog.getOpenFileName(
            self, "Replace file", str(expected.parent), "Log and text files (*.log *.txt);;All files (*)",
        )
        # The native picker can process a tab close or another restore.
        if not filename or self._documents_by_path.get(os.path.normcase(str(expected))) is not page:
            return
        if not page.unavailable_session_file or page.session.request_generation != generation:
            return
        path = _document_path(filename)
        owner = self._documents_by_path.get(os.path.normcase(str(path)))
        if owner is not None and owner is not page:
            page.file_warning.set_replacement(path, ALREADY_OPEN)
            return
        page.try_replacement(path)
        self._note_file_open(page)

    def _claim_replacement(self, page: DocumentPage, path: Path) -> bool:
        """Rekey a successfully read file on the GUI thread, just before its page commits it."""
        old_key = os.path.normcase(str(page.session.path))
        new_key = os.path.normcase(str(path))
        if self._documents_by_path.get(old_key) is not page or new_key in self._documents_by_path:
            return False
        del self._documents_by_path[old_key]
        self._documents_by_path[new_key] = page
        return True

    def analyze_current(self) -> None:
        """Dispatch Analyze to the document owning the controls and results."""
        if self._document is not None:
            self._document.analyze()

    @Slot()
    def _reset_analysis_batch(self) -> None:
        batch = self._analysis_batch
        if batch and self.sender() in batch.pages:
            self._analysis_batch = None
            for page in batch.skipped:
                self._refresh_tab_status(page)
            self._refresh_status()

    @Slot(bool)
    def analyze_all(self, use_current_filters: bool) -> None:
        current = self._document
        if current is None or not self._analyze_menu_button.isEnabled():
            return
        pages = [self._pages.widget(i) for i in range(self._pages.count())]
        pages.remove(current)
        pages.insert(0, current)
        shared = None
        if use_current_filters:
            shared = current.capture_analysis_config()
            if shared is None:
                return
        batch = AnalysisBatch(pages)
        for page in pages:
            if page.unavailable_session_file:
                batch.skipped.add(page)
                continue
            borrowed = shared is not None and page is not current
            if borrowed:
                config = page.filter_panel.build_config(patterns_from=shared)
            else:
                config = shared or page.capture_analysis_config()
            if config is None:
                batch.skipped.add(page)
                continue
            page.results_view.set_source_active(False)
            page.analyze_config(config, borrowed_filters=borrowed)
        self._analysis_batch = batch
        for page in batch.skipped:
            self._refresh_tab_status(page)
        self._refresh_status()
        self._present_analysis_busy()

    @Slot()
    def _present_analysis_busy(self) -> None:
        page = self._document
        busy = page is not None and page.session.is_busy
        available = page is not None and page.session.path is not None and not busy and not page.unavailable_session_file
        batch = self._analysis_batch
        running = batch is not None and batch.pending
        self._analyze_button.setEnabled(available and not (running and page in batch.pages))
        self._analyze_menu_button.setEnabled(available and self._tabs.count() > 1 and not running)
        if (page is not None and page.busy_visible and not page.analysis_queued
                and page.session.phase is not AnalysisPhase.RENDERING):
            self.setCursor(Qt.CursorShape.WaitCursor)
        else:
            self.unsetCursor()
        self._session_menu.update_state()
        if hasattr(self, "_profiles_menu"):
            self._profiles_menu.update_state()

    @Slot(object)
    def _present_filter_error(self, error) -> None:
        if self.sender() is not self._document:
            return
        cause = error.__cause__
        if isinstance(cause, re.error):
            advice = regex_advice(cause)
            show_warning(self, "Invalid filters", str(error), icon=REGEX_PATH,
                         subject=cause.pattern or "Regex matches",
                         advice=f"{advice} Check Regex matches, then analyze again.")
        else:
            show_warning(self, "Invalid filters", str(error), icon=PROFILE_PATH, subject="Patterns and options",
                         advice="Review the patterns and options for this tab, then analyze again.")

    @Slot(str)
    def _present_analysis_failure(self, message: str) -> None:
        page = self.sender()
        if page is self._document:
            show_warning(self, "Analysis failed", message, subject=page.session.path.name,
                         advice="Analysis stopped before the results were ready. Try analyzing the file again.")


def main(argv: Sequence[str] | None = None) -> int:
    """Run the PySide6 desktop application."""

    arguments = list(argv) if argv is not None else sys.argv
    parser = argparse.ArgumentParser(description="Inspect log files for errors and context.")
    parser.add_argument(
        "-p", "--performance", action="store_true",
        help="Show analysis and rendering timings in the status bar.",
    )
    # Match our flags exactly: argparse would otherwise interpret Qt's
    # single-dash options such as -platform as a use of the -p short flag.
    app_flags = {"-p", "--performance", "-h", "--help"}
    options = parser.parse_args([arg for arg in arguments[1:] if arg in app_flags])
    qt_arguments = [arg for arg in arguments[1:] if arg not in app_flags]
    set_windows_app_id()
    app = QApplication(arguments[:1] + qt_arguments)
    app.setApplicationName("Logreader")
    app.setApplicationDisplayName("Logreader")
    app.setWindowIcon(application_icon())
    window = LogreaderWindow(show_performance=options.performance)
    window.show()
    try:
        return app.exec()
    finally:
        window._shutdown_documents()
        # Keep Qt alive until cooperative workers return, including on Quit.
        QThreadPool.globalInstance().waitForDone()


if __name__ == "__main__":
    raise SystemExit(main())
