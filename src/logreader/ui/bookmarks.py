"""Session bookmarks identified by source location, with a shared navigation strip."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import TYPE_CHECKING

from PySide6.QtCore import (
    QEvent,
    QObject,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QCursor,
    QHoverEvent,
    QPainter,
    QPainterPath,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyleOptionTab,
    QStylePainter,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from ..session_snapshot import BookmarkSnapshot
from .dialog_icons import ALERT_PATH, BOOKMARK_PATH, NOTE_PATH
from .dialog_widgets import ElidedLabel, file_line, label, preview
from .dialogs import ActionDialog, ConfirmationDialog
from .menu_icons import DELETE_PATH, NAME_TAG_PATH, menu_icon, stroke
from .results.results_model import ResultLocation, SourceLocation
from .theme import (
    THEME_COLORS,
    ResultRowHeading,
    configure_action_button,
    paint_result_divider,
)
from .tip_icons import LIST_PATH
from .tooltips import TipLine, set_tip, show_tip
from .widgets.input_menus import InputContextMenu
from .widgets.menu_style import style_checkbox_menu, style_menu

if TYPE_CHECKING:
    from .results.results_view import ResultsView


class BookmarkCaptureError(ValueError):
    def __init__(self, line: int):
        super().__init__(f"Could not capture bookmark on line {line:,}")
        self.line = line


@dataclass(slots=True)
class Bookmark:
    location: ResultLocation | SourceLocation
    name: str
    converted: bool = False
    convert_when_shown: bool = False
    note: str = ""
    # Retain the original evidence when there is no verified source line to hash.
    unresolved_sha256: str | None = None

    @property
    def source_only(self) -> bool:
        return isinstance(self.location, SourceLocation) or self.converted

    @property
    def note_preview(self) -> str:
        preview = " ".join(self.note.split())
        if len(preview) <= 160:
            return preview
        shortened = preview[:159]
        if not (shortened[-1].isspace() or preview[159].isspace()):
            boundary = shortened.rfind(" ")
            if boundary >= 80:
                shortened = shortened[:boundary]
        return shortened.rstrip() + "…"


class BookmarkNoteIcon(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(17, 12)
        self.setAccessibleName("Has note")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.color = QColor(THEME_COLORS["bookmark_note"])

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        note = QPainterPath()
        note.setFillRule(Qt.FillRule.OddEvenFill)
        note.moveTo(2.5, 0)
        note.lineTo(10.5, 0)
        note.quadTo(12, 0, 12, 1.5)
        note.lineTo(12, 7)
        note.lineTo(8, 7)
        note.lineTo(8, 11)
        note.lineTo(2.5, 11)
        note.quadTo(1, 11, 1, 9.5)
        note.lineTo(1, 1.5)
        note.quadTo(1, 0, 2.5, 0)
        note.closeSubpath()
        note.moveTo(9, 8)
        note.lineTo(12, 8)
        note.lineTo(9, 11)
        note.closeSubpath()
        for y, width in ((3, 7), (5, 5)):
            note.addRect(QRectF(3, y, width, 1))
        painter.fillPath(note, self.color)
        painter.end()


class BookmarkNameDialog(ActionDialog):
    def __init__(self, title, name, parent=None, *, filename="", line=None, excerpt=None):
        action = title.removesuffix(" bookmark")
        super().__init__(title, parent, BOOKMARK_PATH if action == "Add" else NAME_TAG_PATH)
        self.setFixedWidth(480)
        context = QVBoxLayout()
        context.setSpacing(8)
        if filename:
            context.addLayout(file_line(filename))
        if excerpt is not None:
            context.addWidget(preview(excerpt, line=line))
        elif line is not None:
            context.addWidget(label(f"Line {line:,}", "detail"))
        if context.count():
            self.body_layout.addLayout(context)
        self.editor = self.add_name_field("Bookmark name", name)
        if line is not None:
            self.editor.setPlaceholderText(f"Line {line:,}")
        InputContextMenu(self.editor, undo=True)
        button = QDialogButtonBox.StandardButton
        self.set_buttons(button.Ok | button.Cancel, default=button.Ok)
        self.buttons.button(button.Ok).setText(action)


class BookmarkNotesDialog(ActionDialog):
    def __init__(self, bookmark: Bookmark, source: SourceLocation, parent=None, *, filename="") -> None:
        super().__init__("Bookmark note", parent, NOTE_PATH, resizable=True)
        self.setObjectName("bookmarkNotesDialog")
        self.resize(548, 416)
        self.setMinimumSize(360, 260)
        line = f"Line {source.line:,}"
        context = QVBoxLayout()
        context.setSpacing(6)
        heading = QHBoxLayout()
        heading.addWidget(ElidedLabel(bookmark.name, "strong"), 1)
        if bookmark.name != line:
            heading.addWidget(label(line, "detail"))
        context.addLayout(heading)
        if filename:
            context.addLayout(file_line(filename))
        self.body_layout.addLayout(context)
        self.editor = QPlainTextEdit(self)
        self.editor.setObjectName("bookmarkNoteEditor")
        self.editor.setAccessibleName("Bookmark note")
        self.editor.setPlaceholderText("Write a note…")
        self.editor.setTabChangesFocus(True)
        self.editor.setPlainText(bookmark.note)
        self.body_layout.addWidget(self.editor, 1)
        button = QDialogButtonBox.StandardButton
        self.set_buttons(button.Save | button.Cancel, default=button.Save)
        self.editor.setFocus()


class BookmarkDeletionDialog(ConfirmationDialog):
    def __init__(self, bookmark: Bookmark, source: SourceLocation, parent=None, *, note_only=False, filename=""):
        line = f"Line {source.line:,}"
        detail = " · ".join(part for part in (filename, line if bookmark.name != line else "") if part)
        action = "Delete"
        message = ""
        if note_only:
            action = "Delete note"
            message = f"The bookmark will stay on line {source.line:,}."
        elif bookmark.note:
            action = "Delete bookmark and note"
            message = "The note will also be deleted."
        super().__init__(
            parent, "Delete note" if note_only else "Delete bookmark", action,
            icon=DELETE_PATH, target=bookmark.name, target_icon=BOOKMARK_PATH, detail=detail, message=message,
        )
        if bookmark.note:
            self.body_layout.insertWidget(1, preview(bookmark.note_preview))


class BookmarkStrip(QTabBar):
    activated = Signal(object)
    rename_requested = Signal(object)
    remove_requested = Signal(object)
    menu_requested = Signal(object, object)

    def __init__(self, parent=None) -> None:
        self._pressed_index = -1
        self._tooltip_source = None
        self.tips: dict[SourceLocation, tuple[TipLine, ...]] = {}
        super().__init__(parent)
        self.setObjectName("bookmarkStrip")
        self.setAccessibleName("Bookmarks")
        self.setExpanding(False)
        self.setUsesScrollButtons(True)
        self.setElideMode(Qt.TextElideMode.ElideRight)
        self.setDrawBase(False)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setStyleSheet(
            f"QTabBar#bookmarkStrip {{ background: {THEME_COLORS['ui_canvas']}; }}"
            "QTabBar#bookmarkStrip::tab {"
            f" background: {THEME_COLORS['ui_canvas']};"
            " border: none; border-radius: 0;"
            " padding: 6px 9px 7px; margin: 0; max-width: 200px; }"
            "QTabBar#bookmarkStrip::tab:hover, QTabBar#bookmarkStrip::tab:focus {"
            f" background: {THEME_COLORS['bookmark_hover']}; }}"
            "QTabBar#bookmarkStrip::tab:pressed {"
            f" background: {THEME_COLORS['bookmark_pressed']}; }}"
            "QTabBar#bookmarkStrip::tab:disabled {"
            f" color: {THEME_COLORS['muted']}; }}"
            "QTabBar#bookmarkStrip QToolButton {"
            f" color: {THEME_COLORS['bookmark_action']};"
            f" background: {THEME_COLORS['ui_canvas']};"
            " border: none; border-radius: 0; }"
            "QTabBar#bookmarkStrip QToolButton:hover {"
            f" background: {THEME_COLORS['bookmark_hover']}; }}"
            "QTabBar#bookmarkStrip QToolButton:pressed {"
            f" background: {THEME_COLORS['bookmark_pressed']}; }}"
        )
        hold_ms, fade_ms = 800, 350
        self._highlight = QVariantAnimation(self)
        self._highlight.setDuration(hold_ms + fade_ms)
        self._highlight.setStartValue(1.0)
        self._highlight.setKeyValueAt(hold_ms / self._highlight.duration(), 1.0)
        self._highlight.setEndValue(0.0)
        self._highlight.valueChanged.connect(lambda: self.update(self.tabRect(self.currentIndex())))
        self.currentChanged.connect(self._highlight.stop)
        # currentChanged alone would not navigate when clicking the same tab again.
        self.tabBarClicked.connect(self._activate)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._context_menu)
        self.hide()

    def highlight_current(self) -> None:
        self._highlight.stop()
        self._highlight.start()
        self.update(self.tabRect(self.currentIndex()))

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QStylePainter(self)
        if self._highlight.state() == QVariantAnimation.State.Running:
            self._paint_highlight(painter)

        first = max(1, self.tabAt(event.rect().topLeft()))
        for index in range(first, self.count()):
            x = self.tabRect(index).left()
            if x > event.rect().right():
                break
            if x > 0:
                paint_result_divider(painter, x)
        painter.end()

    def _paint_highlight(self, painter: QStylePainter) -> None:
        option = QStyleOptionTab()
        self.initStyleOption(option, self.currentIndex())
        rect = option.rect
        # Fade over the normal or hovered background, keeping the text fully opaque.
        painter.drawControl(QStyle.ControlElement.CE_TabBarTabShape, option)
        painter.setOpacity(self._highlight.currentValue())
        if not option.state & QStyle.StateFlag.State_Sunken:
            painter.fillRect(rect, QColor(THEME_COLORS["bookmark_selected"]))
        # A stylesheet border blends the underline's edges at fractional display scales.
        painter.fillRect(rect.left(), rect.bottom() - 1, rect.width(), 2, QColor(THEME_COLORS["bookmark_accent"]))
        painter.setOpacity(1.0)
        painter.drawControl(QStyle.ControlElement.CE_TabBarTabLabel, option)

    def initStyleOption(self, option, index: int) -> None:  # noqa: N802
        super().initStyleOption(option, index)
        if (index == self._pressed_index and self.isTabEnabled(index)
                and option.state & QStyle.StateFlag.State_MouseOver
                and QApplication.mouseButtons() & Qt.MouseButton.LeftButton):
            option.state |= QStyle.StateFlag.State_Sunken

    def mousePressEvent(self, event) -> None:  # noqa: N802
        # QTabBar emits tabBarClicked for right-clicks as well as left-clicks.
        # Let context-menu events handle other buttons without activating a tab.
        if event.button() != Qt.MouseButton.LeftButton:
            event.accept()
            return
        self._pressed_index = self.tabAt(event.position().toPoint())
        super().mousePressEvent(event)
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._pressed_index = -1
        super().mouseReleaseEvent(event)
        self.update()
        source = self._tooltip_source
        self._tooltip_source = None
        if source is not None and self.tabData(self.tabAt(event.position().toPoint())) == source:
            self.show_tooltip(source)

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            index = self.tabAt(event.pos())
            if index >= 0 and (rows := self.tips.get(self.tabData(index))):
                show_tip(self, rows, self.tabRect(index))
                return True
        return super().event(event)

    def show_tooltip(self, source: SourceLocation) -> None:
        # Qt dismisses tooltips on mouse release, so wait until the click ends.
        if QApplication.mouseButtons() & Qt.MouseButton.LeftButton:
            self._tooltip_source = source
            return
        for index in range(self.count()):
            if self.tabData(index) == source:
                show_tip(self, self.tips[source], self.tabRect(index))
                break

    def _activate(self, index: int) -> None:
        if index >= 0 and self.isTabEnabled(index):
            self.activated.emit(self.tabData(index))

    def set_note_icon(self, index: int, has_note: bool) -> None:
        icon = self.tabButton(index, QTabBar.ButtonPosition.RightSide)
        if has_note:
            if icon is None:
                icon = BookmarkNoteIcon(self)
                self.setTabButton(index, QTabBar.ButtonPosition.RightSide, icon)
            icon.color = QColor(THEME_COLORS["bookmark_note"] if self.isTabEnabled(index)
                                else THEME_COLORS["muted"])
            icon.update()
        elif icon is not None:
            self.setTabButton(index, QTabBar.ButtonPosition.RightSide, None)
            icon.deleteLater()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._activate(self.currentIndex())
            event.accept()
            return
        super().keyPressEvent(event)

    def _context_menu(self, point) -> None:
        index = self.tabAt(point)
        if index < 0:
            return
        source = self.tabData(index)
        menu = QMenu(self)
        style_menu(menu)
        menu.addAction("Rename bookmark", lambda: self.rename_requested.emit(source))
        menu.addAction("Delete bookmark", lambda: self.remove_requested.emit(source))
        self.menu_requested.emit(menu, source)
        menu.exec(self.mapToGlobal(point))
        menu.deleteLater()
        # Popup menus can swallow hover-leave events while the pointer moves away.
        position = self.mapFromGlobal(QCursor.pos())
        event_type = QEvent.Type.HoverMove if self.rect().contains(position) else QEvent.Type.HoverLeave
        QApplication.sendEvent(self, QHoverEvent(event_type, QPointF(position),
                                                QPointF(QCursor.pos()), QPointF(point)))
        self._pressed_index = -1
        self.update()


class BookmarkBar(QWidget):
    def __init__(self, parent) -> None:
        super().__init__(parent)
        self.setObjectName("bookmarkBar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(36, 0, 0, 1)
        layout.setSpacing(0)
        self.heading = ResultRowHeading("Bookmarks", self)
        layout.addWidget(self.heading, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addSpacing(6)
        self.strip = BookmarkStrip(self)
        layout.addWidget(self.strip, 1)
        self.reorder_button = QPushButton("Reorder", self)
        self.reorder_button.setObjectName("reorderBookmarks")
        self.reorder_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        arrows = QPainterPath()
        stroke(arrows, (1, 4), (13, 4))
        stroke(arrows, (10, 1), (13, 4), (10, 7))
        stroke(arrows, (13, 10), (1, 10))
        stroke(arrows, (4, 7), (1, 10), (4, 13))
        icon = menu_icon(arrows, width=18, enabled_color=THEME_COLORS["bookmark_action"], stroke_width=1.35)
        self.reorder_button.setIcon(icon)
        self.reorder_button.setIconSize(QSize(18, 16))
        set_tip(self.reorder_button, "Sort bookmarks by source line", LIST_PATH)
        configure_action_button(self.reorder_button)
        self.reorder_button.setStyleSheet(
            "QPushButton#reorderBookmarks {"
            f" color: {THEME_COLORS['bookmark_action']}; background: {THEME_COLORS['ui_canvas']};"
            " border: none; border-radius: 0; min-height: 0; padding: 0 11px 1px; }"
            "QPushButton#reorderBookmarks:hover, QPushButton#reorderBookmarks:focus {"
            f" color: {THEME_COLORS['ui_text']};"
            f" background: {THEME_COLORS['bookmark_hover']}; }}"
            "QPushButton#reorderBookmarks:pressed {"
            f" background: {THEME_COLORS['bookmark_pressed']}; }}"
            "QPushButton#reorderBookmarks:disabled {"
            f" color: {THEME_COLORS['ui_disabled_text']}; }}"
        )
        layout.addWidget(self.reorder_button)
        self.hide()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(THEME_COLORS["ui_canvas"]))
        painter.fillRect(0, self.height() - 1, self.width(), 1, QColor(THEME_COLORS["ui_border"]))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(11.5, (self.height() - 1) / 2 - 7)
        painter.fillPath(BOOKMARK_PATH, QColor(THEME_COLORS["bookmark_accent"]))
        painter.end()


class ResultsBookmarks(QObject):
    def __init__(self, view: ResultsView) -> None:
        super().__init__(view)
        self.view = view
        self.filename = ""
        self.items: dict[SourceLocation, Bookmark] = {}
        self.bar = BookmarkBar(view)
        self.strip = self.bar.strip
        self._edit_actions = QActionGroup(self)
        self._edit_actions.setExclusive(False)
        self.reorder_button = self.bar.reorder_button
        self.reorder_button.clicked.connect(self.reorder)
        self.strip.activated.connect(self.activate)
        self.strip.rename_requested.connect(self.rename)
        self.strip.remove_requested.connect(self.request_remove)
        self.strip.menu_requested.connect(self._add_extra_menu_actions)

    def set_editing_enabled(self, enabled: bool) -> None:
        self._edit_actions.setEnabled(enabled)
        self.reorder_button.setEnabled(enabled)

    def _retained(self, source: SourceLocation) -> bool:
        source_view = self.view.source_view
        return (source.snapshot_id == self.view._snapshot_id and
                source_view.first_line <= source.line <= source_view.total_line_count)

    def _line_digest(self, source: SourceLocation) -> str | None:
        if not self._retained(source):
            return None
        view = self.view.source_view
        text = view.lines[source.line - view.first_line]
        return sha256(text.encode("utf-8")).hexdigest()

    def capture(self) -> tuple[BookmarkSnapshot, ...]:
        records = []
        for source, bookmark in self.items.items():
            digest = bookmark.unresolved_sha256 or self._line_digest(source)
            if digest is None:
                raise BookmarkCaptureError(source.line)
            location = bookmark.location
            records.append(BookmarkSnapshot(
                line=source.line, line_sha256=digest, name=bookmark.name, note=bookmark.note,
                category=location.category if isinstance(location, ResultLocation) else None,
                converted=bookmark.converted, convert_when_shown=bookmark.convert_when_shown,
            ))
        return tuple(records)

    def restore(self, records: tuple[BookmarkSnapshot, ...]) -> None:
        self.items.clear()
        while self.strip.count():
            self.strip.removeTab(self.strip.count() - 1)
        for record in records:
            source = SourceLocation(self.view._snapshot_id, record.line)
            verified = self._line_digest(source) == record.line_sha256
            self.items[source] = Bookmark(
                location=ResultLocation(source, record.category) if record.category is not None else source,
                name=record.name, note=record.note, converted=record.converted,
                convert_when_shown=record.convert_when_shown,
                unresolved_sha256=None if verified else record.line_sha256,
            )
        self.refresh()

    @staticmethod
    def _name(name: str, source: SourceLocation) -> str:
        return name.strip() or f"Line {source.line:,}"

    def add(self, location: ResultLocation | SourceLocation, name: str) -> bool:
        source = location.source if isinstance(location, ResultLocation) else location
        model = self.view.model
        if not self._retained(source) or source in self.items:
            return False
        if isinstance(location, ResultLocation) and (
                not self.view.results_ready or model is None or model.resolve(location) is None):
            return False
        self.items[source] = Bookmark(location, self._name(name, source))
        self.refresh()
        self._select(source)
        self.strip.highlight_current()
        return True

    def _prompt_name(self, title: str, name: str, source: SourceLocation) -> tuple[str, bool]:
        excerpt = None
        bookmark = self.items.get(source)
        if self._retained(source) and (bookmark is None or bookmark.unresolved_sha256 is None):
            view = self.view.source_view
            excerpt = view.lines[source.line - view.first_line][:512]
        dialog = BookmarkNameDialog(title, name, self.view, filename=self.filename, line=source.line, excerpt=excerpt)
        try:
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
            return dialog.editor.text(), accepted
        finally:
            dialog.deleteLater()

    def prompt(self, location: ResultLocation | SourceLocation) -> None:
        source = location.source if isinstance(location, ResultLocation) else location
        if source in self.items:
            self.rename(source)
            return
        name, accepted = self._prompt_name("Add bookmark", f"Line {source.line:,}", source)
        if accepted:
            # A modal dialog can process a completed load/render in the meantime.
            self.add(location, name)

    def rename(self, source: SourceLocation) -> None:
        bookmark = self.items.get(source)
        if bookmark is None:
            return
        name, accepted = self._prompt_name("Rename bookmark", bookmark.name, source)
        if accepted and self.items.get(source) is bookmark:
            bookmark.name = self._name(name, source)
            self.refresh()

    def edit_notes(self, source: SourceLocation) -> None:
        bookmark = self.items.get(source)
        if bookmark is None:
            return
        dialog = BookmarkNotesDialog(bookmark, source, self.view, filename=self.filename)
        if dialog.exec() == QDialog.DialogCode.Accepted and self.items.get(source) is bookmark:
            note = dialog.editor.toPlainText()
            if not note.strip() and bookmark.note:
                self.delete_note(source)
            else:
                bookmark.note = note if note.strip() else ""
                self.refresh()
        dialog.deleteLater()

    def delete_note(self, source: SourceLocation) -> None:
        bookmark = self.items.get(source)
        if (bookmark is not None and bookmark.note
                and self._confirm_deletion(source, bookmark, note_only=True)
                and self.items.get(source) is bookmark):
            bookmark.note = ""
            self.refresh()

    def request_remove(self, source: SourceLocation) -> None:
        bookmark = self.items.get(source)
        if (bookmark is not None and self._confirm_deletion(source, bookmark)
                and self.items.get(source) is bookmark):
            self.remove(source)

    def _confirm_deletion(self, source: SourceLocation, bookmark: Bookmark, *, note_only=False) -> bool:
        dialog = BookmarkDeletionDialog(bookmark, source, self.view, note_only=note_only, filename=self.filename)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        dialog.deleteLater()
        return accepted

    def remove(self, source: SourceLocation) -> None:
        if self.items.pop(source, None) is not None:
            self.refresh()

    def clear(self) -> None:
        # A menu left open across a reload still targets the previous snapshot.
        popup = QApplication.activePopupWidget()
        if isinstance(popup, QMenu) and any(a.actionGroup() is self._edit_actions for a in popup.actions()):
            popup.close()
        had_bookmarks = bool(self.items)
        self.items.clear()
        self.refresh()
        if had_bookmarks:
            self.view.bookmarks_cleared.emit()

    def add_menu_actions(self, menu: QMenu, location: ResultLocation | SourceLocation) -> None:
        style_menu(menu)
        source = location.source if isinstance(location, ResultLocation) else location
        bookmark = self.items.get(source)
        if bookmark is not None and bookmark.unresolved_sha256 is not None:
            menu.addAction("Unresolved bookmark on this line").setEnabled(False)
        elif bookmark is not None:
            menu.addAction("Rename bookmark", lambda: self.rename(source))
            menu.addAction("Delete bookmark", lambda: self.request_remove(source))
            self._add_extra_menu_actions(menu, source)
        else:
            add = menu.addAction("Add bookmark", lambda: self.prompt(location))
            self._edit_actions.addAction(add)

    def _add_extra_menu_actions(self, menu: QMenu, source: SourceLocation) -> None:
        style_menu(menu)
        bookmark = self.items.get(source)
        if bookmark is None:
            return
        # Both the strip and the line menus supply Rename and Delete last.
        rename, remove = menu.actions()[-2:]
        self._edit_actions.addAction(rename)
        self._edit_actions.addAction(remove)
        notes = QAction("Open note" if bookmark.note else "Add note", menu)
        self._edit_actions.addAction(notes)
        notes.triggered.connect(lambda: self.edit_notes(source))
        menu.insertAction(rename, notes)
        if bookmark.note:
            delete = QAction("Delete note", menu)
            self._edit_actions.addAction(delete)
            delete.triggered.connect(lambda: self.delete_note(source))
            menu.insertAction(rename, delete)
        menu.insertSeparator(rename)
        self._add_conversion_action(menu, source)

    def _add_conversion_action(self, menu: QMenu, source: SourceLocation) -> None:
        bookmark = self.items.get(source)
        if bookmark is None or not isinstance(bookmark.location, SourceLocation):
            return
        menu.addSeparator()
        action = menu.addAction("Convert when shown in results")
        self._edit_actions.addAction(action)
        action.setCheckable(True)
        action.setChecked(bookmark.convert_when_shown)
        style_checkbox_menu(menu, action)
        action.setProperty("keepMenuOpen", True)
        action.toggled.connect(lambda enabled: self._set_convert_when_shown(source, bookmark, enabled))
        menu.installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if isinstance(watched, QMenu):
            action = None
            if event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
                action = watched.actionAt(event.position().toPoint())
            elif event.type() == QEvent.Type.KeyPress and event.key() in (
                    Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
                action = watched.activeAction()
            if action is not None and action.isEnabled() and action.property("keepMenuOpen"):
                action.trigger()
                return True
        return super().eventFilter(watched, event)

    def _set_convert_when_shown(self, source: SourceLocation, bookmark: Bookmark, enabled: bool) -> None:
        if self.items.get(source) is bookmark and isinstance(bookmark.location, SourceLocation):
            bookmark.convert_when_shown = enabled
            self.refresh()

    def reorder(self) -> None:
        self.items = dict(sorted(self.items.items(), key=lambda item: item[0].line))
        for destination, source in enumerate(self.items):
            current = next(index for index in range(self.strip.count())
                           if self.strip.tabData(index) == source)
            if current != destination:
                self.strip.moveTab(current, destination)
        self.refresh()

    def _select(self, source: SourceLocation) -> None:
        for index in range(self.strip.count()):
            if self.strip.tabData(index) == source:
                self.strip.setCurrentIndex(index)
                break

    def activate(self, source: SourceLocation) -> None:
        bookmark = self.items.get(source)
        if bookmark is None:
            return
        if bookmark.unresolved_sha256 is not None:
            self.strip.show_tooltip(source)
            return
        if not self._retained(source):
            return
        if self.view.source_active:
            self.view.source_view.go_to_line(source.line, highlight=False, center=True)
        elif bookmark.source_only:
            self.strip.show_tooltip(source)
            return
        elif not self.view.results_ready:
            return
        elif not self.view.show_result_location(bookmark.location):
            self.refresh()
            self.strip.show_tooltip(source)
            return
        if self.view.source_active:
            self.view.source_view._use_viewport_anchor()
        self._select(source)
        self.strip.highlight_current()
        self.view.focus_editor()

    def refresh(self) -> None:
        model = self.view.model
        if not self.view.results_ready or model is None or not model.ready:
            model = None
        blocks = {}
        selected = self.strip.tabData(self.strip.currentIndex())
        sources = set(self.items)
        self.strip.tips.clear()
        # Keep existing tab objects/scroll position where possible.
        for index in range(self.strip.count() - 1, -1, -1):
            if self.strip.tabData(index) not in sources:
                self.strip.removeTab(index)
        for index, (source, bookmark) in enumerate(self.items.items()):
            if bookmark.unresolved_sha256 is not None:
                reason = ("The text on this line has changed." if self._retained(source)
                          else "This line is outside the loaded source.")
                self._show_tab(index, source, bookmark, "Unresolved - ", "ui_muted",
                               reason, enabled=True)
                continue
            rows = model.rows_for_source(source) if model is not None else ()
            if isinstance(bookmark.location, SourceLocation):
                if bookmark.convert_when_shown and rows:
                    preferred = next((row for row in rows if model.line(row).is_match), rows[0])
                    bookmark.location = model.location(preferred)
                    bookmark.convert_when_shown = False
                else:
                    rows = ()
            preferred = model.resolve(bookmark.location) if rows else None
            if self.view.results_ready:
                bookmark.converted = isinstance(bookmark.location, ResultLocation) and not rows
            for row in rows:
                blocks[self.view._source_map.block(row)] = row == preferred
            if bookmark.source_only:
                destination = ("Only available in Source. Analyze again to check for this match."
                               if bookmark.converted else "Available in Source only")
            elif not self.view.results_ready and not self.view.source_active:
                destination = "Open Source to visit this line."
            elif self.view.source_active:
                destination = "Open in the original file"
            else:
                destination = "Open in results"
                if model.location(preferred).category != bookmark.location.category:
                    destination = "Open in results under another category."
            self._show_tab(index, source, bookmark, "(c) " if bookmark.converted else "",
                           "bookmark_source_text" if bookmark.source_only else "bookmark_text", destination,
                           enabled=bookmark.source_only or self.view.results_ready or self.view.source_active)
        self._select(selected)
        self.strip.setVisible(bool(self.items))
        self.bar.setVisible(bool(self.items))
        self.reorder_button.setVisible(len(self.items) > 1)
        self.view.editor.set_bookmarked_blocks(blocks)
        self.view.editor.verticalScrollBar().set_bookmark_blocks(blocks, self.view.editor.document())
        self.view.source_view.set_bookmarks({
            s.line for s, item in self.items.items() if item.unresolved_sha256 is None and self._retained(s)
        })

    def _show_tab(self, index, source, bookmark, prefix, color, destination, *, enabled):
        label = prefix + bookmark.name.replace("&", "&&")
        if index == self.strip.count():
            self.strip.addTab(label)
            self.strip.setTabData(index, source)
        else:
            self.strip.setTabText(index, label)
        self.strip.setTabTextColor(index, QColor(THEME_COLORS[color]))
        line = f"Line {source.line:,}"
        alert = bookmark.converted or bookmark.unresolved_sha256 is not None
        title = TipLine(bookmark.name, BOOKMARK_PATH, "bookmark", aside=line if bookmark.name != line else "")
        rows = [title, TipLine(destination, ALERT_PATH if alert else None, "detail")]
        tooltip = f"{title.plain_text()}\n{destination}"
        if bookmark.note:
            note = bookmark.note_preview
            rows.extend((TipLine("Note", role="note", separated=True), TipLine(note, role="detail")))
            tooltip += f"\n\nNote: {note}"
        self.strip.tips[source] = tuple(rows)
        self.strip.setTabToolTip(index, tooltip)
        self.strip.setTabEnabled(index, enabled)
        self.strip.set_note_icon(index, bool(bookmark.note))
