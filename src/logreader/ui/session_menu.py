"""File menu actions for logs, results and sessions."""

import os
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThreadPool, Slot
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from ..recent_files import recent_files
from ..session_snapshot import SESSION_EXTENSION, SessionNameError
from ..sessions import SessionExistsError, SessionStore
from ..workers.export_worker import ExportWorker
from .bookmarks import BookmarkCaptureError
from .dialog_icons import BOOKMARK_PATH, OVERWRITE_PATH, SWAP_PATH
from .dialog_messages import access_denied, session_advice, with_reason
from .dialog_widgets import ElidedLabel, TextBlock, divider, label
from .dialogs import ActionDialog, NameDialog, confirm_action, show_warning
from .file_labels import file_label
from .menu_icons import (
    DELETE_PATH,
    EXPORT_PATH,
    FILE_PATH,
    FOLDER_PATH,
    RELOAD_PATH,
    SAVE_PATH,
    SESSION_PATH,
    menu_icon,
    recent_file_icon,
)
from .session_list import SessionList, SessionPreview
from .split_dialog import DialogSplitter, SplitDialog
from .theme import THEME_COLORS as C
from .tooltips import TipEvents, file_tip, set_tip_rows
from .widgets.menu_style import add_menu_heading

Button = QDialogButtonBox.StandardButton


def _tab_count(count: int, qualifier="") -> str:
    return f"{count:,} {qualifier}tab{'s' if count != 1 else ''}"


def _tab_list(paths, *, peers=None, bookmarks=None) -> QTreeWidget:
    files = QTreeWidget()
    files.setHeaderHidden(True)
    files.setRootIsDecorated(False)
    files.setUniformRowHeights(True)
    files.setSelectionMode(QTreeWidget.SelectionMode.NoSelection)
    files.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    files.setTextElideMode(Qt.TextElideMode.ElideMiddle)
    files.setStyleSheet(f"""
        QTreeWidget {{ background: transparent; border: none; color: {C['body']}; font-size: 14px; outline: none; }}
        QTreeWidget::item {{ height: 30px; padding: 0; border: none; }}
    """)
    files.setFixedHeight(30 * min(7, len(paths)))
    if len(paths) <= 7:
        files.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    if bookmarks is not None:
        files.setColumnCount(3)
        files.header().setStretchLastSection(False)
        files.header().setMinimumSectionSize(16)
        files.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        files.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        files.setColumnWidth(2, 20)
    file_icon = menu_icon(FILE_PATH, enabled_color=C["ui_muted"], stroke_width=1.3)
    mark = menu_icon(BOOKMARK_PATH, enabled_color=C["ui_menu_number"], stroke_width=1.3)
    for index, path in enumerate(paths):
        item = QTreeWidgetItem(files, [file_label(path, peers or paths)])
        item.setIcon(0, file_icon)
        if bookmarks is not None:
            item.setText(1, f"{bookmarks[index]:,}")
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item.setIcon(2, mark)
    return files


