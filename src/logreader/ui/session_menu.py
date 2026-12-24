"""File menu actions for logs, results and sessions."""

import os
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, QThreadPool, Slot
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QLabel,
    QPushButton,
)

from ..recent_files import recent_files
from ..session_snapshot import SESSION_EXTENSION
from ..sessions import SessionExistsError, SessionStore
from ..workers.export_worker import ExportWorker
from .dialogs import CompactDialog, NameDialog, confirm_action, show_warning
from .file_labels import file_label
from .menu_icons import (
    DELETE_PATH,
    EXPORT_PATH,
    FOLDER_PATH,
    RELOAD_PATH,
    SAVE_PATH,
    SESSION_PATH,
    menu_icon,
    recent_file_icon,
)
from .session_list import SessionList
from .theme import THEME_COLORS as C
from .widgets.menu_style import add_menu_heading

Button = QDialogButtonBox.StandardButton


class SaveSessionDialog(NameDialog):
    def __init__(self, parent, store, tabs, selected_tab):
        self.store = store
        self.tabs = tabs
        self.selected_tab = selected_tab
        self.saved_at = datetime.now(timezone.utc)
        self.suggestion = store.default_name(self.saved_at)
        super().__init__(parent, "Save session", "session", self._write, initial_name=self.suggestion)

    def _write(self, name: str) -> bool:
        try:
            self.store.save(self.tabs, self.selected_tab, name=None if name == self.suggestion else name,
                            saved_at=self.saved_at)
        except SessionExistsError:
            if not confirm_action(self, "Overwrite session", f'Overwrite “{name}” with the current tabs?', "Overwrite"):
                return False
            self.store.save(self.tabs, self.selected_tab, name=name, saved_at=self.saved_at, overwrite=True)
        return True


class OpenSessionDialog(CompactDialog):
    def __init__(self, window):
        super().__init__("Open session", window, resizable=True)
        self.selected_session = None
        self.directory = None
        self._fit_rows = True
        self.setMinimumWidth(480)
        self.frame.layout().setContentsMargins(0, 0, 0, 0)
        self.frame.setStyleSheet(f"""
            QFrame#compactDialogFrame {{ background: {C['ui_caption']}; border-radius: 8px; }}
            QWidget#compactDialogCaption {{ background: transparent; border: none; }}
            QLabel#compactDialogTitle {{ font-size: 17px; }}
            QPushButton {{ padding: 0 10px; min-height: 0; font-size: 13px; }}
            QPushButton#compactDialogClose {{ color: {C['ui_menu_text']}; border-radius: 5px; padding: 0; }}
            QPushButton#compactDialogClose:hover {{ background: {C['ui_button_hover']}; }}
            QDialogButtonBox {{ background: {C['ui_canvas']}; border-top: 1px solid {C['ui_border']};
                border-bottom-left-radius: 7px; border-bottom-right-radius: 7px; }}
            QDialogButtonBox QPushButton {{ min-height: 33px; }}
            QPushButton[primary="true"] {{ min-width: 66px; font-weight: 600; }}
            QPushButton:disabled {{ color: {C['ui_disabled_text']}; background: {C['ui_disabled']};
                border-color: {C['ui_border']}; }}
            QPushButton#deleteSession {{ background: transparent; border-color: transparent; padding: 0 8px; }}
            QPushButton#deleteSession:enabled {{ color: {C['ui_excluded']}; }}
            QPushButton#deleteSession:enabled:hover {{ background: {C['ui_button_hover']}; }}
        """)
        self._setup_caption()
        self.body_layout.setContentsMargins(10, 0, 10, 6)
        self.list = SessionList()
        self.body_layout.addWidget(self.list)
        self.set_buttons(Button.Open | Button.Cancel, default=Button.Open)
        self.buttons.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.buttons.setContentsMargins(10, 13, 18, 12)
        self.buttons.layout().setSpacing(8)
        self.delete_button = QPushButton("Delete…")
        self.delete_button.setObjectName("deleteSession")
        self.delete_button.setIcon(menu_icon(DELETE_PATH, enabled_color=C["ui_excluded"], stroke_width=1.2))
        self.delete_button.setAutoDefault(False)
        self.delete_button.clicked.connect(self._delete_selected)
        self.buttons.addButton(self.delete_button, QDialogButtonBox.ButtonRole.ResetRole)
        self.list.itemSelectionChanged.connect(self._update_buttons)
        self.list.itemActivated.connect(self.accept)
        self._fill_list()
        self._update_buttons()
        self.resize(self.sizeHint())
        self.list.setFocus()

    def _setup_caption(self):
        self.caption.setFixedHeight(52)
        self.close_button.setFixedSize(30, 30)
        self.caption_icon.setFixedSize(20, 20)
        self.caption_icon.setScaledContents(True)
        icon = menu_icon(SESSION_PATH, enabled_color=C["ui_text"], stroke_width=1.3)
        self.caption_icon.setPixmap(icon.pixmap(QSize(16, 16), 3))
        layout = self.caption.layout()
        layout.setContentsMargins(22, 0, 12, 0)
        layout.setSpacing(10)
        folder = menu_icon(FOLDER_PATH, enabled_color=C["ui_text"], stroke_width=1.25)
        self.browse_button = QPushButton(folder, "Browse…", self.caption)
        self.browse_button.setFixedHeight(30)
        self.browse_button.setAutoDefault(False)
        self.browse_button.clicked.connect(self._browse)
        layout.insertWidget(layout.indexOf(self.close_button), self.browse_button)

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
            return
        self.list.set_sessions(result, selected_row)

    def _update_buttons(self):
        enabled = bool(self.list.selectedItems())
        self.buttons.button(Button.Open).setEnabled(enabled)
        self.delete_button.setEnabled(enabled)

    def _delete_selected(self):
        items = self.list.selectedItems()
        if not items:
            return
        item = items[0]
        path = Path(item.data(0, Qt.ItemDataRole.UserRole))
        if not confirm_action(self, "Delete session", f'Delete saved session “{item.text(0)}”?', "Delete"):
            return
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            show_warning(self, "Could not delete session", str(error))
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
            show_warning(self, "Could not open session", str(error))
            return
        super().accept()


