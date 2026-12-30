import os
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QMenu,
    QTreeWidget,
    QWidgetAction,
)

from logreader.filter_snapshot import FilterSnapshot, PatternSnapshot
from logreader.profiles import Profile, ProfileStore
from logreader.session_snapshot import SessionTab
from logreader.sessions import SessionError, SessionStore
from logreader.ui.dialog_widgets import TextBlock
from logreader.ui.dialogs import CompactDialog
from logreader.ui.qt_app import LogreaderWindow
from logreader.ui.results.results_model import SourceLocation
from logreader.ui.session_menu import (
    OpenSessionDialog,
    ReplaceTabsDialog,
    SaveSessionDialog,
    UnsavedBookmarksDialog,
)
from logreader.ui.theme import THEME_COLORS
from qt_helpers import (
    hover_tip,
    qt_application,
    respond_to_dialog,
    retire_window,
    wait_for_load,
    wait_source,
    wait_until,
)

Button = QDialogButtonBox.StandardButton


class SessionMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt_application()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(os.environ, {"LOGREADER_SESSION_DIR": str(self.root / "sessions"),
                                      "LOGREADER_HISTORY_DIR": str(self.root / "history"),
                                      "LOGREADER_PROFILE_DIR": str(self.root / "profiles")})
        env.start()
        self.addCleanup(env.stop)
        self.store = SessionStore()
        self.original = self.root / "original.log"
        self.original.write_text("original\n", encoding="utf-8")
        self.incoming = SessionTab(self.root / "other.log", FilterSnapshot(context=17), regex_draft="[")
        warnings = patch("logreader.ui.session_menu.show_warning")
        self.warning = warnings.start()
        self.addCleanup(warnings.stop)
        self.new_window()

    def new_window(self):
        self.window = LogreaderWindow()
        self.addCleanup(retire_window, self.window)
        self.menu = self.window.title_menus.findChild(QMenu, "fileMenu")
        self.open_file, self.reload, self.export, self.open, self.save = (
            action for action in self.menu.actions() if not isinstance(action, QWidgetAction)
        )

    def test_save_restart_recover_and_reopen_through_file_menu(self):
        def save_as(name):
            def save(dialog):
                rows = [dialog.files.topLevelItem(i) for i in range(dialog.files.topLevelItemCount())]
                self.assertEqual([row.text(1) for row in rows], ["2", "2", "0"])
                self.assertEqual(rows[1].text(0), moved.session.path.name)
                dialog.name_input.setText(name)
                dialog.buttons.button(Button.Save).click()
            with respond_to_dialog(SaveSessionDialog, save):
                self.save.trigger()

        def reopen(name):
            self.new_window()
            self.window.show()

            def select(dialog):
                row = next(dialog.list.topLevelItem(i) for i in range(dialog.list.topLevelItemCount())
                           if dialog.list.topLevelItem(i).text(0) == name)
                dialog.list.setCurrentItem(row)
                dialog.buttons.button(Button.Open).click()

            with respond_to_dialog(OpenSessionDialog, select):
                self.open.trigger()
            pages = [self.window._pages.widget(i) for i in range(self.window._tabs.count())]
            for page in pages:
                wait_for_load(page)
                self.assertIsNone(page.session.analysis)
                self.assertFalse(page.results_view.results_ready)
            return pages

        changed = self.root / "rotating.log"
        changed.write_text("previous entry\nstable entry\n", encoding="utf-8")
        original_text = "header\nERROR: evidence-493\noriginal trailer\n"
        self.original.write_text(original_text, encoding="utf-8")
        third = self.root / "third.log"
        third.write_text("third log contents\n", encoding="utf-8")
        self.window.load_files((changed, self.original, third))
        pages = [self.window._pages.widget(i) for i in range(3)]
        for page in pages:
            wait_for_load(page)
        first, moved, _ = pages
        first.filter_panel.restore_snapshot(FilterSnapshot(context=9))
        profiles = ProfileStore()
        profile = Profile("Investigation", FilterSnapshot(
            context=0, max_lines_scanned=2, enabled_patterns=("error_colon",), combined_view=False,
            custom_patterns=(PatternSnapshot("disabled", enabled=False, match_case=True),),
        ))
        profiles.create(profile)
        self.window._select_document(moved)
        moved.apply_profile(profile)
        moved.filter_panel.set_pattern_drafts("unfinished text", "(?")
        moved.analyze()
        wait_until(lambda: moved.results_view.results_ready and not moved.session.is_busy)
        for page, line, name in ((first, 1, "Rotated"), (first, 2, "Stable"),
                                 (moved, 2, "Error"), (moved, 3, "Trailer")):
            source = SourceLocation(page.session.snapshot_id, line)
            view = page.results_view
            location = view.model.location(view.model.rows_for_source(source)[0]) if name == "Error" else source
            self.assertTrue(view.bookmarks.add(location, name))
            view.bookmarks.items[source].note = f"{name} note\nFollow up"
        self.window._select_document(moved)
        before, selected = self.window.capture_session()
        save_as("Investigation one")
        self.window.close()
        destination = self.original.rename(self.root / "relocated.log")
        destination.write_text(original_text.replace("original trailer", "different trailer"), encoding="utf-8")
        changed.write_text("unrelated entry\nstable entry\n", encoding="utf-8")
        profiles.delete(profile)

        first, moved, _ = reopen("Investigation one")
        self.assertIs(self.window._document, moved)
        self.assertEqual(self.window.capture_session(), (before, selected))
        self.assertTrue(moved.file_warning.isVisible())
        self.assertEqual(self.window.statusBar().currentMessage(), "")
        self.assertEqual(first.results_view.bookmarks.strip.tabText(0), "Unresolved - Rotated")
        self.window._select_document(first)
        first.results_view.set_source_active(True)
        stable = SourceLocation(first.session.snapshot_id, 2)
        first.results_view.bookmarks.activate(stable)
        wait_source(first.results_view)
        self.assertEqual(first.results_view.source_view.editor.caret.row, 1)
        self.window._select_document(moved)
        with patch("logreader.ui.qt_app.QFileDialog.getOpenFileName", return_value=(str(destination), "")):
            moved.file_warning.replace.click()
        wait_for_load(moved)
        expected = (before[0], replace(before[1], path=destination), before[2])
        self.assertEqual(self.window.capture_session(), (expected, selected))
        self.assertFalse(moved.file_warning.isVisible())
        self.assertEqual(self.window._tabs.tabToolTip(selected), str(destination))
        self.assertNotIn(os.path.normcase(str(self.original)), self.window._documents_by_path)
        self.assertEqual(moved.results_view.source_view.bookmarked_lines, {2})
        self.assertEqual(moved.results_view.bookmarks.strip.tabText(1), "Unresolved - Trailer")
        self.assertIsNone(moved.session.analysis)
        self.window.load_file(destination)
        self.assertIs(self.window._document, moved)
        self.assertEqual(self.window._tabs.count(), 3)
        self.window._analyze_button.click()
        wait_until(lambda: moved.results_view.results_ready and not moved.session.is_busy)
        record = moved.results_view.bookmarks.items[SourceLocation(moved.session.snapshot_id, 2)]
        self.assertEqual(moved.results_view.model.location(moved.results_view.model.resolve(record.location)),
                         record.location)
        save_as("Investigation two")
        raw = (self.store.directory / "Investigation two.lrsess").read_text(encoding="utf-8")
        for source_text in ("evidence-493", "stable entry", "different trailer", "third log contents"):
            self.assertNotIn(source_text, raw)
        self.window.close()
        first, moved, _ = reopen("Investigation two")
        self.assertEqual(self.window.capture_session(), (expected, selected))
        self.assertIs(self.window._document, moved)
        self.assertEqual(moved.session.lines, ("ERROR: evidence-493", "different trailer"))
        self.assertEqual(first.results_view.source_view.bookmarked_lines, {2})
        self.assertEqual(moved.results_view.source_view.bookmarked_lines, {2})
        self.warning.assert_not_called()

    @staticmethod
    def click(button):
        def respond(dialog):
            dialog.buttons.button(button).click()
            return dialog.result()
        return respond

    def open_original(self):
        self.window.load_file(self.original)
        wait_for_load(self.window._document)
        return self.window._document

    def test_closing_tab_only_proceeds_after_session_save_and_protects_later_note_edits(self):
        page = self.open_original()
        other = self.root / "second.log"
        other.write_text("other\n", encoding="utf-8")
        self.window.load_file(other)
        second = self.window._document
        wait_for_load(second)
        for document in (page, second):
            document.results_view.bookmarks.add(SourceLocation(document.session.snapshot_id, 1), "Check")
        before = self.window.capture_session()
        with patch.object(UnsavedBookmarksDialog, "exec", self.click(Button.Save)):
            with respond_to_dialog(SaveSessionDialog, self.click(Button.Cancel)):
                self.window.close_tab(0)
            self.assertEqual(self.window.capture_session(), before)
            self.assertTrue(page.has_unsaved_bookmarks)
            with respond_to_dialog(SaveSessionDialog, self.click(Button.Save)):
                self.window.close_tab(0)
        self.assertEqual(self.store.load_all().sessions[0].session.tabs, before[0])
        self.assertEqual(self.window.document_pages(), (second,))
        self.assertFalse(second.has_unsaved_bookmarks)

        second.results_view.bookmarks.items[SourceLocation(second.session.snapshot_id, 1)].note = "New evidence"
        with respond_to_dialog(UnsavedBookmarksDialog, self.click(Button.Cancel)):
            self.assertFalse(self.window.close())
        self.assertIs(self.window._document, second)
        with respond_to_dialog(UnsavedBookmarksDialog, self.click(Button.Discard)):
            self.assertTrue(self.window.close())

    def test_file_menu_rows_reach_the_right_edge(self):
        self.open_original()
        menu = self.menu
        menu.popup(QPoint(100, 100))
        self.addCleanup(menu.close)
        self.app.processEvents()
        for action in (self.open_file, self.reload, self.export, self.open, self.save):
            point = QPoint(menu.width() - 2, menu.actionGeometry(action).center().y())
            self.assertIs(menu.actionAt(point), action)

    def test_open_and_reload_shortcuts_refresh_only_the_selected_file(self):
        self.window.show()
        self.window.activateWindow()
        self.app.processEvents()
        other = self.root / "other.log"
        other.write_text("old\n", encoding="utf-8")
        with patch("logreader.ui.qt_app.QFileDialog.getOpenFileNames",
                   return_value=([str(self.original), str(other)], "")):
            QTest.keyClick(self.window.windowHandle(), Qt.Key.Key_O, Qt.KeyboardModifier.ControlModifier)
        first, second = (self.window._pages.widget(i) for i in range(2))
        for page in (first, second):
            wait_for_load(page)
        self.window._select_document(second)
        self.original.write_text("not reloaded\n", encoding="utf-8")
        other.write_text("new\n", encoding="utf-8")
        # Ensure the same-size edit is visible even on a coarse filesystem clock.
        modified = second.session.file_stat.st_mtime_ns + 2_000_000_000
        os.utime(other, ns=(modified, modified))
        tabs = self.window._tabs
        self.window._file_check_timer.setInterval(50)
        wait_until(lambda: all("File changed on disk" in tabs.tabToolTip(i) for i in range(2)))
        self.assertEqual(second.session.lines, ("old",))
        second.results_view._search_input.setFocus()
        QTest.keyClick(self.window.windowHandle(), Qt.Key.Key_F5)
        wait_for_load(second)
        self.assertIs(self.window._document, second)
        self.assertEqual(self.window._tabs.count(), 2)
        self.assertEqual(first.session.lines, ("original",))
        self.assertEqual(second.session.lines, ("new",))
        self.assertIn("File changed on disk", tabs.tabToolTip(0))
        self.assertEqual(tabs.tabToolTip(1), str(other))
        self.assertIsNone(second.session.analysis)

    def test_reload_disables_bookmark_edits_only_in_the_reloading_tab(self):
        contents = "first\nsecond\nthird\n"
        self.original.write_text(contents, encoding="utf-8")
        self.incoming.path.write_text("other\n", encoding="utf-8")
        self.window.load_files([self.incoming.path, self.original])
        active, page = self.window.document_pages()
        bookmarks = page.results_view.bookmarks
        for document in (page, active):
            wait_for_load(document)
            source = SourceLocation(document.session.snapshot_id, 1)
            marks = document.results_view.bookmarks
            marks.add(source, "First")
            marks.items[source].note = "Keep this note"
        bookmarks.add(SourceLocation(page.session.snapshot_id, 2), "Second")

        def actions(document, line, menu=None):
            if menu is None:
                menu = QMenu()
            location = SourceLocation(document.session.snapshot_id, line)
            document.results_view.bookmarks.add_menu_actions(menu, location)
            return {a.text(): a.isEnabled() for a in menu.actions() if not a.isSeparator()}

        self.original.unlink()
        for succeeds in (False, True):
            if succeeds:
                self.original.write_text(contents, encoding="utf-8")
            popup = QMenu()
            with patch.object(page._scheduler.loading, "submit") as submit:
                page.reload_file()
                self.assertFalse(any(actions(page, 1, popup).values()))
                self.assertFalse(actions(page, 2)["Add note"])
                self.assertFalse(actions(page, 3)["Add bookmark"])
                self.assertFalse(bookmarks.reorder_button.isEnabled())
                self.assertTrue(bookmarks.strip.isTabEnabled(0))
                self.assertTrue(actions(active, 1)["Open note"])
                popup.popup(QPoint(20, 20))
                submit.call_args.args[0].run()
            wait_for_load(page)
            self.assertEqual(page.session.load_error is None, succeeds)
            self.assertEqual(popup.isVisible(), not succeeds)
            popup.close()
            self.assertTrue(all(actions(page, 1).values()))
            self.assertTrue(actions(page, 3)["Add bookmark"])
            self.assertTrue(bookmarks.reorder_button.isEnabled())

    def test_reload_keeps_work_on_failure_and_refreshes_results_and_bookmarks_on_success(self):
        self.original.write_text("header\nERROR: stable\ntrailer\n", encoding="utf-8")
        page = self.open_original()
        view = page.results_view
        page.filter_panel.restore_snapshot(FilterSnapshot(context=0, enabled_patterns=("error_colon",),
                                                          max_lines_scanned=3))
        page.filter_panel.set_pattern_drafts("draft", "[")
        page.analyze()
        wait_until(lambda: not page.session.is_busy)
        source = SourceLocation(page.session.snapshot_id, 2)
        view.bookmarks.add(view.model.location(0), "Stable")
        view.bookmarks.items[source].note = "Keep this note"
        view.bookmarks.add(SourceLocation(page.session.snapshot_id, 3), "Trailer")
        saved = page.capture_session_tab()
        old_model = view.model
        view.set_source_active(True)
        self.original.unlink()
        self.window._check_open_files()
        wait_until(lambda: "File unavailable" in self.window._tabs.tabToolTip(0))
        self.reload.trigger()
        wait_for_load(page)
        self.assertEqual(self.window.statusBar().currentMessage(), "Reload failed. Showing previous contents.")
        self.assertIn("File unavailable", self.window._tabs.tabToolTip(0))
        self.assertIs(view.model, old_model)
        self.assertEqual(page.capture_session_tab(), saved)
        self.assertTrue(self.export.isEnabled())

        self.original.write_text("header\nERROR: stable\nchanged\nERROR: appended\n", encoding="utf-8")
        self.reload.trigger()
        self.assertFalse(self.reload.isEnabled())
        self.assertFalse(self.export.isEnabled())
        # A later edit must not trigger a second read and discard the restored bookmarks.
        page.filter_panel._limit_spin.setValue(10)
        wait_until(lambda: not page.session.is_busy)
        self.assertTrue(view.source_active)
        self.assertEqual(self.window._tabs.tabToolTip(0), str(self.original))
        self.assertEqual(page.session.analysis.line_count, 3)
        self.assertEqual([line.number for line in view.model.iter_lines()], [2, 4])
        self.assertEqual(page.capture_session_tab(), replace(saved, filters=replace(saved.filters, max_lines_scanned=10)))
        self.assertEqual(view.source_view.bookmarked_lines, {2})
        self.assertEqual(view.bookmarks.strip.tabText(1), "Unresolved - Trailer")
        self.assertTrue(self.export.isEnabled())

    def test_export_includes_the_full_numbered_report_before_background_loading_finishes(self):
        self.original.write_text("excluded\nbefore\nhit café\nafter\nignored\n" + "hit test\n" * 5000,
                                 encoding="utf-8")
        page = self.open_original()
        page.filter_panel.restore_snapshot(FilterSnapshot(
            enabled_patterns=(), custom_patterns=(PatternSnapshot("hit"),),
            max_lines_scanned=5004, context=1, combined_view=False,
        ))
        view = page.results_view
        view.results_prepared.connect(lambda: setattr(view.loader, "background", False))
        page.analyze()
        wait_until(lambda: view.results_ready)
        self.assertFalse(view.loader.done)
        view.rename_category("custom_1", "Service events")
        view.set_source_active(True)
        source_status = self.window.statusBar().currentMessage()
        target = self.root / "report.txt"
        with patch("logreader.ui.session_menu.QFileDialog.getSaveFileName", return_value=(str(target), "")) as save:
            self.export.trigger()
            self.assertEqual(Path(save.call_args.args[2]), self.root / "original-results.txt")
            self.assertEqual(self.window.statusBar().currentMessage(), source_status)
        wait_until(self.export.isEnabled)
        self.assertEqual(self.window.statusBar().currentMessage(), source_status)
        report = target.read_text(encoding="utf-8")
        self.assertIn("Only 5,004 of", report)
        self.assertIn("Service events - 5001 matches", report)
        self.assertIn("     2 | before\n>    3 | hit café\n     4 | after", report)
        self.assertNotIn("excluded", report)
        self.assertTrue(report.endswith("> 5005 | hit test\n"))
        self.warning.assert_not_called()

    def test_export_cancel_open_log_and_write_failure_leave_the_source_untouched(self):
        page = self.open_original()
        page.analyze()
        wait_until(lambda: not page.session.is_busy)
        with patch("logreader.ui.session_menu.QFileDialog.getSaveFileName",
                   side_effect=[("", ""), (str(self.original), ""), (str(self.root / "missing" / "report.txt"), "")]):
            self.export.trigger()
            self.warning.assert_not_called()
            self.export.trigger()
            self.assertIn("open in Logreader", self.warning.call_args.args[2])
            self.export.trigger()
            wait_until(self.export.isEnabled)
        self.assertEqual(self.warning.call_count, 2)
        self.assertEqual(self.original.read_text(encoding="utf-8"), "original\n")

    def test_recent_files_survive_restart_and_reopen_in_order(self):
        paths = [self.root / f"server-{i}.log" for i in range(9)]
        paths += [self.root / folder / "input&output.log" for folder in ("alpha", "beta")]
        for path in paths:
            path.parent.mkdir(exist_ok=True)
            path.write_text("INFO: opened\n", encoding="utf-8")
        self.window.load_files([*paths, self.root / "missing.log"])
        for index in range(self.window._tabs.count()):
            wait_for_load(self.window._pages.widget(index))
        self.window.close()
        self.new_window()
        menu = self.menu

        def entries():
            menu.popup(QPoint(100, 100))
            self.app.processEvents()
            actions = menu.actions()
            heading = actions.index(self.save) + 1
            self.assertEqual(actions[heading].text(), "Recent files")
            self.assertFalse(actions[heading].isEnabled())
            recent = actions[heading + 1]
            tip = hover_tip(menu, menu.actionGeometry(recent).center())
            path = Path(recent.toolTip())
            self.assertEqual(tip.accessibleName(), f"{path.name}\n{path.parent}")
            menu.close()
            self.assertFalse(tip.isVisible())
            return actions[heading + 1:]

        actions = entries()
        self.assertEqual([action.toolTip() for action in actions], [str(p) for p in paths[:0:-1]])
        self.assertEqual([a.text() for a in actions[:2]],
                         ["input&&output.log - beta", "input&&output.log - alpha"])
        self.assertEqual(actions[-1].text(), "server-1.log")
        self.assertTrue(all(not action.icon().isNull() for action in actions))
        actions[-1].trigger()
        page = self.window._document
        wait_for_load(page)
        self.assertEqual(page.session.path, paths[1])
        most_recent = entries()[0]
        self.window.load_file(paths[2])
        loading = self.window._document
        most_recent.trigger()
        wait_for_load(loading)
        self.assertIs(self.window._document, page)
        self.assertEqual(self.window._tabs.count(), 2)
        self.assertEqual([a.toolTip() for a in entries()],
                         [str(paths[1]), str(paths[2]), *(str(p) for p in paths[:2:-1])])

    def test_file_actions_create_unique_snapshots_and_require_tabs_to_save(self):
        self.assertEqual([action.text() for action in self.menu.actions()], [
            "Log files", "Open file…", "Reload file", "Export results…", "Sessions", "Open session…", "Save session…",
        ])
        self.assertTrue(self.open_file.isEnabled())
        self.assertFalse(self.reload.isEnabled())
        self.assertFalse(self.export.isEnabled())
        self.assertFalse(self.save.isEnabled())
        self.assertTrue(self.open.isEnabled())
        self.open_original()
        self.assertTrue(self.reload.isEnabled())
        self.assertFalse(self.export.isEnabled())
        self.assertTrue(self.save.isEnabled())
        instant = datetime(2026, 11, 2, 10, 11, 12, tzinfo=timezone.utc)
        base = instant.astimezone().strftime("%Y-%m-%d %H-%M-%S")

        def save_default(dialog):
            self.assertEqual(dialog.name_input.text(), base)
            # Another writer takes the suggestion while the dialog is open.
            self.store.save((self.incoming,), 0, saved_at=instant)
            return self.click(Button.Save)(dialog)

        with patch("logreader.ui.session_menu.datetime", wraps=datetime) as clock, \
                patch.object(SaveSessionDialog, "exec", save_default):
            clock.now.return_value = instant
            self.save.trigger()
        self.assertEqual(self.store.load(self.store.directory / f"{base}.lrsess").tabs, (self.incoming,))
        snapshot = self.store.load(self.store.directory / f"{base} (2).lrsess")
        self.assertEqual((snapshot.tabs, snapshot.selected_tab), self.window.capture_session())
        self.window.close_tab(0)
        self.assertFalse(self.save.isEnabled())

    def test_custom_name_can_be_corrected_and_overwrite_requires_an_explicit_choice(self):
        self.open_original()
        path = self.store.save((self.incoming,), 0, name="Incident")
        before = path.read_bytes()

        def choose_name(dialog):
            dialog.name_input.setText("../invalid")
            dialog.accept()
            self.assertIn("filename", dialog.error_label.toPlainText())
            dialog.name_input.setText("Incident")
            self.assertFalse(dialog.name_input.property("invalid"))
            with patch.object(CompactDialog, "exec", self.click(Button.Cancel)):
                dialog.accept()
            self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
            self.assertEqual(path.read_bytes(), before)
            with patch.object(CompactDialog, "exec", self.click(Button.Yes)):
                dialog.accept()
            return dialog.result()

        with patch.object(SaveSessionDialog, "exec", choose_name):
            self.save.trigger()
        self.assertEqual(self.store.load(path).tabs, self.window.capture_session()[0])
        self.assertEqual(list(self.store.directory.iterdir()), [path])

    def test_list_orders_sessions_reports_damage_and_rereads_changed_files(self):
        original = self.open_original()
        original.results_view.bookmarks.add(SourceLocation(original.session.snapshot_id, 1), "Unsaved")
        earlier = datetime.now(timezone.utc) - timedelta(days=1)
        stale = self.store.save((self.incoming,), 0, name="Earlier", saved_at=earlier)
        self.store.save((self.incoming,), 0, name="Latest")
        broken = self.store.directory / "broken.lrsess"
        broken.write_bytes(b"{")

        def choose(dialog):
            rows = [dialog.list.topLevelItem(i) for i in range(dialog.list.topLevelItemCount())]
            self.assertEqual([row.text(0) for row in rows], ["Latest", "Earlier", "broken.lrsess"])
            self.assertEqual(rows[2].text(1), "Could not load")
            stale.write_bytes(b"bad")
            for index, path in ((2, broken), (1, stale)):
                dialog.list.setCurrentItem(rows[index])
                dialog.accept()
                self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
                self.assertIn(path.name, self.warning.call_args.args[2])
                self.assertIs(self.window._document, original)
            dialog.list.setCurrentItem(rows[0])
            dialog.list.itemActivated.emit(rows[0], 0)
            return dialog.result()

        with patch.object(OpenSessionDialog, "exec", choose), \
                patch.object(ReplaceTabsDialog, "exec", self.click(Button.Discard)), \
                patch.object(UnsavedBookmarksDialog, "exec") as duplicate:
            self.open.trigger()
        duplicate.assert_not_called()
        self.assertEqual(self.window.capture_session(), ((self.incoming,), 0))

    def test_session_divider_clears_highlight_on_release_until_hovered_again(self):
        self.store.save((self.incoming,), 0, name="Example")
        dialog = OpenSessionDialog(self.window)
        self.addCleanup(dialog.close)
        dialog.show()
        self.app.processEvents()
        handle = dialog.splitter.handle(1)
        window = dialog.windowHandle()
        start = handle.mapTo(dialog, handle.rect().center())
        end = start + QPoint(40, 0)

        def grip_color():
            image = handle.grab().toImage()
            return image.pixelColor(image.rect().center()).name()

        QTest.mouseMove(window, start)
        QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(window, end)
        self.assertEqual(handle.mapTo(dialog, handle.rect().center()), end)
        self.assertEqual(grip_color(), THEME_COLORS["ui_accent"])
        QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=end)
        self.assertEqual(grip_color(), THEME_COLORS["ui_border_strong"])
        QTest.mouseMove(window, start)
        QTest.mouseMove(window, end)
        self.assertEqual(grip_color(), THEME_COLORS["ui_accent"])

    def test_session_rows_keep_their_height_and_open_from_the_saved_column_after_resizing(self):
        earlier = datetime(2026, 2, 3, 14, 25, 36).astimezone()
        self.store.save((self.incoming,), 0, name="Earlier", saved_at=earlier)
        self.store.save((self.incoming,), 0, name="Latest", saved_at=earlier + timedelta(days=1))
        dialog = OpenSessionDialog(self.window)
        self.addCleanup(dialog.close)
        dialog.show()
        sessions = dialog.list
        row = sessions.topLevelItem(1)
        self.assertEqual(sessions.visualItemRect(row).height(), 43)

        dialog.resize(dialog.minimumSize())
        self.app.processEvents()
        QTest.keyClick(sessions, Qt.Key.Key_End)
        saved = sessions.visualRect(sessions.indexFromItem(row, 1))
        self.assertEqual(saved.height(), 43)
        self.assertTrue(sessions.viewport().rect().contains(saved))
        QTest.mouseClick(sessions.viewport(), Qt.MouseButton.LeftButton, pos=saved.center())
        QTest.mouseDClick(sessions.viewport(), Qt.MouseButton.LeftButton, pos=saved.center())
        self.assertEqual(dialog.selected_session.name, "Earlier")

    def test_sorting_keeps_the_selected_session_and_its_tab_preview_together(self):
        earlier = datetime(2025, 12, 31, 14, 25, 36).astimezone()
        other = replace(self.incoming, path=self.root / "archive" / self.incoming.path.name)
        self.store.save((self.incoming,), 0, name="alpha", saved_at=earlier)
        self.store.save((other, self.incoming), 1, name="Beta", saved_at=earlier + timedelta(days=1))
        dialog = OpenSessionDialog(self.window)
        self.addCleanup(dialog.close)
        dialog.show()
        sessions = dialog.list
        header = sessions.header()

        def sort(column):
            point = QPoint(header.sectionViewportPosition(column) + 20, header.height() // 2)
            QTest.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=point)

        def preview_paths():
            files = dialog.preview.files
            return [files.item(i).toolTip() for i in range(files.count())]

        sort(0)
        self.assertEqual(sessions.topLevelItem(0).text(0), "alpha")
        self.assertIs(sessions.currentItem(), sessions.topLevelItem(1))
        self.assertEqual(preview_paths(), [str(other.path), str(self.incoming.path)])
        self.assertIn("14:25:36", dialog.preview.saved.text())
        self.assertTrue(sessions.visualItemRect(sessions.currentItem()).contains(dialog.delete_button.geometry()))
        sort(1)
        self.assertEqual(sessions.topLevelItem(0).text(0), "Beta")
        sort(1)
        self.assertEqual(sessions.topLevelItem(0).text(0), "alpha")
        QTest.keyClick(sessions, Qt.Key.Key_Home)
        self.assertEqual(preview_paths(), [str(self.incoming.path)])

    def test_delete_confirms_the_selected_session_and_keeps_the_dialog_open(self):
        page = self.open_original()
        tabs, selected = self.window.capture_session()
        first = self.store.save(tabs, selected, name="Keep")
        target = self.store.save(tabs, selected, name="Investigation").rename(self.store.directory / "renamed.lrsess")
        dialog = OpenSessionDialog(self.window)
        self.addCleanup(dialog.close)
        dialog.show()
        row = next(dialog.list.topLevelItem(i) for i in range(2)
                   if dialog.list.topLevelItem(i).text(0) == "Investigation")
        dialog.list.setCurrentItem(row)

        def cancel(prompt):
            self.assertEqual(prompt.target.toPlainText(), "Investigation")
            self.assertIn("1 saved tab", [label.toPlainText() for label in prompt.findChildren(TextBlock)])
            self.assertIn("Your log files will stay on disk", prompt.message.toPlainText())
            self.assertTrue(prompt.buttons.button(Button.Cancel).isDefault())
            return self.click(Button.Cancel)(prompt)

        with patch.object(CompactDialog, "exec", cancel):
            dialog.delete_button.click()
        self.assertTrue(target.exists())
        self.assertIs(dialog.list.currentItem(), row)
        with patch.object(CompactDialog, "exec", self.click(Button.Yes)), \
                patch.object(Path, "unlink", side_effect=PermissionError("File in use")):
            dialog.delete_button.click()
        self.warning.assert_called_once()
        self.assertEqual(self.warning.call_args.args, (dialog, "Could not delete session", "File in use"))
        self.assertEqual(self.warning.call_args.kwargs["subject"], target.name)
        self.assertTrue(target.exists())
        self.assertIs(dialog.list.currentItem(), row)

        dialog.resize(dialog.minimumSize())
        self.app.processEvents()
        with patch.object(CompactDialog, "exec", self.click(Button.Yes)):
            dialog.delete_button.click()
            self.assertFalse(target.exists())
            self.assertTrue(first.exists())
            self.assertEqual(dialog.list.currentItem().text(0), "Keep")
            self.assertTrue(dialog.isVisible())
            dialog.delete_button.click()
        self.assertTrue(dialog.isVisible())
        self.assertEqual(dialog.size(), dialog.minimumSize())
        self.assertFalse(first.exists())
        empty = dialog.list.topLevelItem(0)
        self.assertEqual(empty.text(0), "No saved sessions")
        self.assertEqual(dialog.height(), 395)
        self.assertFalse(dialog.preview.isVisible())
        self.assertTrue(dialog.list.viewport().rect().contains(dialog.list.visualItemRect(empty)))
        self.assertFalse(dialog.delete_button.isEnabled())
        self.assertFalse(dialog.buttons.button(Button.Open).isEnabled())
        self.assertIs(self.window._document, page)
        self.assertEqual(self.window.capture_session(), (tabs, selected))
        self.assertTrue(self.original.exists())

    def test_browse_opens_external_session_from_an_empty_workspace(self):
        outside = SessionStore(self.root / "external")
        path = outside.save((self.incoming,), 0, name="External")

        def browse(dialog):
            self.assertFalse(dialog.buttons.button(Button.Open).isEnabled())
            with patch("logreader.ui.session_menu.QFileDialog.getOpenFileName",
                       side_effect=[("", ""), (str(path), "")]) as picker:
                dialog.browse_button.click()
                self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
                dialog.browse_button.click()
                self.assertIn("*.lrsess", picker.call_args.args[-1])
            return dialog.result()

        with patch.object(OpenSessionDialog, "exec", browse), \
                patch.object(ReplaceTabsDialog, "exec", side_effect=AssertionError("No tabs to replace")):
            self.open.trigger()
        self.assertEqual(self.window.capture_session(), ((self.incoming,), 0))
        self.assertFalse(self.store.directory.exists())

    def test_cancel_or_failed_save_keeps_current_workspace_and_success_saves_before_replacing(self):
        original = self.open_original()
        original.results_view.bookmarks.add(SourceLocation(original.session.snapshot_id, 1), "Keep")
        original.filter_panel.set_pattern_drafts("work in progress", "")
        before = self.window.capture_session()
        self.store.save((self.incoming,), 0, name="Incoming")

        def failed_save(dialog):
            with patch.object(SessionStore, "save", side_effect=SessionError("Disk full")):
                dialog.accept()
            self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
            self.assertIn("Disk full", dialog.error_label.toPlainText())
            self.assertFalse(dialog.name_input.property("invalid"))
            return self.click(Button.Cancel)(dialog)

        def cancel_replace(dialog):
            current, incoming = dialog.findChildren(QTreeWidget)
            self.assertEqual(current.topLevelItem(0).text(0), self.original.name)
            self.assertEqual(incoming.topLevelItem(0).text(0), self.incoming.path.name)
            self.assertTrue(dialog.buttons.button(Button.Cancel).isDefault())
            self.assertTrue(dialog.buttons.button(Button.Save).property("primary"))
            self.assertEqual(dialog.buttons.button(Button.Discard).text(), "Replace tab")
            QTest.keyClick(dialog, Qt.Key.Key_Return)

        with patch.object(OpenSessionDialog, "exec", self.click(Button.Open)):
            with respond_to_dialog(ReplaceTabsDialog, cancel_replace), \
                    patch.object(SaveSessionDialog, "exec", side_effect=AssertionError("Save after cancel")):
                self.open.trigger()
            self.assertIs(self.window._document, original)
            with patch.object(ReplaceTabsDialog, "exec", self.click(Button.Save)):
                for respond in (self.click(Button.Cancel), failed_save):
                    with patch.object(SaveSessionDialog, "exec", respond):
                        self.open.trigger()
                    self.assertIs(self.window._document, original)
                    self.assertEqual(self.window.capture_session(), before)
                    self.assertTrue(original.has_unsaved_bookmarks)
                    self.assertEqual(len(self.store.load_all().sessions), 1)

                def save_current(dialog):
                    dialog.name_input.setText("Before switching")
                    return self.click(Button.Save)(dialog)

                with patch.object(SaveSessionDialog, "exec", save_current):
                    self.open.trigger()
        preserved = self.store.load(self.store.directory / "Before switching.lrsess")
        self.assertEqual((preserved.tabs, preserved.selected_tab), before)
        self.assertEqual(self.window.capture_session(), ((self.incoming,), 0))