class SaveSessionDialog(NameDialog):
    def __init__(self, parent, store, tabs, selected_tab):
        self.store = store
        self.tabs = tabs
        self.selected_tab = selected_tab
        self.saved_at = datetime.now(timezone.utc)
        self.suggestion = store.default_name(self.saved_at)
        super().__init__(parent, "Save session", "session", self._write, icon=SESSION_PATH,
                         initial_name=self.suggestion, width=494)
        self.body_layout.addWidget(divider())
        summary = QVBoxLayout()
        summary.setSpacing(6)
        titles = QHBoxLayout()
        titles.addWidget(label(_tab_count(len(tabs), "open "), "heading"))
        titles.addStretch()
        titles.addWidget(label("Bookmarks", "heading"))
        summary.addLayout(titles)
        self.files = _tab_list(tuple(tab.path for tab in tabs), bookmarks=[len(tab.bookmarks) for tab in tabs])
        self.files.setAccessibleName("Open tabs and bookmark counts")
        summary.addWidget(self.files)
        self.body_layout.addLayout(summary)

    def show_error(self, error):
        if access_denied(error):
            self.feedback.set_message("Access denied. Check that you can save in the sessions folder.",
                                      invalid=False)
        elif isinstance(error.__cause__, SessionNameError):
            self.feedback.set_message("Remove the colon from the session name." if ":" in self.name_input.text()
                                      else "Choose a name that Windows can use for a filename.")
        else:
            self.feedback.set_message(str(error), invalid=False)

    def _write(self, name: str) -> bool:
        try:
            self.store.save(self.tabs, self.selected_tab, name=None if name == self.suggestion else name,
                            saved_at=self.saved_at)
        except SessionExistsError:
            try:
                saved = self.store.load(self.store.directory / (name + SESSION_EXTENSION))
                detail = _tab_count(len(saved.tabs), "saved ")
            except (OSError, ValueError):
                detail = "Could not load"
            count = _tab_count(len(self.tabs), "open ")
            if not confirm_action(
                self, "Overwrite session", "Overwrite", icon=OVERWRITE_PATH, target=name, target_icon=SESSION_PATH,
                detail=detail, cancel=Button.Cancel, message=f"Replace this session with your {count}? "
                "This also replaces its patterns, options, bookmarks and notes.",
            ):
                return False
            self.store.save(self.tabs, self.selected_tab, name=name, saved_at=self.saved_at, overwrite=True)
        return True


class OpenSessionDialog(SplitDialog):
    def __init__(self, window):
        super().__init__("Open session", window, SESSION_PATH)
        self.selected_session = None
        self.directory = None
        self._fit_rows = True
        self.setMinimumSize(480, 395)
        self.frame.setStyleSheet(self.frame.styleSheet() + f"""
            QPushButton {{ padding: 0 10px; min-height: 0; font-size: 13px; }}
            QDialogButtonBox {{ background: {C['ui_canvas']}; border-top: 1px solid {C['ui_border']};
                border-bottom-left-radius: 7px; border-bottom-right-radius: 7px; }}
            QDialogButtonBox QPushButton {{ min-height: 33px; }}
            QPushButton[primary="true"] {{ min-width: 66px; font-weight: 600; }}
            QPushButton:disabled {{ color: {C['ui_disabled_text']}; background: {C['ui_disabled']};
                border-color: {C['ui_border']}; }}
            QPushButton#deleteSession {{ background: transparent; border: none; padding: 0; min-width: 0; }}
            QPushButton#deleteSession:hover, QPushButton#deleteSession:focus {{ background: {C['ui_button']}; }}
        """)
        self.list = SessionList()
        self.preview = SessionPreview()
        self.splitter = DialogSplitter(
            self.list, self.preview, handle_name="Session list width", proportions=(55, 45)
        )
        self.body_layout.addWidget(self.splitter)
        self.set_buttons(Button.Open | Button.Cancel, default=Button.Open)
        self.buttons.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.buttons.setContentsMargins(14, 13, 18, 12)
        self.buttons.layout().setSpacing(8)
        folder = menu_icon(FOLDER_PATH, enabled_color=C["ui_text"], stroke_width=1.25)
        self.browse_button = QPushButton(folder, "Browse…")
        self.browse_button.setAutoDefault(False)
        self.browse_button.clicked.connect(self._browse)
        self.buttons.addButton(self.browse_button, QDialogButtonBox.ButtonRole.ResetRole)
        self.delete_button = self.list.delete_button
        self.delete_button.clicked.connect(self._delete_selected)
        self.list.itemSelectionChanged.connect(self._update_selection)
        self.list.itemActivated.connect(self.accept)
        self._fill_list()
        self.resize(self.DEFAULT_WIDTH, self.sizeHint().height())
        self.list.setFocus()

    def _fill_list(self, selected_row=0):
        try:
            store = SessionStore()
            self.directory = store.directory
            result = store.load_all()
        except (OSError, ValueError) as error:
            self.list.clear()
            message = QLabel(str(error))
            message.setTextFormat(Qt.TextFormat.PlainText)
            message.setWordWrap(True)
            self.body_layout.insertWidget(0, message)
            self.splitter.hide()
            self._update_selection()
            return
        self.list.set_sessions(result, selected_row)
        self.preview.setVisible(bool(result.sessions or result.errors))
        self._update_selection()

    def _update_selection(self):
        items = self.list.selectedItems()
        self.buttons.button(Button.Open).setEnabled(bool(items))
        self.delete_button.setEnabled(bool(items))
        self.preview.show_session(items[0] if items else None)

    def _delete_selected(self):
        items = self.list.selectedItems()
        if not items:
            return
        item = items[0]
        path = Path(item.data(0, Qt.ItemDataRole.UserRole))
        if not confirm_action(
            self, "Delete session", "Delete" if item.paths else "Delete file", icon=DELETE_PATH,
            target=item.text(0), target_icon=SESSION_PATH if item.paths else FILE_PATH, cancel=Button.Cancel,
            detail=_tab_count(len(item.paths), "saved ") if item.paths else "Could not load",
            message=("The saved bookmarks and notes will be deleted. Your log files will stay on disk." if item.paths
                     else "Logreader can’t read this session. Deleting the session file will leave your log files on disk."),
        ):
            return
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            show_warning(self, "Could not delete session", str(error), subject=path.name, icon=SESSION_PATH,
                         advice=with_reason(error, "Check that you can delete files in the sessions folder."))
            return
        # Stop fitting the list once the user has chosen a different height.
        previous_height = self.list.height()
        if previous_height != self.list.sizeHint().height():
            self._fit_rows = False
        self._fill_list(self.list.indexOfTopLevelItem(item))
        if self._fit_rows:
            self.resize(self.width(), self.height() + self.list.sizeHint().height() - previous_height)
        self.list.setFocus()

    def accept(self):
        item = self.list.currentItem()
        if item is not None and (path := item.data(0, Qt.ItemDataRole.UserRole)):
            self._open(Path(path))

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open session", str(self.directory or Path.home()), f"Logreader sessions (*{SESSION_EXTENSION})",
        )
        if path:
            self._open(Path(path))

    def _open(self, path: Path):
        try:
            # Re-read the selected file in case it changed while the list was open.
            self.selected_session = self.parentWidget().validate_session(SessionStore.load(path))
        except (OSError, ValueError) as error:
            show_warning(self, "Could not open session", str(error), subject=path.name,
                         icon=SESSION_PATH, advice=session_advice(error))
            return
        super().accept()


