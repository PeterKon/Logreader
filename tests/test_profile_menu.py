import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFontDatabase, QFontMetrics
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QMenu

from logreader.appearance import (
    AppearanceSettings,
    default_appearance_path,
    save_default_appearance,
)
from logreader.filter_snapshot import FilterSnapshot, PatternSnapshot
from logreader.profiles import Profile, ProfileError, default_profile_path
from logreader.regex_presets import REGEX_PRESET_NAMES
from logreader.sessions import SessionStore
from logreader.ui.dialogs import CompactDialog
from logreader.ui.profile_errors import ProfileLoadDialog
from logreader.ui.profile_menu import (
    ProfileDeletionDialog,
    ProfileNameDialog,
    ProfileOverwriteDialog,
)
from logreader.ui.qt_app import LogreaderWindow
from logreader.ui.theme import THEME_COLORS
from qt_helpers import (
    capture_analysis,
    qt_application,
    respond_to_dialog,
    retire_window,
    trigger_pattern_action,
    wait_for_load,
    wait_until,
)


class ProfileMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt_application()

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        environment = patch.dict(os.environ, {
            "LOGREADER_PROFILE_DIR": str(self.root / "profiles"), "LOGREADER_SETTINGS_DIR": str(self.root),
        })
        environment.start()
        self.addCleanup(environment.stop)
        warnings = patch("logreader.ui.profile_menu.show_warning")
        self.warning = warnings.start()
        self.addCleanup(warnings.stop)
        self.window = LogreaderWindow()
        self.addCleanup(retire_window, self.window)
        self.controller = self.window._profiles_menu

    def open_log(self, name, contents="ERROR: first\nWARNING: second\nINFO: other\n"):
        path = self.root / name
        path.write_text(contents, encoding="utf-8")
        self.window.load_file(path)
        page = self.window._document
        wait_for_load(page)
        return page

    def analyze(self, page):
        page.analyze()
        wait_until(lambda: not page.session.is_busy)
        self.assertIsNotNone(page.session.analysis)

    def menu_action(self, text):
        return next(action for action in self.controller.menu.actions() if action.isVisible() and action.text() == text)

    def menu_labels(self):
        return [action.text() for action in self.controller.menu.actions() if action.isVisible()]

    def preset_action(self, text):
        return next(action for action in self.menu_action("Presets").menu().actions() if action.text() == text)

    def answer(self, action, choice):
        dialogs = []

        def respond(dialog):
            dialogs.append(dialog)
            dialog.buttons.button(choice).click()
            return dialog.result()

        with patch.object(CompactDialog, "exec", respond):
            action.trigger()
        dialog, = dialogs
        self.assertTrue(dialog.buttons.button(QDialogButtonBox.StandardButton.No).isDefault())
        return dialog

    def default_actions(self, title):
        settings = self.window.title_menus.findChild(QMenu, "settingsMenu")
        default = next(action for action in settings.actions() if action.text() == title)
        overwrite, restore = default.menu().actions()
        self.assertEqual([overwrite.text(), restore.text()],
                         ["Use settings from current tab", "Restore factory defaults"])
        return overwrite, restore

    def test_default_profile_applies_a_copy_to_new_files_and_restores_factory_settings(self):
        button = QDialogButtonBox.StandardButton
        overwrite, restore = self.default_actions("Patterns and options")
        self.assertFalse(overwrite.isEnabled())
        self.assertFalse(restore.isEnabled())

        page = self.open_log("first.log")
        factory = page.filter_panel.capture_snapshot()
        sessions = SessionStore(self.root / "sessions")
        session = sessions.load(sessions.save(*self.window.capture_session()))
        profile = Profile("Investigation", replace(factory, context=17, max_lines_scanned=1,
                          custom_patterns=(PatternSnapshot("retry", match_case=True),)))
        self.controller.store.create(profile)
        page.apply_profile(profile)
        page.filter_panel._context_spin.setValue(21)
        page.filter_panel.set_pattern_drafts("unfinished", "")
        expected = page.filter_panel.capture_snapshot()
        prompt = self.answer(overwrite, button.No)
        self.assertTrue(prompt.buttons.button(button.Yes).property("primary"))
        self.assertEqual(prompt.target.toPlainText(), "first.log")
        self.assertIn("21 lines before and after", [item.text() for item in prompt.findChildren(QLabel)])
        self.assertFalse(default_profile_path().exists())
        self.answer(overwrite, button.Yes)
        self.assertTrue(restore.isEnabled())
        self.assertEqual(self.controller.store.get(profile.profile_id), profile)
        page.filter_panel._context_spin.setValue(30)

        reopened = LogreaderWindow()
        self.addCleanup(retire_window, reopened)
        self.assertTrue(reopened.load_file(page.session.path))
        new = reopened._document
        wait_for_load(new)
        self.assertEqual(new.filter_panel.capture_snapshot(), expected)
        self.assertEqual(new.session.lines, ("INFO: other",))
        self.assertIsNone(new.applied_profile)
        self.assertEqual(new.filter_panel.pattern_drafts(), ("", ""))
        reopened.restore_session(session)
        restored = reopened._document
        wait_for_load(restored)
        self.assertEqual(restored.filter_panel.capture_snapshot(), factory)
        self.assertEqual(len(restored.session.lines), 3)

        self.window.close_tab(0)
        self.assertFalse(overwrite.isEnabled())
        saved = default_profile_path().read_bytes()
        self.answer(restore, button.No)
        self.assertEqual(default_profile_path().read_bytes(), saved)
        self.answer(restore, button.Yes)
        self.assertFalse(restore.isEnabled())
        self.assertFalse(default_profile_path().exists())
        self.assertEqual(self.open_log("next.log").filter_panel.capture_snapshot(), factory)

    @patch("logreader.ui.qt_app.confirm_action", return_value=True)
    def test_invalid_default_can_be_restored_and_invalid_filters_cannot_overwrite_it(self, _confirm):
        overwrite, restore = self.default_actions("Patterns and options")
        path = default_profile_path()
        path.write_text("broken", encoding="utf-8")
        with patch("logreader.ui.qt_app.show_warning") as warning:
            page = self.open_log("first.log")
            warning.assert_called_once()
            self.assertEqual(page.filter_panel.capture_snapshot(), FilterSnapshot())
            overwrite.trigger()
            saved = path.read_bytes()
            page.filter_panel.restore_snapshot(FilterSnapshot(regex_patterns=(PatternSnapshot("["),)))
            warning.reset_mock()
            overwrite.trigger()
            warning.assert_called_once()
            self.assertIn("Invalid regex", warning.call_args.args[-1])
            self.assertEqual(path.read_bytes(), saved)
            path.write_text("broken again", encoding="utf-8")
            restore.trigger()
            self.assertFalse(path.exists())

    @patch.object(QFontDatabase, "hasFamily", new=lambda family: True)
    def test_default_appearance_uses_tab_font_zoom_and_wrapping_for_new_tabs(self):
        button = QDialogButtonBox.StandardButton
        overwrite, restore = self.default_actions("Font, zoom and line wrapping")
        self.assertFalse(overwrite.isEnabled())
        self.assertFalse(restore.isEnabled())
        page = self.open_log("original.log")
        view = page.results_view
        factory_size = view.editor.font().pointSizeF()
        view.set_source_active(True)
        view.set_viewer_font("Consolas")
        view.zoom(3)
        view._line_wrap_check.setChecked(True)
        saved_size = view.source_view.editor.font().pointSizeF()
        self.assertGreater(saved_size, factory_size)
        prompt = self.answer(overwrite, button.No)
        self.assertIn("Consolas", [item.text() for item in prompt.findChildren(QLabel)])
        self.assertIn(f"{saved_size:g} pt", [item.text() for item in prompt.findChildren(QLabel)])
        self.assertFalse(default_appearance_path().exists())
        self.answer(overwrite, button.Yes)
        self.assertTrue(restore.isEnabled())
        self.assertFalse(default_profile_path().exists())
        self.assertEqual(self.window.statusBar().currentMessage(), "3 lines shown - UTF-8")
        self.assertEqual(view.editor.font().pointSizeF(), saved_size)

        reopened = LogreaderWindow()
        self.addCleanup(retire_window, reopened)
        reopened.load_file(page.session.path)
        new = reopened._document
        wait_for_load(new)
        reading = new.results_view
        self.assertFalse(reading.source_active)
        self.assertTrue(reading._line_wrap_check.isChecked())
        self.assertEqual(reading.editor.font().pointSizeF(), saved_size)
        self.assertEqual(reading.source_view.editor.font().pointSizeF(), saved_size)
        self.analyze(new)
        self.assertEqual(reading.editor.font().family(), "Consolas")
        self.assertEqual(reading.source_view.editor.font().family(), "Consolas")
        reading.zoom(-1)
        self.assertLess(reading.editor.font().pointSizeF(), saved_size)
        self.assertEqual(reading.source_view.editor.font().pointSizeF(), reading.editor.font().pointSizeF())
        reading.reset_zoom()
        self.assertEqual(reading.editor.font().pointSizeF(), saved_size)
        self.assertEqual(reading.source_view.editor.font().pointSizeF(), saved_size)
        self.assertTrue(reading.editor.requested_wrapping)

        self.window.close_tab(0)
        self.assertFalse(overwrite.isEnabled())
        self.answer(restore, button.No)
        self.assertTrue(default_appearance_path().exists())
        self.answer(restore, button.Yes)
        self.assertFalse(restore.isEnabled())
        self.assertEqual(self.window.statusBar().currentMessage(), "")
        self.assertEqual(reading.editor.font().pointSizeF(), saved_size)
        next_view = self.open_log("factory.log").results_view
        self.assertEqual(next_view.editor.font().family(), "Courier Logline")
        self.assertEqual(next_view.editor.font().pointSizeF(), factory_size)
        self.assertFalse(next_view._line_wrap_check.isChecked())

    def test_legacy_and_unavailable_fonts_preserve_saved_zoom_and_wrapping(self):
        path = default_appearance_path()
        path.write_text('{"version":1,"font_size_points":12,"line_wrapping":true}', encoding="utf-8")
        expected = AppearanceSettings(12, True, "Courier New")
        with patch.object(QFontDatabase, "hasFamily", side_effect=lambda family: family != "Consolas"):
            legacy = self.open_log("legacy.log").results_view
            self.assertEqual(legacy.capture_appearance(), expected)
            for family in ("Courier New", "Cascadia Mono", "Lucida Sans Typewriter"):
                with self.subTest(font=family):
                    path.write_text(
                        f'{{"version":2,"font_family":"{family}","font_size_points":12,"line_wrapping":true}}',
                        encoding="utf-8",
                    )
                    saved = self.open_log(f"{family}.log").results_view
                    self.assertEqual(saved.capture_appearance(), expected)
            save_default_appearance(replace(expected, font_family="Consolas"))
            original = path.read_bytes()
            fallback = self.open_log("unavailable.log").results_view
            self.assertEqual(fallback.capture_appearance(), AppearanceSettings(12, True, "Courier Logline"))
            self.assertEqual(path.read_bytes(), original)
            fonts = {a.data(): a for a in self.window._font_menu.actions() if a.isCheckable()}
            self.assertTrue(fonts["Courier Logline"].isChecked())
            self.assertFalse(fonts["Consolas"].isEnabled())

    def test_damaged_appearance_uses_factory_appearance_and_preserves_default_profile(self):
        page = self.open_log("first.log")
        page.filter_panel._limit_spin.setValue(1)
        self.answer(self.default_actions("Patterns and options")[0], QDialogButtonBox.StandardButton.Yes)
        saved_profile = default_profile_path().read_bytes()
        path = default_appearance_path()
        path.write_text('{"version":1,"font_size_points":-3,"line_wrapping":true}', encoding="utf-8")
        with patch("logreader.ui.qt_app.show_warning") as warning:
            second = self.open_log("second.log")
        warning.assert_called_once()
        self.assertEqual(second.filter_panel.capture_snapshot().max_lines_scanned, 1)
        self.assertEqual(second.results_view.capture_appearance(), page.results_view.capture_appearance())
        self.answer(self.default_actions("Font, zoom and line wrapping")[1], QDialogButtonBox.StandardButton.Yes)
        self.assertFalse(path.exists())
        self.assertEqual(default_profile_path().read_bytes(), saved_profile)

    def profile_action(self, profile):
        return next(action for action in self.menu_action("Saved profiles").menu().actions()
                    if action.data() == profile.profile_id)

    def show_menu(self, submenu=None):
        self.window.show()
        self.controller.menu.popup(QPoint(80, 80))
        self.app.processEvents()
        return self.open_submenu(submenu) if submenu else self.controller.menu

    def open_submenu(self, title):
        menu = self.controller.menu
        action = self.menu_action(title)
        menu.setActiveAction(action)
        QTest.keyClick(menu, Qt.Key.Key_Right)
        wait_until(action.menu().isVisible)
        return action.menu()

    def use_profile_options(self, open_options, choice=None):
        inspected = []
        errors = []

        def respond():
            menu = self.app.activePopupWidget()
            try:
                self.assertIsNotNone(menu)
                self.assertEqual(menu.objectName(), "profileOptionsMenu")
                self.assertEqual([action.text() for action in menu.actions()], ["Overwrite with current settings…", "Rename…", "Delete…"])
                page = self.window._document
                self.assertEqual(menu.actions()[0].isEnabled(), page is not None and not page.session.is_busy)
                for action in menu.actions():
                    # The full row must respond and highlight, including past the label.
                    point = QPoint(menu.width() - 3, menu.actionGeometry(action).center().y())
                    QTest.mouseMove(menu, point)
                    self.assertEqual(menu.actionAt(point), action)
                self.assertTrue(self.controller._row_options.outline.isVisible())
                self.assertFalse(self.controller._row_options.button.isVisible())
                inspected.append(menu.objectName())
                if choice is None:
                    QTest.keyClick(menu, Qt.Key.Key_Escape)
                else:
                    action = next(action for action in menu.actions() if action.text() == choice)
                    QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(action).center())
            except Exception as error:
                errors.append(error)
            finally:
                if menu is not None:
                    menu.close()

        QTimer.singleShot(0, respond)
        open_options()
        self.app.processEvents()
        if errors:
            raise errors[0]
        self.assertEqual(inspected, ["profileOptionsMenu"])

    def test_menu_empty_state_tab_selection_and_reopening_discover_saved_profiles(self):
        self.controller.menu.aboutToShow.emit()
        self.assertEqual(self.menu_labels(), [
            "Browse", "No saved profiles", "Presets", "Open profiles folder",
            "Current tab", "Save as new profile…",
        ])
        presets = self.menu_action("Presets")
        self.assertEqual([action.text() for action in presets.menu().actions()],
                         ["Service failures / recovery", "Crashes / startup failures", "HTTP errors",
                          "Database issues", "Failures with request IDs", "File errors with paths"])
        self.assertFalse(self.menu_action("Save as new profile…").isEnabled())
        self.assertFalse(self.menu_action("No saved profiles").isEnabled())
        self.assertFalse(presets.isEnabled())
        self.assertTrue(self.menu_action("Open profiles folder").isEnabled())
        self.assertFalse(self.controller.store.directory.exists())
        first = self.open_log("first.log")
        self.assertTrue(presets.isEnabled())
        empty = self.menu_action("No saved profiles")
        self.assertFalse(empty.isEnabled())
        self.assertIsNone(empty.menu())
        alpha = Profile("Alpha & beta", FilterSnapshot(context=9))
        zulu = Profile("Zulu", FilterSnapshot(context=12))
        self.controller.store.save(zulu)
        self.controller.store.save(alpha)
        self.controller.menu.aboutToShow.emit()
        saved = self.menu_action("Saved profiles")
        self.assertTrue(saved.isEnabled())
        self.assertEqual([action.text() for action in saved.menu().actions()], ["Alpha && beta", "Zulu"])
        self.assertTrue(self.profile_action(alpha).isEnabled())
        self.profile_action(alpha).trigger()
        self.assertEqual(first.applied_profile, alpha)
        self.assertEqual(self.menu_labels(), [
            "Browse", "Saved profiles", "Presets", "Open profiles folder",
            "Alpha & beta", "Save changes…", "Save as new profile…",
        ])
        self.assertFalse(self.menu_action("Save changes…").isEnabled())
        self.assertTrue(self.profile_action(alpha).isChecked())
        self.assertEqual(first.status_message, "")
        second = self.open_log("second.log")
        self.assertIsNone(second.applied_profile)
        self.assertIn("Current tab", self.menu_labels())
        self.assertNotIn("Save changes…", self.menu_labels())
        self.assertFalse(self.profile_action(alpha).isChecked())
        self.assertFalse(saved.isChecked())
        self.profile_action(zulu).trigger()
        self.window._select_document(first)
        self.assertIn("Alpha & beta", self.menu_labels())
        self.assertTrue(saved.isChecked())
        self.assertTrue(self.profile_action(alpha).isChecked())
        self.assertFalse(self.profile_action(zulu).isChecked())
        self.assertEqual(second.applied_profile, zulu)
        self.window.close_tab(0)
        self.window.close_tab(0)
        self.assertFalse(self.menu_action("Save as new profile…").isEnabled())
        self.assertFalse(self.profile_action(alpha).isEnabled())
        reopened = LogreaderWindow()
        try:
            reopened._profiles_menu.refresh()
            self.assertEqual(reopened._profiles_menu._profiles, (alpha, zulu))
        finally:
            retire_window(reopened)

    def test_presets_submenu_keeps_same_named_saved_profile_separate(self):
        saved = Profile("HTTP errors", FilterSnapshot(context=9))
        self.controller.store.save(saved)
        page = self.open_log("active.log")
        self.controller.apply(saved)
        menu = self.show_menu()
        self.addCleanup(menu.close)
        self.assertTrue(self.menu_action("Saved profiles").isChecked())
        self.assertFalse(self.menu_action("Presets").isChecked())
        submenu = self.open_submenu("Presets")
        preset = self.preset_action(saved.name)
        QTest.mouseClick(submenu, Qt.MouseButton.RightButton, pos=submenu.actionGeometry(preset).center())
        self.assertEqual(page.applied_profile, saved)
        self.assertFalse(self.controller._row_options.button.isVisible())
        submenu.setActiveAction(preset)
        QTest.keyClick(submenu, Qt.Key.Key_Return)
        self.assertEqual(page.applied_profile.profile_id, preset.data())
        self.assertTrue(menu.isVisible())
        self.assertTrue(submenu.isVisible())
        self.assertTrue(self.preset_action(saved.name).isChecked())
        self.assertFalse(self.profile_action(saved).isChecked())
        self.assertTrue(self.menu_action("Presets").isChecked())
        self.assertFalse(self.menu_action("Saved profiles").isChecked())
        self.assertIn("HTTP errors", self.menu_labels())
        self.assertNotIn("Save changes…", self.menu_labels())
        page.filter_panel._context_spin.setValue(17)
        self.assertIn("HTTP errors (modified)", self.menu_labels())
        self.assertNotIn("Save changes…", self.menu_labels())

    def test_modified_presets_fit_in_full_without_resizing_the_open_menu(self):
        page = self.open_log("active.log")
        menu = self.show_menu()
        self.addCleanup(menu.close)
        width = menu.width()
        presets = self.open_submenu("Presets")
        for action in presets.actions():
            name = action.property("profileName")
            with self.subTest(preset=name):
                action.trigger()
                page.filter_panel._context_spin.setValue(17)
                self.app.processEvents()
                title = f"{name} (modified)"
                heading = self.menu_action(title).defaultWidget()
                self.assertEqual(heading.findChild(QLabel).text(), title)
                self.assertEqual(menu.width(), width)

    def test_saved_heading_reserves_width_and_truncates_only_the_end_of_the_name(self):
        page = self.open_log("active.log")
        menu = self.show_menu()
        self.addCleanup(menu.close)
        self.assertEqual(menu.width(), 276)
        menu.close()

        profile = Profile("Production database connection timeouts and retries across all regions", FilterSnapshot())
        self.controller.store.create(profile)
        self.show_menu()
        self.assertEqual(menu.width(), 334)
        self.assertEqual(menu.actionGeometry(self.menu_action("Presets")).right(), menu.width() - 2)
        self.profile_action(profile).trigger()
        for suffix in ("", " (modified)"):
            if suffix:
                page.filter_panel._context_spin.setValue(17)
            self.app.processEvents()
            heading = self.menu_action(profile.name + suffix).defaultWidget()
            label = heading.findChild(QLabel).text()
            self.assertTrue(label.startswith("Production database"))
            self.assertTrue(label.endswith("…" + suffix))
            self.assertTrue(profile.name.startswith(label.removesuffix("…" + suffix)))
            self.assertEqual(menu.width(), 334)

        menu.close()
        self.controller.store.rename(profile, "API timeouts")
        self.show_menu()
        self.assertEqual(menu.width(), 276)

    def test_save_changes_confirms_and_updates_the_applied_profile(self):
        profile = Profile("API timeouts", FilterSnapshot(context=8))
        self.controller.store.create(profile)
        page = self.open_log("active.log")
        submenu = self.show_menu("Saved profiles")
        action = self.profile_action(profile)
        QTest.mouseClick(submenu, Qt.MouseButton.LeftButton, pos=submenu.actionGeometry(action).center())
        self.assertIn(profile.name, self.menu_labels())
        self.controller.menu.close()
        page.filter_panel._context_spin.setValue(12)
        self.assertIn("API timeouts (modified)", self.menu_labels())
        self.assertTrue(self.menu_action("Save changes…").isEnabled())
        self.answer(self.menu_action("Save changes…"), QDialogButtonBox.StandardButton.No)
        self.assertEqual(self.controller.store.get(profile.profile_id), profile)
        self.assertTrue(page.profile_modified)
        self.answer(self.menu_action("Save changes…"), QDialogButtonBox.StandardButton.Yes)
        self.assertEqual(self.controller.store.get(profile.profile_id).filters.context, 12)
        self.assertIn(profile.name, self.menu_labels())
        self.assertFalse(self.menu_action("Save changes…").isEnabled())
        self.assertTrue(self.profile_action(profile).isChecked())

    def test_service_preset_analyzes_failures_and_recovery_without_user_profiles(self):
        page = self.open_log("service.log", (
            "09:00:04  WARN  Connection refused by inventory\n"
            "09:00:05  INFO  Retry 1 of 3\n"
            "09:00:05  INFO  Connection restored to inventory\n"
            "09:00:05  INFO  Retry succeeded\n"
        ))
        page.filter_panel.restore_snapshot(FilterSnapshot(
            max_lines_scanned=500, separate_entries=False, combined_view=False,
        ))
        name = "Service failures / recovery"
        with patch.object(self.controller.store, "load_all", side_effect=ProfileError("unavailable")):
            self.controller.refresh()
            self.preset_action(name).trigger()
        self.warning.assert_not_called()
        config = page.build_config()
        self.assertEqual(config.enabled_patterns, (
            "connection_failures", "reachability_timeouts", "tls_certificates", "services_jobs",
        ))
        self.assertEqual((config.context, config.combined_view), (5, True))
        self.assertEqual((config.max_lines_scanned, config.separate_entries), (500, False))
        self.assertEqual(config.regex_pattern_names, ("Retry progress", "Successful retry"))
        self.analyze(page)
        result = page.session.analysis
        self.assertEqual([line.number for excerpt in result.category("combined").excerpts
                          for line in excerpt.lines if line.is_match], [1, 2, 3, 4])
        self.controller.refresh()
        self.assertTrue(page.profile_available)
        self.assertTrue(self.preset_action(name).isChecked())
        self.assertFalse(self.controller.store.directory.exists())
        page.filter_panel._context_spin.setValue(4)
        self.assertFalse(self.preset_action(name).isChecked())
        self.assertFalse(self.menu_action("Presets").isChecked())
        self.controller._save_named(page, page.filter_panel.capture_snapshot(), "My services")
        self.controller.refresh()
        self.preset_action(name).trigger()
        self.assertEqual(page.build_config().context, 5)
        self.assertEqual(self.controller.store.load_all().profiles[0].filters.context, 4)

    def test_crash_preset_replaces_service_rules_and_highlights_causes_in_context(self):
        page = self.open_log("startup.log", (
            "Retry succeeded\n"
            "Application failed to start\n"
            "  Caused by: java.lang.IllegalStateException: missing value\n"
            "Traceback (most recent call last):\n"
            "traceback (most recent call last):\n"
            "12:01:15 CRITICAL Worker stopped\n"
            "Out of memory: Killed process 42 (worker)\n"
            "Segmentation fault (core dumped)\n"
        ))
        self.controller.refresh()
        self.preset_action("Service failures / recovery").trigger()
        self.preset_action("Crashes / startup failures").trigger()
        config = page.build_config()
        self.assertEqual(config.enabled_patterns, ("configuration_startup", "memory_resources", "crashes_hangs"))
        self.assertEqual((config.context, config.combined_view), (5, True))
        self.assertEqual(config.custom_pattern_names, ("Python traceback",))
        self.assertEqual(config.regex_pattern_names, ("Exception cause", "Severe log levels"))
        self.assertEqual(config.custom_pattern_match_case, (True,))
        self.assertEqual(config.regex_pattern_match_case, (True, True))
        self.analyze(page)
        result = page.session.analysis.category("combined")
        self.assertEqual([line.number for excerpt in result.excerpts for line in excerpt.lines if line.is_match],
                         [2, 3, 4, 6, 7, 8])

    def test_http_preset_excludes_favicon_404_and_can_restrict_results_to_api_requests(self):
        page = self.open_log("access.log", (
            'GET /api/orders HTTP/1.1" 404\n'
            'POST /api/payment HTTP/1.1" 503\n'
            'GET /favicon.ico HTTP/1.1" 404\n'
            'GET /favicon.ico HTTP/1.1" 503\n'
            'GET /index.html HTTP/1.1" 200\n'
            '"HEAD /favicon.ico?v=1 HTTP/2" 404 503\n'
            '"GET /favicon.ico HTTP/1.1" 503 404\n'
            '"GET /api?limit=5 HTTP/1.1" 403\n'
            '"GET /apix HTTP/1.1" 404\n'
            '"GET /home?path=/api/users HTTP/1.1" 500 404 "-" "GET /api HTTP/1.1"\n'
            '{"method":"PATCH","path":"/api/items","status":409}\n'
            'HTTP 502\n'
        ))
        self.controller.refresh()
        self.preset_action("HTTP errors").trigger()
        filters = page.filter_panel.capture_snapshot()
        self.assertEqual(filters.enabled_patterns, ("http_4xx", "http_5xx"))
        self.assertEqual((filters.context, filters.combined_view), (5, True))
        favicon, api = filters.regex_patterns
        self.assertEqual((favicon.name, favicon.exclude), ("Favicon 404", True))
        self.assertEqual((api.name, api.exclusive, api.enabled), ("Only /api requests", True, False))

        def result_lines():
            self.analyze(page)
            result = page.session.analysis.category("combined")
            return [line.number for excerpt in result.excerpts for line in excerpt.lines if line.is_match]

        self.assertEqual(result_lines(), [1, 2, 4, 7, 8, 9, 10, 11, 12])
        trigger_pattern_action(page.filter_panel._regex_pattern_list, 1, "Enable")
        self.assertEqual(result_lines(), [1, 2, 8, 11])

    def test_request_id_preset_requires_a_failure_and_id_on_the_same_line(self):
        page = self.open_log("payments.log", (
            "ERROR request_id=abc123 Payment failed\n"
            "ERROR Payment failed\n"
            "INFO request_id=abc123 Payment started\n"
            "HTTP 503 traceId=de45ff\n"
            "ERROR: requestId=abc123 Payment rejected\n"
            "EXCEPTION: correlation_id=order-45 Invalid state\n"
            "connection refused trace_id=null\n"
            "Authentication failed X-Request-ID: auth-19\n"
        ))
        self.controller.refresh()
        self.preset_action("Failures with request IDs").trigger()
        config = page.build_config()
        self.assertEqual(config.enabled_patterns, (
            "error_colon", "exception", "http_4xx", "http_5xx", "connection_failures",
            "reachability_timeouts", "access_credentials", "services_jobs",
        ))
        self.assertEqual((config.context, config.combined_view), (5, True))
        self.assertEqual(config.regex_pattern_names, ("Failure levels", "Request, trace or correlation ID"))
        self.assertEqual(config.regex_pattern_exclusive, (False, True))
        self.analyze(page)
        result = page.session.analysis.category("combined")
        self.assertEqual(result.match_count, 5)
        self.assertEqual([line.number for excerpt in result.excerpts for line in excerpt.lines if line.is_match],
                         [1, 4, 5, 6, 8])

    def test_database_preset_separates_database_failures_and_slow_sql(self):
        page = self.open_log("postgres.log", (
            "Database connection pool exhausted\n"
            "SQLSTATE[23505] duplicate key value violates unique constraint\n"
            "SQLSTATE[40P01] deadlock detected\n"
            "duration: 1645.311 ms  statement: UPDATE inventory SET quantity = 1\n"
            "duration: 999.999 ms  statement: SELECT 1\n"
        ))
        self.controller.refresh()
        self.preset_action("Database issues").trigger()
        config = page.build_config()
        self.assertEqual((config.context, config.combined_view), (5, False))
        self.analyze(page)
        matches = {
            key: [line.number for excerpt in category.excerpts for line in excerpt.lines if line.is_match]
            for key, category in page.session.analysis.categories.items()
        }
        self.assertEqual(matches, {
            "database_connections": [1],
            "database_queries": [2],
            "database_transactions": [3],
            "regex_1": [4],
        })

    def test_file_errors_preset_requires_a_windows_or_unix_path_on_the_error_line(self):
        page = self.open_log("files.log", (
            "Opened 'C:\\Exports\\report.csv' successfully\n"
            "[WinError 5] Access is denied: 'C:\\Exports\\invoice.csv'\n"
            "No space left on device\n"
            "EACCES: permission denied, open '/etc/app.conf'\n"
            "Loaded configuration from /etc/app.conf\n"
            "FileNotFoundError: 'settings.ini'\n"
            r'{"message":"The file was not found: \/home\/data\/report.sas."}' "\n"
            r'{"message":"The path requested \"\/home\/data\/report.sas\" is not available."}' "\n"
            r'{"message":"File not found: C:\\Exports\\report.csv"}' "\n"
            r'{"message":"File not found: \t\t\tlibname"}' "\n"
        ))
        self.controller.refresh()
        self.preset_action("File errors with paths").trigger()
        config = page.build_config()
        self.assertEqual(config.enabled_patterns, ("files_storage",))
        self.assertEqual((config.context, config.combined_view), (5, True))
        self.assertEqual([REGEX_PRESET_NAMES[pattern] for pattern in config.regex_patterns],
                         ["Windows paths", "Unix paths"])
        self.assertEqual(config.regex_pattern_exclusive, (True, True))
        self.analyze(page)
        result = page.session.analysis.category("combined")
        self.assertEqual([line.number for excerpt in result.excerpts for line in excerpt.lines if line.is_match],
                         [2, 4, 7, 8, 9])

    def test_profile_row_options_support_hover_right_click_and_keyboard_without_applying(self):
        first = Profile("First", FilterSnapshot(context=8))
        second = Profile("Second", FilterSnapshot(context=12))
        for profile in (first, second):
            self.controller.store.save(profile)
        page = self.open_log("active.log")
        before = page.filter_panel.capture_snapshot()
        root = self.show_menu()
        button = self.controller._row_options.button
        for title in ("Save as new profile…", "Saved profiles", "Presets"):
            point = root.actionGeometry(self.menu_action(title)).center()
            QTest.mouseMove(root.windowHandle(), point)
            self.assertFalse(button.isVisible())
        with patch("logreader.ui.profile_menu.TitleMenu.exec", return_value=None) as options:
            preset_bounds = root.actionGeometry(self.menu_action("Presets"))
            QTest.mouseClick(root, Qt.MouseButton.RightButton, pos=preset_bounds.center())
            options.assert_not_called()
        menu = self.open_submenu("Saved profiles")
        first_action, second_action = self.profile_action(first), self.profile_action(second)
        first_bounds = menu.actionGeometry(first_action)
        second_bounds = menu.actionGeometry(second_action)
        QTest.mouseMove(menu.windowHandle(), first_bounds.center())
        self.assertTrue(button.isVisible())
        self.assertFalse(button.icon().isNull())
        self.assertEqual(button.accessibleName(), "Options for First")
        self.assertTrue(first_bounds.contains(button.geometry()))
        self.assertEqual(button.geometry().right(), menu.width() - 2)
        self.assertEqual(button.height(), first_bounds.height())
        for point in (button.rect().bottomLeft(), button.rect().topRight()):
            self.use_profile_options(lambda: QTest.mouseClick(button, Qt.MouseButton.LeftButton, pos=point))
        self.assertTrue(menu.isVisible())
        self.assertTrue(button.isVisible())
        QTest.mouseMove(menu.windowHandle(), second_bounds.center())
        self.assertTrue(second_bounds.contains(button.geometry()))
        self.assertEqual(menu.actionGeometry(first_action), first_bounds)
        self.use_profile_options(lambda: QTest.mouseClick(menu, Qt.MouseButton.RightButton, pos=second_bounds.center()))
        self.assertTrue(menu.isVisible())
        menu.setActiveAction(first_action)
        QTest.keyClick(menu, Qt.Key.Key_Down)
        self.assertEqual(menu.activeAction(), second_action)
        self.assertTrue(second_bounds.contains(button.geometry()))
        self.use_profile_options(lambda: QTest.keyClick(menu, Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier))
        self.assertIsNone(page.applied_profile)
        self.assertEqual(page.filter_panel.capture_snapshot(), before)
        QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=first_bounds.center())
        self.assertEqual(page.applied_profile, first)
        self.assertTrue(menu.isVisible())
        self.assertTrue(root.isVisible())
        QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(second_action).center())
        self.assertEqual(page.applied_profile, second)
        self.assertFalse(first_action.isChecked())
        self.assertTrue(second_action.isChecked())
        QTest.keyClick(menu, Qt.Key.Key_Escape)
        self.assertFalse(menu.isVisible())
        self.assertTrue(root.isVisible())
        root.close()

    def test_profile_row_options_are_unavailable_without_tabs(self):
        profile = Profile("First", FilterSnapshot())
        self.controller.store.save(profile)
        menu = self.show_menu()
        self.addCleanup(menu.close)
        saved = self.menu_action("Saved profiles")
        self.assertFalse(saved.isEnabled())
        bounds = menu.actionGeometry(saved)
        point = QPoint(bounds.right() - 10, bounds.center().y())
        QTest.mouseMove(menu.windowHandle(), point)
        self.assertFalse(self.controller._row_options.button.isVisible())
        with patch("logreader.ui.profile_menu.TitleMenu.exec", return_value=None) as options:
            QTest.mouseClick(menu, Qt.MouseButton.RightButton, pos=point)
            options.assert_not_called()

    def test_profile_row_management_targets_clicked_profile_while_busy(self):
        profiles = [Profile("First", FilterSnapshot(context=8)), Profile("Second", FilterSnapshot(context=12))]
        for profile in profiles:
            self.controller.store.save(profile)
        workers = []
        page = self.open_log("busy.log")
        with capture_analysis(workers):
            page.analyze()
        try:
            for index, profile in enumerate(profiles):
                menu = self.show_menu("Saved profiles")
                action = self.profile_action(profile)
                self.assertFalse(action.isEnabled())
                bounds = menu.actionGeometry(action)
                QTest.mouseMove(menu.windowHandle(), QPoint(3, 3))
                QTest.mouseMove(menu.windowHandle(), bounds.center())
                button = self.controller._row_options.button
                self.assertTrue(button.isVisible())
                with patch.object(self.controller, "delete") as delete:
                    self.use_profile_options(
                        lambda: QTest.mouseClick(button, Qt.MouseButton.LeftButton) if index == 0 else
                        QTest.mouseClick(menu, Qt.MouseButton.RightButton, pos=bounds.center()),
                        "Delete…",
                    )
                    delete.assert_called_once_with(profile)
                self.assertFalse(menu.isVisible())
                self.assertFalse(self.controller.menu.isVisible())
            self.assertIsNone(page.applied_profile)
        finally:
            for worker in workers:
                worker.run()
            wait_until(lambda: not page.session.is_busy)

    def test_save_uses_current_controls_and_rejects_duplicate_names_without_replacing_files(self):
        other = self.open_log("other.log")
        other_snapshot = other.filter_panel.capture_snapshot()
        page = self.open_log("active.log")
        self.analyze(page)
        analyzed = page.session.analysis_config
        original = Profile("Database", FilterSnapshot())
        original_path = self.controller.store.save(original)
        original_bytes = original_path.read_bytes()
        page.filter_panel._context_spin.setValue(23)
        page.filter_panel._custom_pattern.setText("tenant")
        page.filter_panel.add_custom_pattern()
        page.filter_panel._custom_pattern.setText("unfinished text")
        page.filter_panel._regex_pattern.setText("[")
        expected = page.filter_panel.capture_snapshot()

        def name_profile(dialog):
            dialog.accept()
            self.assertEqual(dialog.error_label.toPlainText(), "Enter a profile name.")
            dialog.name_input.setText(" database ")
            dialog.accept()
            self.assertIn("name is in use", dialog.error_label.toPlainText())
            self.assertTrue(dialog.name_input.property("invalid"))
            self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
            self.assertEqual(original_path.read_bytes(), original_bytes)
            dialog.name_input.setText(" Investigation ")
            dialog.accept()
            return dialog.result()

        with patch.object(ProfileNameDialog, "exec", name_profile):
            self.controller.save_new()
        saved = next(profile for profile in self.controller.store.load_all().profiles
                     if profile.name == "Investigation")
        self.assertEqual(saved.filters, expected)
        self.assertEqual(page.applied_profile, saved)
        self.assertEqual(page.session.analysis_config, analyzed)
        self.assertTrue(self.profile_action(saved).isChecked())
        self.assertEqual(page.filter_panel._regex_pattern.text(), "[")
        self.assertEqual(page.filter_panel._custom_pattern.text(), "unfinished text")
        self.assertEqual(other.filter_panel.capture_snapshot(), other_snapshot)
        self.assertIsNone(other.applied_profile)
        self.assertEqual(original_path.read_bytes(), original_bytes)
        self.warning.assert_not_called()

    def test_apply_replaces_only_active_tab_and_keeps_results_until_analyze(self):
        other = self.open_log("other.log")
        other_snapshot = other.filter_panel.capture_snapshot()
        page = self.open_log("active.log")
        self.analyze(page)
        analyzed = page.session.analysis_config
        old_results = page.results_view.editor.toPlainText()
        profile = Profile("Warnings", FilterSnapshot(
            enabled_patterns=("warning",), context=1, max_lines_scanned=20,
            combined_view=False, separate_entries=False,
            custom_patterns=(PatternSnapshot("Skip", exclude=True),),
            regex_patterns=(PatternSnapshot("[", enabled=False, exclusive=True, match_case=True),),
        ))
        self.controller.store.save(profile)
        self.controller.refresh()
        page.filter_panel._custom_pattern.setText("keep draft")
        page.filter_panel._regex_pattern.setText("incomplete(")
        with patch.object(page, "analyze") as analyze:
            self.profile_action(profile).trigger()
            analyze.assert_not_called()
        self.assertEqual(page.filter_panel.capture_snapshot(), profile.filters)
        self.assertEqual(page.applied_profile, profile)
        self.assertEqual(page.session.analysis_config, analyzed)
        self.assertEqual(page.results_view.editor.toPlainText(), old_results)
        self.assertEqual(page.filter_panel._tab_counts[2].text(), "(1/2)")
        self.assertEqual(page.filter_panel._exclusions_label.text(), "1 exclusion")
        self.assertEqual(page.filter_panel._custom_pattern.text(), "keep draft")
        self.assertEqual(page.filter_panel._regex_pattern.text(), "incomplete(")
        self.assertEqual(other.filter_panel.capture_snapshot(), other_snapshot)
        self.analyze(page)
        self.assertEqual(page.session.analysis_config, page.build_config())

    def test_busy_tab_blocks_actions_but_other_idle_tabs_remain_usable(self):
        profile = Profile("Saved", FilterSnapshot(context=8))
        self.controller.store.save(profile)
        self.controller.refresh()
        path = self.root / "loading.log"
        path.write_text("ERROR: first\n")
        self.window.load_file(path)
        page = self.window._document
        self.assertFalse(self.menu_action("Save as new profile…").isEnabled())
        self.assertFalse(self.profile_action(profile).isEnabled())
        wait_for_load(page)
        before = page.filter_panel.capture_snapshot()
        workers = []
        with capture_analysis(workers):
            page.analyze()
        self.assertFalse(self.menu_action("Save as new profile…").isEnabled())
        self.assertFalse(self.menu_action("Presets").isEnabled())
        self.assertFalse(self.profile_action(profile).isEnabled())
        with patch.object(ProfileNameDialog, "exec") as dialog:
            self.controller.save_new()
            dialog.assert_not_called()
        self.controller.apply(profile)
        self.assertEqual(page.filter_panel.capture_snapshot(), before)
        self.assertIsNone(page.applied_profile)
        other = self.open_log("idle.log")
        self.assertTrue(self.menu_action("Presets").isEnabled())
        self.assertTrue(self.profile_action(profile).isEnabled())
        self.profile_action(profile).trigger()
        self.assertEqual(other.applied_profile, profile)
        self.window._select_document(page)
        workers[0].run()
        wait_until(lambda: not page.session.is_busy)
        self.assertTrue(self.profile_action(profile).isEnabled())

    def test_cancel_invalid_filters_and_failed_save_preserve_tab_association(self):
        page = self.open_log("active.log")
        with patch.object(ProfileNameDialog, "exec", return_value=QDialog.DialogCode.Rejected):
            self.controller.save_new()
        self.assertFalse(self.controller.store.directory.exists())
        self.assertIsNone(page.applied_profile)

        def failed_save(dialog):
            dialog.name_input.setText("Retain name")
            with patch.object(self.controller.store, "save", side_effect=ProfileError("Disk full")):
                dialog.accept()
            self.assertEqual(dialog.name_input.text(), "Retain name")
            self.assertEqual(dialog.error_label.toPlainText(), "Disk full")
            self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
            self.assertIsNone(page.applied_profile)
            return QDialog.DialogCode.Rejected

        with patch.object(ProfileNameDialog, "exec", failed_save):
            self.controller.save_new()
        self.assertFalse(self.controller.store.directory.exists())
        page.filter_panel._regex_pattern.setText("[")
        page.filter_panel.add_regex_pattern()
        with patch.object(ProfileNameDialog, "exec") as dialog:
            self.controller.save_new()
            dialog.assert_not_called()
        self.assertIn("Invalid regex", self.warning.call_args.args[2])

    def test_menu_reports_bad_files_and_apply_rereads_changed_or_deleted_files(self):
        page = self.open_log("active.log")
        profile = Profile("Saved", FilterSnapshot(context=8))
        path = self.controller.store.save(profile)
        bad = self.controller.store.directory / "damaged.lrprof"
        bad.write_text("{")
        missing = self.controller.store.directory / "incomplete.lrprof"
        missing.write_text("{}")
        self.controller.refresh()
        self.warning.assert_not_called()

        def inspect(dialog):
            self.assertEqual(dialog.filename.toPlainText(), bad.name)
            self.assertIn("line 1", dialog.details.toPlainText())
            QTest.keyClick(dialog.files, Qt.Key.Key_Down)
            self.assertEqual(dialog.filename.toPlainText(), missing.name)
            self.assertIn("filters", dialog.details.toPlainText())
            self.assertIn("no filter settings", dialog.reason.text())
            dialog.accept()

        with respond_to_dialog(ProfileLoadDialog, inspect):
            self.menu_action("Show load errors…").trigger()
        action = self.profile_action(profile)
        updated = replace(profile, filters=FilterSnapshot(context=34))
        self.controller.store.save(updated)
        action.trigger()
        self.assertEqual(page.applied_profile, updated)
        before = page.filter_panel.capture_snapshot()
        for deleted in (False, True):
            with self.subTest(deleted=deleted):
                if deleted:
                    path.unlink()
                else:
                    path.write_text("{}")
                action.trigger()
                self.assertIn("no longer available", self.warning.call_args.args[2])
                self.assertEqual(page.filter_panel.capture_snapshot(), before)
                self.assertEqual(page.applied_profile, updated)

    def test_open_folder_and_storage_errors_are_handled_without_a_log_tab(self):
        with patch("logreader.ui.profile_menu.QDesktopServices.openUrl", return_value=True) as opened:
            self.controller.open_folder()
        self.assertEqual(Path(opened.call_args.args[0].toLocalFile()), self.root / "profiles")
        self.assertTrue((self.root / "profiles").is_dir())
        with patch("logreader.ui.profile_menu.QDesktopServices.openUrl", return_value=False):
            self.controller.open_folder()
        self.assertEqual(self.warning.call_args.args[1], "Could not open profiles folder")
        self.assertEqual(self.warning.call_args.kwargs["subject"], str(self.root / "profiles"))
        self.controller._store = None
        with patch.dict(os.environ, {"LOGREADER_PROFILE_DIR": " "}):
            self.controller.refresh()
            self.assertFalse(self.menu_action("Saved profiles unavailable").isEnabled())
            self.menu_action("Show load errors…").trigger()
            self.assertIn("LOGREADER_PROFILE_DIR", self.warning.call_args.args[2])
            self.controller.open_folder()
            self.assertIn("LOGREADER_PROFILE_DIR", self.warning.call_args.args[2])
        self.controller.refresh()
        self.assertNotIn("Show load errors…", [action.text() for action in self.controller.menu.actions()])

    def test_update_marks_other_tabs_modified_without_changing_their_controls_or_results(self):
        profile = Profile("Shared", FilterSnapshot())
        self.controller.store.save(profile)
        first = self.open_log("first.log")
        self.controller.apply(profile)
        self.analyze(first)
        first_results = first.results_view.editor.toPlainText()
        second = self.open_log("second.log")
        self.controller.apply(profile)
        second_snapshot = second.filter_panel.capture_snapshot()
        third = self.open_log("third.log")
        third_snapshot = third.filter_panel.capture_snapshot()
        self.window._select_document(first)
        self.controller.refresh()
        first.filter_panel._context_spin.setValue(42)
        self.assertTrue(first.profile_modified)
        self.assertEqual(self.profile_action(profile).text(), "Shared")
        self.assertFalse(self.profile_action(profile).isChecked())
        menu = self.show_menu("Saved profiles")
        action = self.profile_action(profile)
        with patch.object(ProfileOverwriteDialog, "exec", return_value=QDialog.DialogCode.Accepted):
            self.use_profile_options(
                lambda: QTest.mouseClick(menu, Qt.MouseButton.RightButton, pos=menu.actionGeometry(action).center()),
                "Overwrite with current settings…",
            )
        updated = self.controller.store.get(profile.profile_id)
        self.assertEqual(updated.filters.context, 42)
        self.assertFalse(first.profile_modified)
        self.assertTrue(self.profile_action(profile).isChecked())
        self.assertEqual(first.results_view.editor.toPlainText(), first_results)
        self.assertEqual(second.filter_panel.capture_snapshot(), second_snapshot)
        self.assertTrue(second.profile_modified)
        self.assertEqual(second.applied_profile, updated)
        self.window._select_document(second)
        self.assertEqual(self.profile_action(profile).text(), "Shared")
        self.assertFalse(self.profile_action(profile).isChecked())
        self.assertEqual(third.filter_panel.capture_snapshot(), third_snapshot)
        self.assertIsNone(third.applied_profile)
        self.profile_action(profile).trigger()
        self.assertFalse(second.profile_modified)
        self.assertTrue(self.profile_action(profile).isChecked())
        self.assertEqual(second.filter_panel.capture_snapshot(), updated.filters)

    def test_profile_selection_tracks_saved_settings_including_disabled_options_but_not_drafts(self):
        profile = Profile("Retained", FilterSnapshot(
            custom_patterns=(PatternSnapshot("inactive", enabled=False, exclude=True, match_case=True),),
        ))
        self.controller.store.save(profile)
        page = self.open_log("active.log")
        self.controller.apply(profile)
        self.controller.refresh()
        page.filter_panel._custom_pattern.setText("draft")
        page.filter_panel._regex_pattern.setText("[")
        self.assertFalse(page.profile_modified)
        self.assertTrue(self.profile_action(profile).isChecked())
        patterns = page.filter_panel._custom_pattern_list
        before_config = page.build_config()
        trigger_pattern_action(patterns, 0, "Enable")
        trigger_pattern_action(patterns, 0, "Exclusive")
        trigger_pattern_action(patterns, 0, "Disable")
        self.assertEqual(page.build_config(), before_config)
        self.assertTrue(page.profile_modified)
        self.assertFalse(self.profile_action(profile).isChecked())
        page.filter_panel.restore_snapshot(profile.filters)
        self.assertFalse(page.profile_modified)
        self.assertTrue(self.profile_action(profile).isChecked())

    def test_active_profile_edge_and_group_icon_stay_blue_without_hover(self):
        profile = Profile("Errors, warnings and network connections", FilterSnapshot(context=8))
        self.controller.store.save(profile)
        page = self.open_log("active.log")
        accent = QColor(THEME_COLORS["ui_accent"]).getRgb()

        def has_accent(menu, rect):
            self.app.processEvents()
            image = menu.grab(rect).toImage()
            # Allow antialiasing on the icon without matching the blue fringes of ClearType text.
            return any(
                max(abs(a - b) for a, b in zip(image.pixelColor(x, y).getRgb(), accent, strict=True)) <= 5
                for y in range(image.height()) for x in range(image.width())
            )

        def assert_selected_marker(menu, action):
            bounds = menu.actionGeometry(action)
            if action.menu() is None:
                marker = QRect(bounds.left() + 4, bounds.center().y() - 5, 6, 11)
            else:
                marker = QRect(bounds.left() + 8, bounds.center().y() - 7, 14, 15)
            self.assertTrue(has_accent(menu, marker))
            self.assertFalse(has_accent(menu, bounds.adjusted(30, 0, 0, 0)))
            return marker

        self.controller.apply(profile)
        menu = self.show_menu("Saved profiles")
        action = self.profile_action(profile)
        bounds = menu.actionGeometry(action)
        QTest.mouseMove(menu.windowHandle(), bounds.center())
        button = self.controller._row_options.button
        self.assertLess(bounds.left() + 20 + QFontMetrics(action.font()).horizontalAdvance(profile.name), button.x())
        assert_selected_marker(menu, action)
        menu.setActiveAction(None)
        edge = assert_selected_marker(menu, action)
        root = self.controller.menu
        width = root.width()
        assert_selected_marker(root, self.menu_action("Saved profiles"))
        page.filter_panel._context_spin.setValue(9)
        self.assertFalse(has_accent(menu, edge))
        heading = self.menu_action(f"{profile.name} (modified)").defaultWidget()
        self.assertTrue(heading.findChild(QLabel).text().endswith(" (modified)"))
        self.assertEqual(root.width(), width)
        # Avoid sampling the menu border at fractional display scales.
        gutter = menu.grab(QRect(bounds.left() + 2, bounds.top() + 1, 16, bounds.height() - 2)).toImage()
        self.assertEqual(len({gutter.pixel(x, y) for x in range(gutter.width()) for y in range(gutter.height())}), 1)
        self.assertFalse(self.menu_action("Saved profiles").isChecked())
        page.filter_panel._context_spin.setValue(8)
        self.assertTrue(has_accent(menu, edge))
        root.close()

        self.preset_action("HTTP errors").trigger()
        menu = self.show_menu("Presets")
        menu.setActiveAction(None)
        assert_selected_marker(menu, self.preset_action("HTTP errors"))
        assert_selected_marker(root, self.menu_action("Presets"))
        root.close()

    def test_overwrite_requires_confirmation_for_context_profile_using_current_tab_settings(self):
        original = Profile("Original", FilterSnapshot(context=2))
        target = Profile("Target <name> & label", FilterSnapshot(context=9))
        for profile in (original, target):
            self.controller.store.create(profile)
        path = self.controller.store.directory / f"{target.profile_id}.lrprof"
        before = path.read_bytes()
        other = self.open_log("other.log")
        self.controller.apply(target)
        other_snapshot = other.filter_panel.capture_snapshot()
        page = self.open_log("active.log")
        self.controller.apply(original)
        page.filter_panel._context_spin.setValue(42)
        page.filter_panel._custom_pattern.setText("unfinished draft")
        snapshot = page.filter_panel.capture_snapshot()
        status = page.status_message

        def respond(dialog, response):
            self.assertEqual(dialog.windowTitle(), "Overwrite profile")
            self.assertEqual(dialog.target.toPlainText(), target.name)
            self.assertIn(page.session.path.name, dialog.message.toPlainText())
            self.assertIn("42 lines before and after", [item.text() for item in dialog.findChildren(QLabel)])
            self.assertTrue(dialog.buttons.button(QDialogButtonBox.StandardButton.No).isDefault())
            self.assertEqual(path.read_bytes(), before)
            if response in ("enter", "escape"):
                QTest.keyClick(dialog, Qt.Key.Key_Return if response == "enter" else Qt.Key.Key_Escape)
            elif response == "close":
                dialog.close_button.click()
            else:
                button = QDialogButtonBox.StandardButton.Yes if response == "overwrite" else QDialogButtonBox.StandardButton.No
                dialog.buttons.button(button).click()

        for response in ("enter", "escape", "cancel", "close", "overwrite"):
            with self.subTest(response=response), respond_to_dialog(ProfileOverwriteDialog, respond, response):
                menu = self.show_menu("Saved profiles")
                action = self.profile_action(target)
                menu.setActiveAction(action)
                self.use_profile_options(
                    lambda: QTest.mouseClick(self.controller._row_options.button, Qt.MouseButton.LeftButton),
                    "Overwrite with current settings…",
                )
                self.assertEqual(page.filter_panel.capture_snapshot(), snapshot)
                if response != "overwrite":
                    self.assertEqual(path.read_bytes(), before)
                    self.assertEqual(page.applied_profile, original)
                    self.assertEqual(page.status_message, status)
                    self.assertEqual(other.applied_profile, target)
                    self.assertFalse(other.profile_modified)
        updated = self.controller.store.get(target.profile_id)
        self.assertEqual(updated.filters, snapshot)
        self.assertEqual(updated.name, target.name)
        self.assertEqual(self.controller.store.get(original.profile_id), original)
        self.assertEqual(page.applied_profile, updated)
        self.assertFalse(page.profile_modified)
        self.assertEqual(page.filter_panel._custom_pattern.text(), "unfinished draft")
        self.assertEqual(other.filter_panel.capture_snapshot(), other_snapshot)
        self.assertTrue(other.profile_modified)

    def test_rename_preserves_identity_and_saved_filters_while_retaining_tab_edits(self):
        profile = Profile("Original", FilterSnapshot(context=12))
        path = self.controller.store.save(profile)
        self.controller.store.save(Profile("Taken", FilterSnapshot()))
        first = self.open_log("first.log")
        self.controller.apply(profile)
        second = self.open_log("second.log")
        self.controller.apply(profile)
        second.filter_panel._context_spin.setValue(99)
        unsaved = second.filter_panel.capture_snapshot()
        self.controller.refresh()

        def rename(dialog):
            self.assertEqual(dialog.name_input.text(), "Original")
            self.assertEqual(dialog.windowTitle(), "Rename profile")
            dialog.name_input.setText(" TAKEN ")
            dialog.accept()
            self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
            self.assertIn("name is in use", dialog.error_label.toPlainText())
            dialog.name_input.setText("New <name> & label")
            dialog.buttons.button(QDialogButtonBox.StandardButton.Save).click()
            return dialog.result()

        with patch.object(ProfileNameDialog, "exec", rename):
            menu = self.show_menu("Saved profiles")
            action = self.profile_action(profile)
            self.use_profile_options(
                lambda: QTest.mouseClick(menu, Qt.MouseButton.RightButton, pos=menu.actionGeometry(action).center()),
                "Rename…",
            )
        renamed = self.controller.store.load(path)
        self.assertEqual(renamed.profile_id, profile.profile_id)
        self.assertEqual(renamed.filters, profile.filters)
        self.assertEqual(renamed.name, "New <name> & label")
        self.assertEqual(first.applied_profile, renamed)
        self.assertFalse(first.profile_modified)
        self.assertEqual(second.filter_panel.capture_snapshot(), unsaved)
        self.assertTrue(second.profile_modified)
        self.assertEqual(self.profile_action(renamed).text(), "New <name> && label")
        self.assertFalse(self.profile_action(renamed).isChecked())

    def test_delete_requires_explicit_confirmation_and_keeps_open_tabs_intact(self):
        profile = Profile("Saved <name>", FilterSnapshot())
        path = self.controller.store.save(profile)
        first = self.open_log("first.log")
        self.controller.apply(profile)
        self.analyze(first)
        results = first.results_view.editor.toPlainText()
        second = self.open_log("second.log")
        self.controller.apply(profile)
        second.filter_panel._context_spin.setValue(77)
        snapshots = [page.filter_panel.capture_snapshot() for page in (first, second)]

        def respond(dialog, response):
            self.assertEqual(dialog.target.toPlainText(), profile.name)
            self.assertIn("Open tabs will keep the patterns and options", dialog.message.toPlainText())
            self.assertTrue(dialog.buttons.button(QDialogButtonBox.StandardButton.No).isDefault())
            if response in ("enter", "escape"):
                QTest.keyClick(dialog, Qt.Key.Key_Return if response == "enter" else Qt.Key.Key_Escape)
            else:
                button = QDialogButtonBox.StandardButton.Yes if response == "delete" else QDialogButtonBox.StandardButton.No
                dialog.buttons.button(button).click()

        for response in ("enter", "escape", "cancel", "delete"):
            with self.subTest(response=response), respond_to_dialog(ProfileDeletionDialog, respond, response):
                self.controller.delete(profile)
                self.assertEqual(path.exists(), response != "delete")
                self.assertEqual([page.filter_panel.capture_snapshot() for page in (first, second)], snapshots)
                self.assertEqual(first.results_view.editor.toPlainText(), results)
        self.assertIsNone(first.applied_profile)
        self.assertIsNone(second.applied_profile)
        self.assertEqual(self.controller.store.load_all().profiles, ())

    @patch.object(ProfileOverwriteDialog, "exec", return_value=QDialog.DialogCode.Accepted)
    def test_update_and_delete_failures_do_not_change_saved_or_tab_state(self, _confirm):
        profile = Profile("Saved", FilterSnapshot())
        path = self.controller.store.save(profile)
        page = self.open_log("active.log")
        self.controller.apply(profile)
        page.filter_panel._context_spin.setValue(77)
        before = page.filter_panel.capture_snapshot()
        with patch.object(self.controller.store, "_write", side_effect=ProfileError("Disk full")):
            self.controller.update_profile(profile)
        self.assertIn("Disk full", self.warning.call_args.args[2])
        self.assertEqual(self.controller.store.load(path), profile)
        self.assertEqual(page.applied_profile, profile)
        self.assertTrue(page.profile_modified)
        with patch.object(ProfileDeletionDialog, "exec", return_value=QDialog.DialogCode.Accepted), \
                patch.object(Path, "unlink", side_effect=PermissionError("Access denied")):
            self.controller.delete(profile)
        self.assertIn("Access denied", self.warning.call_args.args[2])
        self.assertEqual(self.controller.store.load(path), profile)
        self.assertEqual(page.filter_panel.capture_snapshot(), before)
        self.assertEqual(page.applied_profile, profile)
        external = replace(profile, filters=FilterSnapshot(context=2))
        self.controller.store.save(external)
        self.controller.update_profile(profile)
        self.assertIn("has changed", self.warning.call_args.args[2])
        self.assertEqual(self.controller.store.load(path), external)
        path.unlink()
        self.controller.update_profile(profile)
        self.assertIn("no longer available", self.warning.call_args.args[2])
        self.assertFalse(path.exists())
        self.controller.refresh()
        self.assertFalse(page.profile_available)
        self.assertNotIn("Save changes…", self.menu_labels())

    def test_profile_changed_during_rename_delete_or_overwrite_is_not_overwritten(self):
        profile = Profile("Saved", FilterSnapshot())
        path = self.controller.store.save(profile)
        external = replace(profile, filters=FilterSnapshot(context=23))

        def rename(dialog):
            self.controller.store.save(external)
            dialog.name_input.setText("Attempted rename")
            dialog.accept()
            self.assertIn("changed on disk", dialog.error_label.toPlainText())
            self.assertTrue(dialog.name_input.isReadOnly())
            self.assertEqual(dialog.buttons.standardButtons(), QDialogButtonBox.StandardButton.Close)
            return dialog.result()

        with patch.object(ProfileNameDialog, "exec", rename):
            self.controller.rename(profile)
        self.assertEqual(self.controller.store.load(path), external)

        def delete(dialog):
            self.controller.store.save(profile)
            return QDialog.DialogCode.Accepted

        with patch.object(ProfileDeletionDialog, "exec", delete):
            self.controller.delete(external)
        self.assertIn("has changed", self.warning.call_args.args[2])
        self.assertEqual(self.controller.store.load(path), profile)

        page = self.open_log("active.log")
        page.filter_panel._context_spin.setValue(77)

        def overwrite(dialog):
            self.controller.store.save(external)
            return QDialog.DialogCode.Accepted

        with patch.object(ProfileOverwriteDialog, "exec", overwrite):
            self.controller.update_profile(profile)
        self.assertIn("has changed", self.warning.call_args.args[2])
        self.assertEqual(self.controller.store.load(path), external)
        self.assertIsNone(page.applied_profile)

    def test_complete_workflow_survives_window_restart_and_allows_management_without_tabs(self):
        page = self.open_log("restart.log")
        page.filter_panel._context_spin.setValue(24)

        def save(dialog):
            dialog.name_input.setText("Restart test")
            dialog.accept()
            return dialog.result()

        with patch.object(ProfileNameDialog, "exec", save):
            self.controller.save_new()
        saved = page.applied_profile
        self.window.close()
        restarted = LogreaderWindow()
        try:
            controller = restarted._profiles_menu
            controller.refresh()
            self.assertEqual(controller._profiles, (saved,))
            restarted.load_file(self.root / "restart.log")
            restored = restarted._document
            wait_for_load(restored)
            controller.apply(saved)
            self.assertEqual(restored.filter_panel.capture_snapshot(), saved.filters)
            restored.filter_panel._context_spin.setValue(61)
            with patch.object(ProfileOverwriteDialog, "exec", return_value=QDialog.DialogCode.Accepted):
                controller.update_profile(saved)
            updated = controller.store.get(saved.profile_id)
            self.assertEqual(updated.filters.context, 61)
            restarted.close_tab(0)

            def rename(dialog):
                dialog.name_input.setText("Renamed after restart")
                dialog.accept()
                return dialog.result()

            with patch.object(ProfileNameDialog, "exec", rename):
                controller.rename(updated)
            renamed = controller.store.get(saved.profile_id)
            self.assertEqual(renamed.name, "Renamed after restart")
            self.assertEqual(renamed.filters, updated.filters)
            with patch.object(ProfileDeletionDialog, "exec", return_value=QDialog.DialogCode.Accepted):
                controller.delete(renamed)
            self.assertEqual(controller.store.load_all().profiles, ())
        finally:
            retire_window(restarted)