class ReplaceTabsDialog(CompactDialog):
    def __init__(self, parent, session_name, tab_count):
        super().__init__("Open session", parent)
        self.replace_tabs = False
        self.setFixedWidth(480)
        tabs = "the open tab" if tab_count == 1 else f"the {tab_count} open tabs"
        message = QLabel(f'Opening “{session_name}” will replace {tabs}.')
        message.setTextFormat(Qt.TextFormat.PlainText)
        message.setWordWrap(True)
        self.body_layout.addWidget(message)
        self.set_buttons(Button.Save | Button.Discard | Button.Cancel,
                         default=Button.Cancel, destructive=Button.Discard)
        self.buttons.button(Button.Save).setText("Save current session")
        discard = self.buttons.button(Button.Discard)
        discard.setText("Replace tabs")
        discard.clicked.connect(self._replace)
        self.buttons.button(Button.Cancel).setFocus()
        self.fit_content()

    def _replace(self):
        self.replace_tabs = True
        self.accept()


class SessionMenuController(QObject):
    def __init__(self, window, menu):
        super().__init__(window)
        self.window = window
        self.menu = menu
        self._recent_actions = []
        self._export_worker = None
        menu.clear()
        menu.setToolTipsVisible(True)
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
            action.setToolTip(str(path))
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
            if os.path.normcase(str(path)) in self.window._documents_by_path:
                raise ValueError("Choose a different name. This file is open in Logreader.")
        except (OSError, RuntimeError, ValueError) as error:
            show_warning(self.window, "Could not export results", str(error))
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
            show_warning(self.window, "Could not export results", f"{path}\n{error}")

    def save_session(self) -> bool:
        try:
            dialog = SaveSessionDialog(self.window, SessionStore(), *self.window.capture_session())
            try:
                return dialog.exec() == QDialog.DialogCode.Accepted
            finally:
                dialog.deleteLater()
        except (OSError, ValueError) as error:
            show_warning(self.window, "Could not save session", str(error))
            return False

    def open_session(self):
        dialog = OpenSessionDialog(self.window)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            session = dialog.selected_session
        finally:
            dialog.deleteLater()

        count = self.window._tabs.count()
        if count:
            prompt = ReplaceTabsDialog(self.window, session.name, count)
            try:
                if prompt.exec() != QDialog.DialogCode.Accepted:
                    return
                save_current = not prompt.replace_tabs
            finally:
                prompt.deleteLater()
            if save_current and not self.save_session():
                return
        try:
            self.window.restore_session(session)
        except (OSError, ValueError, RuntimeError) as error:
            show_warning(self.window, "Could not open session", str(error))