class _SaveOrDiscardDialog(ActionDialog):
    def set_session_buttons(self, save_text, discard_text):
        self.discard = False
        self.set_buttons(Button.Save | Button.Discard | Button.Cancel, default=Button.Cancel,
                         primary=Button.Save, destructive=Button.Discard)
        self.buttons.button(Button.Save).setText(save_text)
        discard = self.buttons.button(Button.Discard)
        discard.setText(discard_text)
        self.buttons.layout().insertWidget(0, discard)
        discard.clicked.connect(self._discard)
        self.buttons.button(Button.Cancel).setFocus()

    def _discard(self):
        self.discard = True
        self.accept()


class UnsavedBookmarksDialog(_SaveOrDiscardDialog):
    def __init__(self, parent, paths, peers):
        super().__init__("Save bookmarks and notes?", parent, BOOKMARK_PATH)
        self.setFixedWidth(494)
        files = _tab_list(paths, peers=peers)
        files.setAccessibleName("Tabs with unsaved bookmarks or notes")
        self.body_layout.addWidget(files)
        subject = "this tab" if len(paths) == 1 else "these tabs"
        self.body_layout.addWidget(TextBlock(f"Closing {subject} will discard your unsaved changes."))
        self.set_session_buttons("Save session…", "Close without saving")


