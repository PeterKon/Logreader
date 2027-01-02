import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialogButtonBox, QMenu

from logreader.appearance import (
    AppearanceSettings,
    default_appearance_path,
    load_default_appearance,
    save_default_appearance,
)
from logreader.filter_snapshot import FilterSnapshot
from logreader.preferences import preferences_path
from logreader.profiles import save_default_profile
from logreader.recent_files import recent_files
from logreader.sessions import SessionStore, previous_session_path
from logreader.ui.dialogs import ConfirmationDialog
from logreader.ui.qt_app import LogreaderWindow
from logreader.ui.results.results_model import SourceLocation
from logreader.ui.session_menu import UnsavedBookmarksDialog
from qt_helpers import (
    qt_application,
    respond_to_dialog,
    retire_window,
    wait_for_load,
    wait_until,
)


class SettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt_application()

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        environment = patch.dict(os.environ, {
            f"LOGREADER_{key}_DIR": str(self.root / key) for key in ("SESSION", "SETTINGS", "HISTORY")
        })
        environment.start()
        self.addCleanup(environment.stop)
        self.first, self.second = self.root / "first.log", self.root / "second.log"
        for path in (self.first, self.second):
            path.write_text("ERROR: first\nINFO: middle\nERROR: last\n", encoding="utf-8")
        self.new_window()

    def new_window(self):
        self.window = LogreaderWindow()
        self.addCleanup(retire_window, self.window)
        self.menu = self.window.title_menus.findChild(QMenu, "settingsMenu")
        self.actions = {action.text(): action for action in self.menu.actions()}

    def test_font_survives_restart_and_session_restore_without_saving_tab_overrides(self):
        save_default_appearance(AppearanceSettings(11, True))
        self.window.load_files([self.first, self.second])
        page = self.window._document
        wait_for_load(page)
        page.results_view.zoom(1)
        page.results_view.set_line_wrapping(False)
        other = self.window.document_pages()[1]
        wait_for_load(other)
        other.results_view.begin_analysis()
        fonts = {a.data(): a for a in self.window._font_actions.actions()}
        fonts["Google Sans Code"].trigger()
        expected = AppearanceSettings(10.5, True, "Google Sans Code")
        self.assertEqual(load_default_appearance(), expected)
        self.assertEqual(other.results_view.capture_appearance(), expected)
        self.assertEqual(page.results_view.capture_appearance(), AppearanceSettings(11.5, False, "Google Sans Code"))
        self.window.close()
        self.new_window()
        self.assertIsNone(self.window._document)
        self.window.load_files([self.first, self.second])
        for tab in self.window.document_pages():
            wait_for_load(tab)
            self.assertEqual(tab.results_view.capture_appearance(), expected)
        self.actions["Reopen previous session on startup"].trigger()
        self.window.close()
        self.new_window()
        self.assertEqual(len(self.window.document_pages()), 2)
        for tab in self.window.document_pages():
            wait_for_load(tab)
            self.assertEqual(tab.results_view.capture_appearance(), expected)

    @unittest.skipUnless(os.name == "nt", "Requires Windows file locking")
    def test_font_change_survives_a_brief_lock_on_the_settings_file(self):
        previous = AppearanceSettings(11, True, "Courier New")
        expected = previous.with_font("Courier Logline")
        save_default_appearance(previous)
        with default_appearance_path().open("rb") as held:
            with self.assertRaises(OSError):
                save_default_appearance(expected)
            self.assertEqual(load_default_appearance(), previous)
            with patch("logreader.local_storage.sleep", side_effect=lambda _: held.close()):
                save_default_appearance(expected)
        self.assertEqual(load_default_appearance(), expected)

    def test_failed_font_save_keeps_the_previous_font_and_menu_selection(self):
        self.window.load_file(self.first)
        wait_for_load(self.window._document)
        fonts = {a.data(): a for a in self.window._font_actions.actions()}
        with patch("logreader.ui.qt_app.save_default_appearance", side_effect=OSError("Disk full")), \
                patch("logreader.ui.qt_app.show_warning") as warning:
            fonts["Google Sans Code"].trigger()
        warning.assert_called_once()
        self.assertTrue(fonts["Courier Logline"].isChecked())
        self.assertEqual(self.window._document.results_view.font_family, "Courier Logline")
        self.assertIsNone(load_default_appearance())

    def test_analyze_on_open_uses_defaults_once_per_new_tab(self):
        save_default_profile(FilterSnapshot(max_lines_scanned=2, context=0))
        self.menu.popup(QPoint(80, 80))
        self.app.processEvents()
        analyze = self.actions["Analyze files when opened"]
        QTest.mouseClick(self.menu, Qt.MouseButton.LeftButton, pos=self.menu.actionGeometry(analyze).center())
        self.assertTrue(self.menu.isVisible())
        self.menu.close()
        self.window.load_files([self.first, self.second])
        first, second = (self.window._pages.widget(i) for i in range(2))
        wait_until(lambda: first.results_view.results_ready and second.session.analysis is not None)
        for page in (first, second):
            self.assertEqual(page.session.analysis.line_count, 2)
            self.assertEqual(page.session.analysis_config.context, 0)
        self.window.load_file(self.second)
        wait_until(lambda: not second.session.is_busy)
        before = second.session.request_generation
        self.window.load_file(self.second)
        self.assertEqual(second.session.request_generation, before)

        self.menu.popup(QPoint(80, 80))
        self.menu.setActiveAction(analyze)
        QTest.keyClick(self.menu, Qt.Key.Key_Space)
        self.menu.close()
        self.window.close_tab(0)
        self.window.load_file(self.first)
        wait_for_load(self.window._document)
        self.assertIsNone(self.window._document.session.analysis)

    def test_startup_restores_workspace_and_analyzes_with_saved_filters(self):
        self.window.load_files([self.first, self.second])
        self.window._tabs.setCurrentIndex(1)
        page = self.window._document
        wait_for_load(page)
        store = SessionStore()
        named = store.save(*self.window.capture_session(), name="Previous session")
        original = named.read_bytes()
        page.filter_panel.restore_snapshot(FilterSnapshot(context=11))
        page.filter_panel.set_pattern_drafts("draft", "[")
        location = SourceLocation(page.session.snapshot_id, 2)
        page.results_view.bookmarks.add(location, "Follow up")
        page.results_view.bookmarks.items[location].note = "Check this entry"
        expected = self.window.capture_session()
        self.actions["Reopen previous session on startup"].trigger()
        self.actions["Analyze files when opened"].trigger()
        with patch("logreader.ui.qt_app.confirm_action", return_value=True):
            self.actions["Clear recent files"].trigger()
        with patch.object(UnsavedBookmarksDialog, "exec") as prompt:
            self.assertTrue(self.window.close())
        prompt.assert_not_called()
        self.window._shutdown_documents()
        self.new_window()
        page = self.window._document
        wait_until(lambda: page.results_view.results_ready)
        self.assertEqual(self.window.capture_session(), expected)
        self.assertEqual(page.session.analysis_config.context, 11)
        self.assertEqual(recent_files(), [])
        self.assertEqual([entry.path for entry in store.load_all().sessions], [named])
        with respond_to_dialog(UnsavedBookmarksDialog, lambda dialog: dialog.reject()):
            self.window.close_tab(1)
        self.assertIs(self.window._document, page)
        self.actions["Reopen previous session on startup"].trigger()

        def discard(dialog):
            dialog.buttons.button(QDialogButtonBox.StandardButton.Discard).click()

        with respond_to_dialog(UnsavedBookmarksDialog, discard):
            self.assertTrue(self.window.close())
        self.assertFalse(previous_session_path().exists())
        self.assertEqual(named.read_bytes(), original)
        self.new_window()
        self.assertIsNone(self.window._document)

    def test_closing_all_tabs_does_not_reopen_an_older_workspace(self):
        self.actions["Reopen previous session on startup"].trigger()
        self.window.load_file(self.first)
        self.window.close()
        self.new_window()
        self.assertEqual(self.window._document.session.path, self.first)
        self.window.close_tab(0)

        def cancel(dialog):
            self.assertEqual(dialog.windowTitle(), "Could not remove previous session")
            self.assertEqual(dialog.target.toPlainText(), previous_session_path().name)
            self.assertIn("may reopen", dialog.message.toPlainText())
            self.assertEqual(dialog.buttons.button(QDialogButtonBox.StandardButton.Yes).text(), "Close anyway")
            QTest.keyClick(dialog, Qt.Key.Key_Escape)

        with patch.object(Path, "unlink", side_effect=PermissionError("Access is denied.")), \
                respond_to_dialog(ConfirmationDialog, cancel):
            self.assertFalse(self.window.close())
        self.assertTrue(previous_session_path().exists())
        self.window.close()
        self.new_window()
        self.assertIsNone(self.window._document)

    def test_failed_session_save_can_cancel_closing_and_retry(self):
        self.actions["Reopen previous session on startup"].trigger()
        self.window.load_file(self.first)
        page = self.window._document

        def cancel(dialog):
            self.assertEqual(dialog.target.toPlainText(), "1 open tab")
            self.assertEqual(dialog.buttons.button(QDialogButtonBox.StandardButton.Yes).text(), "Close without saving")
            QTest.keyClick(dialog, Qt.Key.Key_Return)

        with patch("logreader.ui.qt_app.save_previous_session", side_effect=OSError("Disk full")), \
                respond_to_dialog(ConfirmationDialog, cancel):
            self.assertFalse(self.window.close())
        self.assertIs(self.window._document, page)
        wait_for_load(page)
        self.assertTrue(self.window.close())
        self.assertEqual(SessionStore.load(previous_session_path()).tabs[0].path, self.first)

    def test_unreadable_previous_session_survives_empty_launch(self):
        self.actions["Reopen previous session on startup"].trigger()
        self.window.close()
        path = previous_session_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"broken")
        with patch("logreader.ui.qt_app.show_warning") as warning:
            self.new_window()
            warning.assert_called_once()
        self.assertIsNone(self.window._document)
        self.window.close()
        self.assertEqual(path.read_bytes(), b"broken")

    def test_history_can_be_paused_during_load_and_cleared_independently(self):
        self.window.load_file(self.first)
        wait_for_load(self.window._document)
        self.window.load_file(self.second)
        self.actions["Remember recent files"].trigger()
        wait_for_load(self.window._document)
        self.window.close()
        self.new_window()
        self.window.load_file(self.second)
        wait_for_load(self.window._document)
        file_menu = self.window.title_menus.findChild(QMenu, "fileMenu")
        file_menu.aboutToShow.emit()
        self.assertNotIn("Recent files", [action.text() for action in file_menu.actions()])
        self.assertEqual(recent_files(), [self.first])
        self.actions["Remember recent files"].trigger()
        file_menu.aboutToShow.emit()
        self.assertEqual(file_menu.actions()[-1].toolTip(), str(self.first))
        self.window.load_file(self.second)
        self.assertEqual(recent_files(), [self.second, self.first])
        with patch("logreader.ui.qt_app.confirm_action", side_effect=[False, True]):
            self.actions["Clear recent files"].trigger()
            self.assertEqual(recent_files(), [self.second, self.first])
            self.actions["Clear recent files"].trigger()
        self.assertEqual(recent_files(), [])
        self.assertTrue(self.second.exists())
        self.assertEqual(self.window._document.session.path, self.second)

    def test_open_dialog_uses_the_latest_folder_after_restart_only_when_available_and_enabled(self):
        def open_directory():
            with patch("logreader.ui.qt_app.QFileDialog.getOpenFileNames", return_value=([], "")) as dialog:
                self.window.open_file()
            return Path(dialog.call_args.args[2])

        self.assertEqual(open_directory(), Path.home())
        folder = self.root / "logs"
        folder.mkdir()
        latest = self.second.rename(folder / self.second.name)
        self.window.load_files([self.first, latest])
        wait_for_load(self.window._pages.widget(1))
        self.window.close()
        self.new_window()
        latest.unlink()  # A rotated log can disappear while its folder remains.
        self.assertEqual(open_directory(), folder)
        self.actions["Remember recent files"].trigger()
        self.assertEqual(open_directory(), Path.home())
        self.actions["Remember recent files"].trigger()
        folder.rmdir()
        self.assertEqual(open_directory(), Path.home())

    def test_unreadable_settings_keep_history_off_and_failed_writes_revert_the_toggle(self):
        self.window.close()
        preferences_path().parent.mkdir(parents=True, exist_ok=True)
        preferences_path().write_text("broken", encoding="utf-8")
        with patch("logreader.ui.qt_app.show_warning") as warning:
            self.new_window()
            warning.assert_called_once()
            history = self.actions["Remember recent files"]
            self.assertFalse(history.isChecked())
            with patch("logreader.ui.qt_app.save_preferences", side_effect=OSError("Disk full")):
                history.trigger()
            self.assertFalse(history.isChecked())
            self.assertIn("Disk full", warning.call_args.args[-1])
        self.window.load_file(self.first)
        wait_for_load(self.window._document)
        self.assertEqual(recent_files(), [])