class ReplaceTabsDialog(_SaveOrDiscardDialog):
    def __init__(self, parent, session, current_paths):
        single = len(current_paths) == 1
        super().__init__("Replace the open tab?" if single else "Replace open tabs?", parent, SWAP_PATH)
        self.setFixedWidth(588)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(0)
        columns = QHBoxLayout()
        columns.setSpacing(0)
        incoming = tuple(tab.path for tab in session.tabs)
        peers = current_paths + incoming
        for title, paths in (("Current session", current_paths), (session.name, incoming)):
            pane = QFrame()
            if paths is current_paths:
                pane.setObjectName("currentSession")
                pane.setStyleSheet(f"QFrame#currentSession {{ background: {C['ui_caption']}; "
                                   f"border-right: 1px solid {C['ui_border']}; }}")
            column = QVBoxLayout(pane)
            column.setContentsMargins(20, 15, 20, 12)
            column.setSpacing(5)
            column.addWidget(ElidedLabel(title, "strong"))
            column.addWidget(label(_tab_count(len(paths)), "detail"))
            files = _tab_list(paths, peers=peers)
            files.setAccessibleName(title)
            column.addWidget(files)
            column.addStretch()
            columns.addWidget(pane, 1)
        self.body_layout.addLayout(columns)
        self.body_layout.addWidget(divider())
        question = QVBoxLayout()
        question.setContentsMargins(20, 14, 20, 15)
        question.addWidget(TextBlock(f"Save your current session before opening “{session.name}”?"))
        self.body_layout.addLayout(question)
        self.set_session_buttons("Save current session…", "Replace tab" if single else "Replace tabs")


class SessionMenuController(QObject):
    def __init__(self, window, menu):
        super().__init__(window)
        self.window = window
        self.menu = menu
        self._recent_actions = []
        self._export_worker = None
        menu.clear()
        menu.setToolTipsVisible(True)
        TipEvents(menu)
        add_menu_heading(menu, "Log files")
        open_file = menu.addAction(menu_icon(FOLDER_PATH), "Open file…")
        open_file.setShortcut(QKeySequence("Ctrl+O"))
        open_file.setAutoRepeat(False)
        open_file.triggered.connect(window.open_file)
        self.reload_action = menu.addAction(menu_icon(RELOAD_PATH), "Reload file")
        self.reload_action.setShortcut(QKeySequence("F5"))
        self.reload_action.setAutoRepeat(False)
        self.reload_action.triggered.connect(self.reload_file)
        self.export_action = menu.addAction(menu_icon(EXPORT_PATH), "Export results…")
        self.export_action.triggered.connect(self.export_results)
        add_menu_heading(menu, "Sessions")
        menu.addAction(menu_icon(SESSION_PATH), "Open session…").triggered.connect(self.open_session)
        self.save_action = menu.addAction(menu_icon(SAVE_PATH), "Save session…")
        self.save_action.triggered.connect(self.save_session)
        menu.aboutToShow.connect(self.update_state)
        menu.aboutToShow.connect(self._refresh_recent_files)
        self.update_state()

    def _refresh_recent_files(self):
        for action in self._recent_actions:
            self.menu.removeAction(action)
            action.deleteLater()
        self._recent_actions.clear()
        if not self.window.preferences.remember_recent_files:
            return
        paths = recent_files()
        if not paths:
            return
        self._recent_actions.append(add_menu_heading(self.menu, "Recent files"))
        for number, path in enumerate(paths, 1):
            label = file_label(path, paths).replace("&", "&&")
            action = self.menu.addAction(recent_file_icon(number, self.menu.font()), label)
            set_tip_rows(action, *file_tip(path), plain=str(path))
            action.triggered.connect(lambda _checked=False, path=path: self.window.load_file(path))
            self._recent_actions.append(action)

    def update_state(self):
        page = self.window._document
        self.reload_action.setEnabled(page is not None and not page.session.is_busy)
        self.export_action.setEnabled(
            page is not None and page.session.has_document and page.results_view.results_ready
            and self._export_worker is None
        )
        self.save_action.setEnabled(page is not None)

    def reload_file(self):
        page = self.window._document
        if page is not None:
            page.reload_file()

    def export_results(self):
        page = self.window._document
        if not self.export_action.isEnabled() or page is None:
            return
        source = page.session.path
        report = page.results_view.editor.presentation
        filename, _ = QFileDialog.getSaveFileName(
            self.window, "Export results", str(source.with_name(f"{source.stem}-results.txt")), "Text files (*.txt)",
        )
        if (not filename or page is not self.window._document or not self.export_action.isEnabled()
                or page.results_view.editor.presentation is not report):
            return
        try:
            path = Path(filename).resolve()
        except (OSError, RuntimeError, ValueError) as error:
            show_warning(self.window, "Could not export results", str(error), subject=filename, icon=EXPORT_PATH,
                         advice=with_reason(error, "Choose a folder where you can save files and export again."))
            return
        if os.path.normcase(str(path)) in self.window._documents_by_path:
            show_warning(self.window, "Could not export results",
                         "This file is open in Logreader. Export the results with a different name.", subject=path.name)
            return
        self._export_worker = ExportWorker(path, report.export_lines())
        self._export_worker.signals.finished.connect(self._export_finished)
        self.update_state()
        self._export_message = f"Exporting results to {path.name}…"
        self.window.statusBar().showMessage(self._export_message)
        QThreadPool.globalInstance().start(self._export_worker)

    @Slot(str)
    def _export_finished(self, error):
        path = self._export_worker.path
        self._export_worker = None
        self.update_state()
        if self.window._shutting_down:
            return
        status = self.window.statusBar()
        # A tab change or new analysis may have replaced the progress message.
        if status.currentMessage() == self._export_message:
            page = self.window._document
            previous = page.active_status_message if page else "Ready"
            status.showMessage(previous if error else f"Results exported to {path}")
        if error:
            show_warning(self.window, "Could not export results", f"{path}\n{error}", subject=str(path),
                         icon=EXPORT_PATH, advice=with_reason(
                             error, "Choose a folder where you can save files and export again."))

    def save_session(self) -> bool:
        try:
            dialog = SaveSessionDialog(self.window, SessionStore(), *self.window.capture_session())
            try:
                pages = self.window.document_pages()
                if dialog.exec() != QDialog.DialogCode.Accepted:
                    return False
                for page, tab in zip(pages, dialog.tabs, strict=True):
                    page.mark_bookmarks_saved(tab.bookmarks)
                return True
            finally:
                dialog.deleteLater()
        except BookmarkCaptureError as error:
            show_warning(self.window, "Could not save session", str(error), icon=BOOKMARK_PATH,
                         subject=f"Line {error.line:,}", advice="Logreader couldn’t save this bookmark. "
                         "Check the bookmarked line and save the session again.")
            return False
        except (OSError, ValueError) as error:
            show_warning(self.window, "Could not save session", str(error), icon=SESSION_PATH,
                         subject="Current session", advice=with_reason(
                             error, "Check the open tabs and the sessions folder, then save the session again."))
            return False

    def _confirm_session_save(self, prompt: _SaveOrDiscardDialog) -> bool:
        try:
            if prompt.exec() != QDialog.DialogCode.Accepted:
                return False
            discard = prompt.discard
        finally:
            prompt.deleteLater()
        return discard or self.save_session()

    def confirm_close(self, pages) -> bool:
        paths = tuple(page.session.path for page in pages if page.has_unsaved_bookmarks)
        if not paths:
            return True
        peers = tuple(page.session.path for page in self.window.document_pages())
        return self._confirm_session_save(UnsavedBookmarksDialog(self.window, paths, peers))

    def open_session(self):
        dialog = OpenSessionDialog(self.window)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            session = dialog.selected_session
        finally:
            dialog.deleteLater()

        current_paths = tuple(page.session.path for page in self.window.document_pages())
        if current_paths and not self._confirm_session_save(ReplaceTabsDialog(self.window, session, current_paths)):
            return
        try:
            self.window.restore_session(session)
        except (OSError, ValueError, RuntimeError) as error:
            show_warning(self.window, "Could not open session", str(error), subject=session.name,
                         icon=SESSION_PATH, advice=session_advice(error))
