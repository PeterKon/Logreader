import os
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import (
        QEvent,
        QObject,
        QPoint,
        QPointF,
        QRect,
        QSize,
        Qt,
        QThreadPool,
    )
    from PySide6.QtGui import (
        QFont,
        QFontDatabase,
        QFontMetricsF,
        QKeySequence,
        QRawFont,
        QTextCursor,
        QTextDocumentFragment,
        QWheelEvent,
    )
    from PySide6.QtTest import QSignalSpy, QTest
    from PySide6.QtWidgets import (
        QCheckBox,
        QLineEdit,
        QMenu,
        QPushButton,
        QSpinBox,
        QStyleOptionTab,
        QTabBar,
        QTextEdit,
    )

    from logreader.config import APP_VERSION, LogreaderConfig
    from logreader.document_session import AnalysisPhase
    from logreader.file_loader import load_log
    from logreader.filter_snapshot import FilterSnapshot, PatternSnapshot
    from logreader.profiles import Profile
    from logreader.ui.about import AboutDialog
    from logreader.ui.qt_app import LogreaderWindow
    from logreader.ui.shortcut_reference import ShortcutReference
    from logreader.ui.theme import THEME_COLORS, viewer_font
    from logreader.ui.user_guide import (
        UserGuideDialog,
        _ContextExample,
        _FilterExample,
        _SourceExample,
    )
    from qt_helpers import (
        capture_analysis,
        click_summary_count,
        hover_tip,
        qt_application,
        rename_pattern,
        retire_window,
        trigger_pattern_action,
        wait_for_load,
        wait_for_search,
        wait_source,
        wait_until,
    )
except ModuleNotFoundError:
    PYSIDE_AVAILABLE = False
else:
    PYSIDE_AVAILABLE = True


@unittest.skipUnless(PYSIDE_AVAILABLE, "PySide6 is not installed")
class TabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt_application()

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        settings = patch.dict(os.environ, {"LOGREADER_SETTINGS_DIR": str(self.root / "settings")})
        settings.start()
        self.addCleanup(settings.stop)
        self.window = LogreaderWindow()
        self.addCleanup(retire_window, self.window)

    def tearDown(self):
        for index in range(self.window._tabs.count()):
            page = self.window._pages.widget(index)
            page.session.cancel_request()
            page._finish_analysis_request()

    def make_log(self, name, text="ERROR: example\n"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def open_log(self, name, text="ERROR: example\n"):
        path = self.make_log(name, text)
        self.assertTrue(self.window.load_file(path))
        wait_for_load(self.window._document)
        return self.window._document

    def displayed_tab_text(self, index):
        option = QStyleOptionTab()
        self.window._tabs.initStyleOption(option, index)
        return option.text

    def test_shared_analysis_keeps_local_filters_options_and_live_pattern_names_independent(self):
        window = self.window
        window.show()
        db = self.open_log("Database.log", "Worker Token id=10\nWorker Token Token id=11\n"
                           "Worker Token skip id=12\nworker denied id=13\n")
        dropdown = window._analyze_menu_button
        self.assertFalse(dropdown.isEnabled())
        profile = Profile("Database", FilterSnapshot(
            enabled_patterns=(), context=1, max_lines_scanned=3, combined_view=False, separate_entries=False,
            custom_patterns=(PatternSnapshot("denied"), PatternSnapshot("offline", enabled=False)),
        ))
        db.apply_profile(profile)
        db.filter_panel.set_pattern_drafts("not submitted", "[")
        db.analyze()
        wait_until(lambda: not db.session.is_busy)
        before = db.capture_session_tab()
        app = self.open_log("Application.log", "Worker Token id=20\n")
        app.filter_panel.restore_snapshot(FilterSnapshot(
            enabled_patterns=(), context=0, custom_patterns=(
                PatternSnapshot("Token", match_case=True, name="Access token"),
                PatternSnapshot("skip", exclude=True), PatternSnapshot("Worker", match_case=True, exclusive=True),
            ), regex_patterns=(PatternSnapshot(r"id=\d+"),),
        ))
        window.activateWindow()
        QTest.mouseClick(dropdown, Qt.MouseButton.LeftButton)
        menu = dropdown.popup_menu
        self.assertTrue(menu.isVisible())
        self.assertEqual([a.text() for a in menu.actions()], [
            "Analyze ALL tabs using:", "This tab's filters", "Each tab's filters",
        ])
        # The right edge of the row is also part of the command.
        QTest.mouseClick(menu, Qt.MouseButton.LeftButton,
                         pos=QPoint(menu.width() - 10, menu.actionGeometry(menu.actions()[1]).center().y()))
        wait_until(lambda: dropdown.isEnabled() and app.session.analysis is not None)
        self.assertIs(window._document, app)
        self.assertEqual(db.capture_session_tab(), before)
        self.assertIs(db.applied_profile, profile)
        self.assertFalse(db.profile_modified)
        config = db.session.analysis_config
        self.assertEqual((config.context, config.max_lines_scanned, config.combined_view, config.separate_entries),
                         (1, 3, False, False))
        self.assertEqual(window.statusBar().currentMessage(), app.status_message)
        window._select_document(db)
        wait_until(lambda: not db.session.is_busy)
        self.assertEqual(window.statusBar().currentMessage(), "3 of 4 lines scanned - UTF-8")
        text = db.results_view.editor.toPlainText()
        self.assertIn("Access token", text)
        rename_pattern(db.filter_panel._custom_pattern_list, 0, "Local only")
        self.assertEqual(db.results_view.editor.toPlainText(), text)

        # The main button's mnemonic still runs this tab with its own filters.
        old = app.session.request_generation
        window.activateWindow()
        wait_until(window.isActiveWindow)
        QTest.keyClick(window.windowHandle(), Qt.Key.Key_A, Qt.KeyboardModifier.AltModifier)
        wait_until(lambda: not db.session.is_busy and db.match_count == 1)
        self.assertEqual(window._tabs.tabText(0), "Database.log")
        self.assertIn("Local only", db.results_view.editor.toPlainText())
        self.assertEqual(app.session.request_generation, old)

    def test_all_tabs_only_reports_failures_and_preserves_file_details(self):
        window = self.window
        other = self.open_log("other.log")
        current = self.open_log("current.log", "ERROR: first\nERROR: second\n")
        workers = []
        with capture_analysis(workers):
            window.analyze_all(False)
        self.assertEqual(window.statusBar().currentMessage(), "")
        workers[0].run()
        wait_until(lambda: not current.session.is_busy)
        self.assertEqual(window.statusBar().currentMessage(), "All 2 lines scanned - UTF-8")
        current.apply_profile(Profile("Timeouts", FilterSnapshot(enabled_patterns=("timeout",))))
        self.assertEqual(window.statusBar().currentMessage(), "All 2 lines scanned - UTF-8")
        with patch("logreader.workers.analysis_worker.analyze_lines", side_effect=RuntimeError("bad pattern")):
            workers[1].run()
        wait_until(window._analyze_menu_button.isEnabled)
        self.assertEqual(window.statusBar().currentMessage(), "1 of 2 files failed to analyze")
        current.results_view.set_source_active(True)
        self.assertEqual(window.statusBar().currentMessage(), "2 lines shown - UTF-8")
        window._select_document(other)
        self.assertEqual(window.statusBar().currentMessage(), "Analysis failed: bad pattern")
        window.close_tab(0)
        current.results_view.set_source_active(False)
        self.assertEqual(window.statusBar().currentMessage(), "All 2 lines scanned - UTF-8")

    def test_reload_after_shared_run_only_binds_local_names_on_success(self):
        window = self.window
        local = self.open_log("local.log", "custom failure")
        local.filter_panel.restore_snapshot(FilterSnapshot(
            enabled_patterns=(), custom_patterns=(PatternSnapshot("custom"),),
        ))
        source = self.open_log("source.log", "failure")
        source.filter_panel.restore_snapshot(FilterSnapshot(
            enabled_patterns=(), custom_patterns=(PatternSnapshot("failure", name="Shared label"),),
        ))
        local.results_view.set_source_active(True)
        window.analyze_all(True)
        wait_until(window._analyze_menu_button.isEnabled)
        window._select_document(local)
        wait_until(lambda: not local.session.is_busy)
        self.assertFalse(local.results_view.source_active)
        path = local.session.path
        path.unlink()
        local.reload_file()
        wait_until(lambda: not local.session.is_busy)
        self.assertEqual(window.statusBar().currentMessage(), "Reload failed. Showing previous contents.")
        rename_pattern(local.filter_panel._custom_pattern_list, 0, "Local label")
        self.assertIn("Shared label", local.results_view.editor.toPlainText())

        path.write_text("custom", encoding="utf-8")
        local.reload_file()
        wait_until(lambda: not local.session.is_busy)
        rename_pattern(local.filter_panel._custom_pattern_list, 0, "New local label")
        self.assertIn("New local label", local.results_view.editor.toPlainText())

    def test_first_file_controls_keep_their_geometry_from_the_first_paint(self):
        self.window.show()
        self.app.processEvents()
        path = self.make_log("slow.log")
        release = Event()
        frames = []

        def slow_load(*args, **kwargs):
            if not release.wait(5):
                raise TimeoutError("Test load was not released")
            return load_log(*args, **kwargs)

        class PaintGeometry(QObject):
            def eventFilter(self, obj, event):
                if event.type() == QEvent.Type.Paint:
                    frames.append([widget.geometry() for widget in widgets])
                return False

        observer = PaintGeometry()
        with patch("logreader.workers.load_worker.load_log", side_effect=slow_load):
            self.assertTrue(self.window.load_file(path))
            page = self.window._document
            widgets = (page.controls_container, page.filter_panel, page.results_view)
            page.filter_panel.installEventFilter(observer)
            try:
                wait_until(lambda: bool(frames))
            finally:
                release.set()
                wait_for_load(page)
                page.filter_panel.removeEventFilter(observer)

        self.assertTrue(frames)
        settled = [widget.geometry() for widget in widgets]
        for frame in frames:
            self.assertEqual(frame, settled)

    def test_http_summary_click_selects_the_status_and_literal_search_finds_both_numbers(self):
        self.window.show()
        line = "HTTP/1.1 503 response_size=503"
        page = self.open_log("http.log", line + "\n")
        panel, view = page.filter_panel, page.results_view
        for key, box in panel._pattern_checkboxes.items():
            box.setChecked(key == "http_5xx")
        panel._tabs.setCurrentIndex(2)
        QTest.keyClicks(panel._custom_pattern, "503")
        QTest.keyClick(panel._custom_pattern, Qt.Key.Key_Return)
        for combined, copies in ((True, 1), (False, 2)):
            with self.subTest(combined=combined):
                panel._combined_view.setChecked(combined)
                done = QSignalSpy(page.analysis_finished)
                QTest.mouseClick(self.window._analyze_button, Qt.MouseButton.LeftButton)
                wait_until(done.count)
                editor = view.editor
                click_summary_count(view, "HTTP 5xx 1")
                wait_for_search(view)
                self.assertEqual(view._search_count_label.text(), f"1 / {copies}")
                self.assertEqual(list(view._search_matches), [(row, 9, 12) for row in range(copies)])
                self.assertEqual(editor.caret.column, 9)
                current = editor.extraSelections()[-1]
                self.assertEqual(current.cursor.selectedText(), "503")

                view._search_input.selectAll()
                QTest.keyClicks(view._search_input, "503")
                QTest.keyClick(view._search_input, Qt.Key.Key_Return)
                wait_for_search(view)
                self.assertEqual(view._search_count_label.text(), f"{copies * 2} matches")
                self.assertEqual(list(view._search_matches), [
                    (row, start, start + 3) for row in range(copies) for start in (9, line.rindex("503"))
                ])

        QTest.mouseClick(view._source_button, Qt.MouseButton.LeftButton)
        wait_source(view)
        QTest.keyClicks(view._search_input, "503")
        QTest.keyClick(view._search_input, Qt.Key.Key_Return)
        wait_source(view)
        matches = view.source_view.matches
        self.assertEqual(
            list(zip(matches.lines, matches.starts, matches.ends, strict=True)),
            [(0, 9, 12), (0, line.rindex("503"), len(line))],
        )

    def test_line_wrapping_is_shared_between_views_but_independent_between_tabs(self):
        self.window.show()
        wrap = self.window._line_wrapping_action
        first = self.open_log("first.log").results_view
        first._line_wrap_check.click()
        self.assertTrue(wrap.isChecked())
        second = self.open_log("second.log").results_view
        for index, view, enabled in ((0, first, True), (1, second, False), (0, first, True)):
            self.window._tabs.setCurrentIndex(index)
            for source_active in (True, False):
                view.set_source_active(source_active)
                wait_source(view)
                editor = view.source_view.editor if source_active else view.editor
                self.assertEqual(wrap.isChecked(), enabled)
                self.assertEqual(view._line_wrap_check.isChecked(), enabled)
                self.assertEqual(editor.lineWrapMode() != editor.LineWrapMode.NoWrap, enabled)

    def test_view_menu_actions_follow_header_controls_and_empty_state(self):
        self.window.show()
        menu = self.window._view_menu
        workspace, navigate, patterns, pin, text, wrap, font, zoom = menu.actions()
        self.assertEqual([item.text() for item in menu.actions()],
                         ["Workspace", "Go to source\tMouse Forward", "Show patterns and options",
                          "Pin match summary", "Text", "Line wrapping", "Font", "Zoom"])
        self.assertFalse(workspace.isEnabled() or text.isEnabled())
        actions = (navigate, patterns, pin, wrap, font, zoom)
        self.assertTrue(all(not item.isEnabled() for item in actions))
        self.assertTrue(all(not item.icon().isNull() for item in (navigate, font, zoom)))
        source_icon = navigate.icon().cacheKey()
        page = self.open_log("view.log")
        view = page.results_view
        self.assertTrue(all(item.isEnabled() for item in (navigate, patterns, wrap, font, zoom)))
        self.assertTrue(patterns.isChecked())
        self.assertFalse(pin.isEnabled())
        button_width = view._source_button.width()
        controls = (view._source_button, view._search_input, view._previous_match_button, view._next_match_button)
        self.assertFalse(any(control.toolTip() for control in controls))
        navigate.trigger()
        self.assertTrue(view.source_active)
        wait_source(view)
        self.assertEqual(view._source_button.width(), button_width)
        self.assertIn("ERROR: example", view.source_view.editor.toPlainText())
        self.assertEqual(navigate.text(), "Go to results\tMouse Back")
        self.assertFalse(any(control.toolTip() for control in controls))
        self.assertNotEqual(navigate.icon().cacheKey(), source_icon)
        navigate.trigger()
        self.assertFalse(view.source_active)
        self.assertEqual(navigate.text(), "Go to source\tMouse Forward")
        self.assertEqual(navigate.icon().cacheKey(), source_icon)
        view._source_button.click()
        self.assertEqual(navigate.text(), "Go to results\tMouse Back")

        patterns.trigger()
        self.assertTrue(view.is_maximized)
        self.assertTrue(page.controls_container.isHidden())
        self.assertTrue(self.window.title_menus.isVisible())
        self.assertTrue(view._line_wrap_check.isVisible())
        self.assertFalse(patterns.isChecked())
        patterns.trigger()
        self.assertFalse(view.is_maximized)
        self.assertFalse(page.controls_container.isHidden())
        view._maximize_button.click()
        self.assertFalse(patterns.isChecked())

        self.window.close_tab(0)
        self.assertTrue(all(not item.isEnabled() for item in actions))
        self.assertEqual(navigate.text(), "Go to source\tMouse Forward")

    def test_view_menu_follows_active_tab_and_ignores_background_changes(self):
        self.window.show()
        first = self.open_log("first.log")
        view = first.results_view
        navigate = self.window._toggle_source_action
        patterns = self.window._show_patterns_action
        pin = self.window._pin_summary_action
        first.analyze()
        wait_until(lambda: view.results_ready)
        self.assertTrue(pin.isEnabled())
        self.assertFalse(pin.isChecked())
        QTest.mouseClick(view._inline_pin, Qt.MouseButton.LeftButton)
        self.assertTrue(pin.isChecked())
        QTest.mouseClick(view._pinned_summary.pin_button, Qt.MouseButton.LeftButton)
        self.assertFalse(pin.isChecked())
        pin.trigger()
        self.assertTrue(view.summary_pinned)

        second = self.open_log("second.log")
        self.assertTrue(patterns.isChecked())
        self.assertFalse(pin.isChecked())
        navigate.trigger()
        self.assertTrue(second.results_view.source_active)
        self.assertFalse(view.source_active)
        # A background tab's controls must not replace the active tab's menu state.
        view.set_source_active(True)
        wait_source(self.window._document.results_view)
        self.assertEqual(self.window.statusBar().currentMessage(), "1 line shown - UTF-8")
        view.set_source_active(False)
        wait_source(self.window._document.results_view)
        view.set_maximized(True)
        self.assertEqual(navigate.text(), "Go to results\tMouse Back")
        self.assertTrue(patterns.isChecked())
        self.assertFalse(pin.isEnabled())
        self.window._select_document(first)
        self.assertEqual(navigate.text(), "Go to source\tMouse Forward")
        self.assertFalse(patterns.isChecked())
        self.assertTrue(pin.isEnabled() and pin.isChecked())
        self.assertEqual(self.window.statusBar().currentMessage(), first.status_message)
        self.window.close_tab(0)
        self.assertIs(self.window._document, second)
        self.assertEqual(navigate.text(), "Go to results\tMouse Back")
        self.assertTrue(patterns.isChecked())
        self.assertFalse(pin.isChecked())
        wait_source(second.results_view)
        self.assertEqual(self.window.statusBar().currentMessage(), "1 line shown - UTF-8")
        navigate.trigger()
        self.assertFalse(second.results_view.source_active)
        self.assertEqual(self.window.statusBar().currentMessage(), second.status_message)

    def test_font_presets_apply_to_all_tabs_and_keep_zoom_and_wrapping_local(self):
        self.window.show()
        menu = self.window._font_menu
        self.assertEqual([a.text() for a in menu.actions()], [
            "Serif", "Courier Logline (9pt)", "Courier New (9pt)", "Courier Prime (9pt)",
            "Go Mono (9pt)", "Monaspace Xenon (9pt)",
            "Monaspace Xenon Light (8.5pt)", "Sans serif", "Consolas (9pt)", "Courier Prime Sans (9pt)",
            "Cousine (9pt)", "Google Sans Code (8.5pt)", "Inconsolata (10pt)", "Source Code Pro (8.5pt)",
        ])
        fonts = {a.data(): a for a in menu.actions() if a.isCheckable()}
        logline = fonts["Courier Logline"]
        inconsolata = fonts["Inconsolata"]
        for family in ("Courier Logline", "Courier Prime", "Go Mono", "Monaspace Xenon", "Courier Prime Sans",
                       "Cousine", "Google Sans Code", "Inconsolata", "Source Code Pro"):
            self.assertTrue({"Regular", "Bold"}.issubset(QFontDatabase.styles(family)), family)
        # Only the system fonts may be missing on the offscreen platform.
        has_family = QFontDatabase.hasFamily
        system_fonts = {"Courier New", "Consolas"}
        with patch.object(QFontDatabase, "hasFamily", lambda name: name in system_fonts or has_family(name)), \
                patch("logreader.ui.qt_app.show_warning") as warning:
            page = self.open_log("fonts.log")
            view = page.results_view
            self.assertFalse(any(a.isEnabled() for a in menu.actions() if not a.isCheckable()))
            self.assertTrue(logline.isChecked())
            self.assertEqual(view.editor.font().family(), "Courier Logline")
            self.assertEqual(view.editor.font().pointSizeF(), 9)
            self.assertEqual(view.source_view.editor.font(), view.editor.font())
            for family, action in fonts.items():
                with self.subTest(font=family):
                    self.assertTrue(action.isEnabled())
                    action.trigger()
                    warning.assert_not_called()
                    self.assertEqual(view.capture_appearance().font_family, family)
                    self.assertEqual(view.source_view.editor.font(), view.editor.font())
                    self.assertEqual(f"{family} ({view.editor.font().pointSizeF():g}pt)", action.text())
            view.set_source_active(True)
            wait_source(view)
            inconsolata.trigger()
            view.zoom(2)
            view.set_line_wrapping(True)
            self.assertEqual(view.editor.font().pointSizeF(), 12)
            second = self.open_log("second.log")
            self.assertTrue(inconsolata.isChecked())
            self.assertEqual(second.results_view.editor.font(), viewer_font("Inconsolata"))
            self.assertFalse(second.results_view.line_wrapping)
            google = fonts["Google Sans Code"]
            google.trigger()
            self.window._select_document(page)
            self.assertEqual([a for a in menu.actions() if a.isChecked()], [google])
            self.assertTrue(view.line_wrapping)
            self.assertEqual(view.source_view.editor.font(), viewer_font("Google Sans Code", 10.5))
            self.window._reset_zoom_action.trigger()
            for tab in (view, second.results_view):
                for editor in (tab.editor, tab.source_view.editor):
                    self.assertEqual(editor.font(), viewer_font("Google Sans Code"))

    def test_xenon_light_preserves_bold_matches_and_survives_zoom(self):
        self.window.show()
        page = self.open_log("light.log", "ERROR: example\n")
        view = page.results_view
        finished = QSignalSpy(page.analysis_finished)
        page.analyze()
        wait_until(finished.count)
        fonts = {a.data(): a for a in self.window._font_menu.actions() if a.isCheckable()}
        light = fonts["Monaspace Xenon Light"]
        light.trigger()
        cursor = view.editor.document().find("ERROR: example")
        self.assertFalse(cursor.isNull())
        self.assertEqual(cursor.charFormat().font().weight(), QFont.Weight.Light)
        cursor.setPosition(cursor.selectionStart() + 1)
        self.assertEqual(cursor.charFormat().font().weight(), QFont.Weight.Bold)
        view.set_source_active(True)
        wait_source(view)
        view.zoom(1)
        self.assertEqual(view.editor.font().pointSizeF(), 9.5)
        view.reset_zoom()
        self.assertEqual(view.editor.font().pointSizeF(), 8.5)
        self.assertEqual(view.source_view.editor.font().weight(), QFont.Weight.Light)
        self.assertTrue(light.isChecked())
        fonts["Monaspace Xenon"].trigger()
        self.assertEqual(view.editor.font().weight(), QFont.Weight.Normal)

    def test_courier_logline_symbols_use_one_column_without_fallback(self):
        font = viewer_font("Courier Logline")
        column = QFontMetricsF(font).horizontalAdvance("0")
        for bold in (False, True):
            font.setBold(bold)
            face = QRawFont.fromFont(font)
            self.assertEqual(face.familyName(), "Courier Logline")
            self.assertEqual(face.weight(), QFont.Weight.Bold if bold else QFont.Weight.Normal)
            metrics = QFontMetricsF(font)
            for char in "\uFFFD\u2007│─┼→αβγσμ":
                with self.subTest(bold=bold, char=char):
                    self.assertTrue(face.supportsCharacter(ord(char)))
                    self.assertEqual(metrics.horizontalAdvance(char), column)
            self.assertEqual(metrics.horizontalAdvance("x\u0304"), column)

    def test_bundled_courier_spacing_tracks_zoom_in_both_editors(self):
        self.window.show()
        view = self.open_log("spacing.log", "0123456789\nERROR: example\n").results_view
        view.set_source_active(True)
        wait_source(view)
        source = view.source_view.editor
        for family in ("Courier Logline", "Courier Prime", "Courier Prime Sans"):
            with self.subTest(font=family):
                view.set_viewer_font(family)
                preset = source.font()
                view.zoom(1)
                self.assertEqual(view.editor.font(), viewer_font(family, 10))
                view.zoom(-1)
                self.assertEqual(source.font(), preset)
                self.assertEqual(view.editor.font(), preset)
                if os.name == "nt" and source.logicalDpiY() == 96 and source.devicePixelRatioF() == 1:
                    cursor = QTextCursor(source.document().firstBlock())
                    origin = source.cursorRect(cursor).topLeft()
                    cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
                    self.assertEqual(source.cursorRect(cursor).x() - origin.x(), 70)
                    cursor.movePosition(QTextCursor.MoveOperation.NextBlock)
                    self.assertEqual(source.cursorRect(cursor).y() - origin.y(), 14)

    def test_zoom_menu_updates_both_editors_in_only_the_active_tab(self):
        zoom_in, zoom_out, reset = self.window._zoom_menu.actions()
        self.assertEqual([action.text() for action in (zoom_in, zoom_out, reset)],
                         ["Zoom in\tCtrl + Wheel ↑", "Zoom out\tCtrl + Wheel ↓", "Reset zoom"])
        self.assertTrue(all(action.shortcut().isEmpty() for action in (zoom_in, zoom_out, reset)))
        self.assertTrue(all(not action.icon().isNull() for action in (zoom_in, zoom_out, reset)))
        self.assertTrue(all(not action.isEnabled() for action in (zoom_in, zoom_out, reset)))
        first = self.open_log("first.log")
        results = first.results_view.editor
        source = first.results_view.source_view.editor
        results_size, source_size = results.font().pointSizeF(), source.font().pointSizeF()
        zoom_in.trigger()
        self.assertGreater(results.font().pointSizeF(), results_size)
        self.assertEqual(source.font().pointSizeF(), results.font().pointSizeF())
        zoom_out.trigger()
        self.assertEqual(results.font().pointSizeF(), results_size)
        self.assertEqual(source.font().pointSizeF(), source_size)
        first.results_view.set_source_active(True)
        wait_source(self.window._document.results_view)
        zoom_in.trigger()
        self.assertGreater(source.font().pointSizeF(), source_size)
        self.assertEqual(results.font().pointSizeF(), source.font().pointSizeF())

        second = self.open_log("second.log")
        second_size = second.results_view.editor.font().pointSizeF()
        self.assertEqual(second_size, results_size)
        zoom_out.trigger()
        self.assertLess(second.results_view.editor.font().pointSizeF(), second_size)
        self.assertGreater(source.font().pointSizeF(), source_size)
        self.window._select_document(first)
        reset.trigger()
        self.assertEqual(source.font().pointSizeF(), source_size)
        self.assertEqual(results.font().pointSizeF(), results_size)
        self.assertLess(second.results_view.editor.font().pointSizeF(), second_size)
        self.window.close_tab(0)
        reset.trigger()
        self.assertEqual(second.results_view.editor.font().pointSizeF(), second_size)

    def test_help_menu_and_f1_open_the_same_guide_and_keep_the_selected_topic(self):
        window = self.window
        window.show()
        window.activateWindow()
        menu = window.title_menus.findChild(QMenu, "helpMenu")
        self.assertEqual(menu.actions()[0].text(), "User guide")
        QTest.keyClick(window.windowHandle(), Qt.Key.Key_H, Qt.KeyboardModifier.AltModifier)
        QTest.keyClick(menu, Qt.Key.Key_Return)
        dialog = window.findChild(UserGuideDialog)
        self.assertTrue(dialog.isVisible())
        self.assertFalse(dialog.isModal())
        self.assertEqual(dialog.topics.currentItem().text(), "Analyze a log")
        self.assertEqual(dialog.pages.currentWidget().accessibleName(), "Analyze your first log")

        QTest.mouseClick(dialog.related.buttons[0], Qt.MouseButton.LeftButton)
        self.assertEqual(dialog.topics.currentItem().text(), "Reading results")
        self.assertEqual(dialog.pages.currentWidget().accessibleName(), "Understand matches and counts")
        QTest.keyClick(dialog.windowHandle(), Qt.Key.Key_Escape)
        self.assertFalse(dialog.isVisible())
        window.activateWindow()
        wait_until(window.isActiveWindow)
        QTest.keyClick(window.windowHandle(), Qt.Key.Key_F1)
        wait_until(dialog.isActiveWindow)
        self.assertEqual(window.findChildren(UserGuideDialog), [dialog])
        self.assertEqual(dialog.topics.currentItem().text(), "Reading results")
        window.close()
        self.assertFalse(dialog.isVisible())

    def test_guide_related_links_open_the_named_topics(self):
        dialog = UserGuideDialog(self.window)
        for index in range(dialog.picker.count()):
            topic = dialog.picker.itemText(index)
            for link in dialog.related.buttons:
                dialog._select_topic(topic)
                target = link.text()
                with self.subTest(topic=topic, target=target):
                    self.assertNotEqual(topic, target)
                    link.click()
                    self.assertEqual(dialog.topics.currentItem().text(), target)

    def test_guide_navigation_skips_group_headings_and_the_troubleshooting_divider(self):
        self.window.show()
        self.window._show_user_guide()
        dialog = self.window.findChild(UserGuideDialog)
        topics = dialog.topics
        self.assertEqual(topics.verticalScrollBar().maximum(), 0)
        for title in ("Getting started", "Search patterns", "Analysis options", "Saving and sharing"):
            heading, = topics.findItems(title, Qt.MatchFlag.MatchExactly)
            QTest.mouseClick(topics.viewport(), Qt.MouseButton.LeftButton,
                             pos=topics.visualItemRect(heading).center())
            self.assertEqual(topics.currentItem().text(), "Analyze a log")

        QTest.keyClick(topics, Qt.Key.Key_End)
        self.assertEqual(topics.currentItem().text(), "Troubleshooting")
        QTest.keyClick(topics, Qt.Key.Key_Up)
        self.assertEqual(topics.currentItem().text(), "Profiles and defaults")
        QTest.keyClick(topics, Qt.Key.Key_Home)
        self.assertEqual(topics.currentItem().text(), "Analyze a log")
        for title in ("Reading results", "Results and source", "Text search", "Built-in patterns"):
            QTest.keyClick(topics, Qt.Key.Key_Down)
            self.assertEqual(topics.currentItem().text(), title)

    def test_guide_keeps_the_sidebar_at_its_narrowest_width(self):
        self.window.show()
        self.window._show_user_guide()
        dialog = self.window.findChild(UserGuideDialog)
        self.app.processEvents()
        self.assertEqual(dialog.sidebar.width(), 230)
        reading_width = dialog.pages.width()
        dialog.resize(dialog.width() + 200, dialog.height())
        self.assertEqual(dialog.pages.width(), reading_width + 200)

    def test_guide_keeps_topic_navigation_in_sync_at_narrow_widths(self):
        self.window.show()
        self.window._show_user_guide()
        dialog = self.window.findChild(UserGuideDialog)
        QTest.keyClick(dialog.topics, Qt.Key.Key_Down)
        dialog.resize(420, 400)
        self.assertFalse(dialog.topics.isVisible())
        self.assertTrue(dialog.picker.isVisible())
        self.assertEqual(dialog.picker.currentText(), "Reading results")
        QTest.keyClick(dialog.picker, Qt.Key.Key_Down)
        self.assertEqual(dialog.pages.currentWidget().accessibleName(), "Navigate between results and the original file")
        dialog.resize(826, 580)
        self.assertTrue(dialog.topics.isVisible())
        self.assertEqual(dialog.topics.currentItem().text(), "Results and source")

    def test_guide_example_switches_and_clears_matches_without_changing_the_log_search(self):
        self.window.show()
        view = self.open_log("example.log").results_view
        view._search_input.setText("database")
        self.window._show_user_guide()
        dialog = self.window.findChild(UserGuideDialog)
        QTest.keyClick(dialog.topics, Qt.Key.Key_Down)
        error, refused = dialog.pages.currentWidget().findChildren(QPushButton, "samplePattern")
        QTest.mouseClick(error, Qt.MouseButton.LeftButton)
        self.assertTrue(error.isChecked())
        refused.setFocus()
        QTest.keyClick(refused, Qt.Key.Key_Return)
        self.assertFalse(error.isChecked())
        self.assertTrue(refused.isChecked())
        QTest.keyClick(refused, Qt.Key.Key_Space)
        self.assertFalse(refused.isChecked())
        self.assertEqual(view._search_input.text(), "database")

    def guide_example(self, topic, example_type):
        self.window.show()
        self.window._show_user_guide()
        dialog = self.window.findChild(UserGuideDialog)
        dialog._select_topic(topic)
        return dialog.pages.currentWidget().findChild(example_type)

    def example_captions(self, example):
        return {
            number: QTextDocumentFragment.fromHtml(caption.text()).toPlainText()
            for number, (row, _, caption) in example.rows.items() if row.isVisible()
        }

    def test_guide_context_example_merges_overlapping_lines(self):
        example = self.guide_example("Context and layout", _ContextExample)
        self.assertEqual(list(self.example_captions(example)), [41, 42, 43, 45, 46, 47])
        QTest.mouseClick(example.group.button(0), Qt.MouseButton.LeftButton)
        self.assertEqual(self.example_captions(example), {42: "Match", 46: "Match"})
        QTest.mouseClick(example.group.button(2), Qt.MouseButton.LeftButton)
        captions = self.example_captions(example)
        self.assertEqual(list(captions), list(range(40, 49)))
        self.assertEqual(captions[44], "Shared context")
        self.assertEqual(example.detail.text(), "9 lines shown")

    def test_guide_source_example_keeps_the_selected_line_and_leaves_the_log_in_results(self):
        view = self.open_log("example.log").results_view
        example = self.guide_example("Results and source", _SourceExample)
        results = {41: "", 42: "Selected", 43: ""}
        self.assertEqual(self.example_captions(example), results)
        QTest.mouseClick(example.switch, Qt.MouseButton.LeftButton)
        source = self.example_captions(example)
        self.assertEqual(list(source), list(range(39, 46)))
        self.assertEqual(source[42], "Selected")
        self.assertFalse(view.source_active)
        example.switch.setFocus()
        QTest.keyClick(example.switch, Qt.Key.Key_Return)
        self.assertEqual(self.example_captions(example), results)

    def test_guide_line_filters_distinguish_counted_errors_from_context(self):
        panel = self.open_log("example.log").filter_panel
        original = panel.capture_snapshot()
        example = self.guide_example("Line filters", _FilterExample)
        self.assertEqual(self.example_captions(example), {
            31: "No “Printer”", 32: "Counted", 33: "Has “Test”", 34: "No “ERROR:”",
        })
        example.context.click()
        self.assertEqual(self.example_captions(example), {31: "Context only", 32: "Counted", 33: "Context only"})
        self.assertEqual(example.total.text(), "1 match")
        example.exclude.click()
        self.assertEqual(self.example_captions(example), {
            31: "Context only", 32: "Counted", 33: "Counted", 34: "Context only",
        })
        example.exclusive.click()
        self.assertEqual(example.total.text(), "3 matches")
        self.assertEqual(panel.capture_snapshot(), original)

    def test_mouse_shortcut_selection_marks_only_the_edge_and_updates_the_diagram(self):
        self.window.show()
        self.window._show_shortcut_reference()
        dialog = self.window.findChild(ShortcutReference)
        self.assertEqual(dialog.scroll.verticalScrollBar().maximum(), 0)
        source, results = dialog.mouse_group.buttons()[:2]
        self.assertEqual(dialog.diagram.accessibleName(), "Mouse Forward")
        forward = dialog.diagram.grab().toImage()
        QTest.mouseClick(results, Qt.MouseButton.LeftButton, pos=results.label.geometry().center())
        self.assertEqual(dialog.diagram.accessibleName(), "Mouse Back")
        self.assertNotEqual(dialog.diagram.grab().toImage(), forward)
        image = dialog.grab().toImage()

        def row_color(button, x):
            point = button.mapTo(dialog, QPoint(x, button.height() // 2))
            return image.pixelColor(point * image.devicePixelRatio()).name()

        self.assertNotEqual(row_color(source, 7), THEME_COLORS["ui_accent"])
        self.assertEqual(row_color(results, 7), THEME_COLORS["ui_accent"])
        self.assertEqual(row_color(results, results.width() // 2), THEME_COLORS["ui_canvas"])

    def test_shortcuts_reveal_keyboard_selection_when_stacked_and_restore_the_split(self):
        self.window.show()
        self.window._show_shortcut_reference()
        dialog = self.window.findChild(ShortcutReference)
        keyboard, mouse = dialog.keyboard_pane, dialog.mouse_pane
        original = mouse.geometry()
        self.assertEqual(mouse.x() - keyboard.width(), 1)
        dialog.resize(420, 420)
        self.app.processEvents()
        self.assertEqual(mouse.y() - keyboard.height(), 1)
        QTest.keyClick(dialog.mouse_group.checkedButton(), Qt.Key.Key_End)
        selected = dialog.mouse_group.checkedButton()
        self.assertEqual(selected.label.text(), "Zoom out")
        self.assertEqual(dialog.diagram.accessibleName(), "Wheel down")
        viewport = dialog.scroll.viewport()
        self.assertTrue(viewport.rect().contains(selected.mapTo(viewport, selected.rect().center())))
        dialog.resize(826, 580)
        wait_until(lambda: mouse.geometry() == original)
        QTest.keyClick(selected, Qt.Key.Key_Up)
        self.assertEqual(dialog.diagram.accessibleName(), "Wheel up")

    def test_help_menu_reuses_the_reference_while_the_log_stays_usable(self):
        window = self.window
        window.show()
        window.activateWindow()
        menu = window.title_menus.findChild(QMenu, "helpMenu")
        action = menu.actions()[1]
        self.assertEqual(action.text(), "Keyboard and mouse shortcuts")
        QTest.keyClick(window.windowHandle(), Qt.Key.Key_H, Qt.KeyboardModifier.AltModifier)
        self.assertTrue(menu.isVisible())
        QTest.keyClick(menu, Qt.Key.Key_Down)
        QTest.keyClick(menu, Qt.Key.Key_Return)
        dialog = window.findChild(ShortcutReference)
        self.assertTrue(dialog.isVisible())
        self.assertFalse(menu.isVisible())
        self.assertIsNone(self.app.activeModalWidget())

        view = self.open_log("reference.log").results_view
        window.activateWindow()
        QTest.keyClick(window.windowHandle(), Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(view._search_input, "example")
        self.assertTrue(view._search_input.hasFocus())
        self.assertEqual(view._search_input.text(), "example")
        self.assertTrue(dialog.isVisible())

        dialog.move(60, 80)
        position = dialog.pos()
        QTest.mouseClick(window.title_menus, Qt.MouseButton.LeftButton,
                         pos=window.title_menus.actionGeometry(menu.menuAction()).center())
        point = QPoint(menu.width() - 2, menu.actionGeometry(action).center().y())
        QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=point)
        wait_until(dialog.isActiveWindow)
        self.assertEqual(window.findChildren(ShortcutReference), [dialog])
        self.assertEqual(dialog.pos(), position)
        QTest.keyClick(dialog.windowHandle(), Qt.Key.Key_Escape)
        self.assertFalse(dialog.isVisible())
        self.assertTrue(window.isVisible())
        action.trigger()
        self.assertTrue(dialog.isVisible())
        window.close()
        self.assertFalse(dialog.isVisible())

    def test_about_menu_opens_release_documents_in_one_nonmodal_window(self):
        window = self.window
        window.show()
        menu = window.title_menus.findChild(QMenu, "helpMenu")
        action = next(action for action in menu.actions() if action.text() == "About Logreader")
        image = action.icon().pixmap(16, 16).toImage()
        colors = (image.pixelColor(x, y) for y in range(image.height()) for x in range(image.width()))
        self.assertEqual({color.name() for color in colors if color.alpha() == 255}, {"#ffffff"})
        action.trigger()
        dialog = window.findChild(AboutDialog)
        self.assertTrue(dialog.isVisible())
        self.assertFalse(dialog.isModal())
        self.assertEqual(dialog.topics.currentItem().text(), "Overview")
        root = Path(__file__).resolve().parents[1]
        for name, path in (("License", root / "LICENSE"),
                           ("Third-party notices", root / "packaging/windows-x64/THIRD-PARTY-NOTICES.txt")):
            QTest.keyClick(dialog.topics, Qt.Key.Key_Down)
            self.assertEqual(dialog.topics.currentItem().text(), name)
            reader = dialog.pages.currentWidget().findChild(QTextEdit)
            self.assertTrue(reader.isReadOnly())
            source = path.read_text(encoding="utf-8")
            body = source.lstrip().removeprefix("GNU GENERAL PUBLIC LICENSE\n")
            paragraphs = (line for line in body.splitlines() if not line.startswith("---"))
            self.assertEqual(reader.toPlainText().split(), " ".join(paragraphs).split())
            reader.selectAll()
            self.assertEqual(reader.createMimeDataFromSelection().text(), source)
        self.open_log("about.log")
        window.activateWindow()
        action.trigger()
        wait_until(dialog.isActiveWindow)
        self.assertEqual(window.findChildren(AboutDialog), [dialog])
        self.assertEqual(dialog.topics.currentItem().text(), "Third-party notices")
        dialog.close()
        action.trigger()
        self.assertEqual(dialog.topics.currentItem().text(), "Overview")
        window.close()
        self.assertFalse(dialog.isVisible())

    def test_about_folder_link_requires_focus_and_stays_available_in_narrow_notices(self):
        self.window.show()
        self.window._show_about()
        dialog = self.window.findChild(AboutDialog)
        with patch("logreader.ui.about.QDesktopServices.openUrl") as open_url:
            QTest.keyClick(dialog.topics, Qt.Key.Key_End)
            QTest.keyClick(dialog.topics, Qt.Key.Key_Return)
            open_url.assert_not_called()
            dialog.resize(420, 480)
            self.assertEqual(dialog.picker.currentText(), "Third-party notices")
            link, = (b for b in dialog.findChildren(QPushButton, "licensesLink") if b.isVisible())
            link.setFocus()
            QTest.keyClick(link, Qt.Key.Key_Return)
            open_url.assert_called_once()
            self.assertEqual(Path(open_url.call_args.args[0].toLocalFile()),
                             Path(__file__).resolve().parents[1] / "packaging/windows-x64/licenses")

    def test_about_opens_in_the_upper_third_and_expands_downward(self):
        self.window.setGeometry(100, 60, 1000, 900)
        self.window.show()
        with patch.object(self.window.screen(), "availableGeometry", return_value=QRect(0, 0, 1600, 1200)):
            self.window._show_about()
            dialog = self.window.findChild(AboutDialog)
            frame = self.window.frameGeometry()
            self.assertAlmostEqual(dialog.geometry().center().y(), frame.top() + frame.height() // 3, delta=1)
            top = dialog.y()
            for section in ("License", "Third-party notices"):
                dialog._select_topic(section)
                self.assertEqual(dialog.y(), top)

    def test_about_sections_restore_their_size_and_keep_the_sidebar_fixed(self):
        self.window.show()
        menu = self.window.title_menus.findChild(QMenu, "helpMenu")
        action = next(action for action in menu.actions() if action.text() == "About Logreader")
        action.trigger()
        dialog = self.window.findChild(AboutDialog)
        topics = dialog.topics
        about_size = dialog.size()
        sidebar_width = dialog.sidebar.width()
        bounds = dialog.screen().availableGeometry()
        manual_size = about_size + QSize(100, 40)
        for name in ("License", "Third-party notices", "Overview"):
            with self.subTest(section=name):
                if name == "Overview":
                    dialog._select_topic("License")
                dialog.move(bounds.bottomRight() - QPoint(dialog.width() - 1, dialog.height() - 1))
                item, = topics.findItems(name, Qt.MatchFlag.MatchExactly)
                QTest.mouseClick(topics.viewport(), Qt.MouseButton.LeftButton, pos=topics.visualItemRect(item).center())
                size = dialog.size()
                if name == "Overview":
                    self.assertEqual(size, about_size)
                else:
                    self.assertEqual(size.width(), about_size.width())
                    self.assertGreater(size.height(), about_size.height())
                self.assertTrue(bounds.contains(dialog.geometry()))
                self.assertEqual(dialog.sidebar.width(), sidebar_width)

                dialog.resize(manual_size)
                self.assertEqual(dialog.sidebar.width(), sidebar_width)
                QTest.mouseClick(topics.viewport(), Qt.MouseButton.LeftButton, pos=topics.visualItemRect(item).center())
                self.assertEqual(dialog.size(), size)

                dialog.resize(manual_size)
                action.trigger()
                self.assertEqual(topics.currentItem().text(), name)
                self.assertEqual(dialog.size(), size)

                dialog.resize(manual_size)
                QTest.mouseClick(dialog.close_button, Qt.MouseButton.LeftButton)
                self.assertFalse(dialog.isVisible())
                action.trigger()
                self.app.processEvents()
                self.assertTrue(dialog.isVisible())
                self.assertEqual(topics.currentItem().text(), "Overview")
                self.assertEqual(dialog.size(), about_size)

    def test_view_toggles_keep_menu_open_and_update_labels(self):
        page = self.open_log("view.log")
        view = page.results_view
        self.window.show()
        page.analyze()
        wait_until(lambda: view.results_ready)
        menu = self.window._view_menu
        self.addCleanup(menu.close)
        menu.popup(QPoint(80, 80))
        self.app.processEvents()

        def activate(action, key):
            menu.setActiveAction(action)
            if key is None:
                QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(action).center())
            else:
                QTest.keyClick(menu, key)
            self.assertTrue(menu.isVisible())

        pin = self.window._pin_summary_action
        for key in (None, Qt.Key.Key_Return):
            activate(pin, key)
            self.assertTrue(pin.isChecked())
            for source_active in (True, False):
                action = self.window._toggle_source_action
                activate(action, key)
                wait_source(view)
                self.assertEqual(view.source_active, source_active)
                destination = "Go to results\tMouse Back" if source_active else "Go to source\tMouse Forward"
                self.assertEqual(action.text(), destination)
                self.assertEqual(pin.isEnabled(), not source_active)
                self.assertTrue(pin.isChecked())
                activate(self.window._line_wrapping_action, key)
                self.assertEqual(view._line_wrap_check.isChecked(), source_active)
                for expanded in (True, False):
                    action = self.window._show_patterns_action
                    activate(action, key)
                    self.assertEqual(view.is_maximized, expanded)
                    self.assertEqual(action.isChecked(), not expanded)
            activate(pin, key)
            self.assertFalse(view.summary_pinned)
        QTest.keyClick(menu, Qt.Key.Key_Escape)
        self.assertFalse(menu.isVisible())

    def test_zoom_clicks_keep_menus_open_for_repeated_adjustments(self):
        editor = self.open_log("zoom.log").results_view.editor
        initial_size = editor.font().pointSizeF()
        self.window.show()
        self.app.processEvents()
        view, zoom = self.window._view_menu, self.window._zoom_menu
        self.addCleanup(view.close)
        self.addCleanup(zoom.close)
        QTest.mouseClick(self.window.title_menus, Qt.MouseButton.LeftButton,
                         pos=self.window.title_menus.actionGeometry(view.menuAction()).center())
        view.setActiveAction(zoom.menuAction())
        QTest.keyClick(view, Qt.Key.Key_Right)
        self.assertTrue(zoom.isVisible())
        for action, direction in ((self.window._zoom_in_action, 1),
                                  (self.window._zoom_out_action, -1)):
            for _ in range(2):
                before = editor.font().pointSizeF()
                QTest.mouseClick(zoom, Qt.MouseButton.LeftButton,
                                 pos=zoom.actionGeometry(action).center())
                self.assertGreater((editor.font().pointSizeF() - before) * direction, 0)
                self.assertTrue(view.isVisible())
                self.assertTrue(zoom.isVisible())
        for key in (None, Qt.Key.Key_Return):
            self.window._zoom_in_action.trigger()
            action = self.window._reset_zoom_action
            zoom.setActiveAction(action)
            if key is None:
                QTest.mouseClick(zoom, Qt.MouseButton.LeftButton, pos=zoom.actionGeometry(action).center())
            else:
                QTest.keyClick(zoom, key)
            self.assertEqual(editor.font().pointSizeF(), initial_size)
            self.assertTrue(zoom.isVisible())
            self.assertTrue(view.isVisible())
        QTest.keyClick(zoom, Qt.Key.Key_Escape)
        self.assertFalse(zoom.isVisible())
        self.assertTrue(view.isVisible())
        QTest.keyClick(view, Qt.Key.Key_Escape)
        self.assertFalse(view.isVisible())

    def test_reset_zoom_restores_initial_size_after_wheel_zoom_and_reanalysis(self):
        self.window.show()
        page = self.open_log("zoom.log")
        view = page.results_view
        results_font, source_font = view.editor.font(), view.source_view.editor.font()
        for active in (False, True):
            view.set_source_active(active)
            wait_source(self.window._document.results_view)
            editor = view.source_view.editor if active else view.editor
            initial = editor.font().pointSizeF()
            point = QPointF(editor.viewport().rect().center())
            wheel = QWheelEvent(point, point, QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton,
                                Qt.KeyboardModifier.ControlModifier, Qt.ScrollPhase.NoScrollPhase, False)
            self.app.sendEvent(editor.viewport(), wheel)
            self.assertGreater(editor.font().pointSizeF(), initial)
            self.assertEqual(view.editor.font().pointSizeF(), view.source_view.editor.font().pointSizeF())

        results_zoom = view.editor.font().pointSizeF()
        finished = QSignalSpy(page.analysis_finished)
        page.analyze()
        wait_until(finished.count)
        self.assertEqual(view.editor.font().pointSizeF(), results_zoom)
        self.window._reset_zoom_action.trigger()
        self.assertEqual(view.source_view.editor.font(), source_font)
        self.assertEqual(view.editor.font(), results_font)
        view.set_source_active(False)
        wait_source(self.window._document.results_view)
        self.assertEqual(view.editor.font(), results_font)

    def test_empty_state_and_file_picker_open_without_analysis(self):
        self.assertEqual(self.window.size().width(), 975)
        self.assertEqual(self.window.size().height(), 1097)
        self.window.show()
        self.app.processEvents()
        self.assertIsNone(self.window._document)
        self.assertEqual(self.window._tabs.count(), 0)
        self.assertTrue(self.window._empty_page.isVisible())
        self.assertEqual(self.window._open_button.text(), "&Open file")
        self.assertIs(self.window._open_button.parentWidget(), self.window._tab_controls)
        self.assertEqual(self.window._empty_heading.text(), "Open or drop log-files")
        self.assertEqual(self.window._empty_subtitle.text(), "Each file opens in its own tab.")
        self.assertFalse(self.window._analyze_button.isVisible())
        self.assertTrue(self.window._empty_tab_label.isVisible())
        self.assertTrue(self.window._empty_version_label.isVisible())
        self.assertEqual(
            f"{self.window._empty_name_label.text()} {self.window._empty_version_label.text()}",
            APP_VERSION,
        )
        self.assertIs(self.window._empty_version_label.parentWidget(), self.window._empty_page)
        self.assertTrue(self.window._empty_logo.isVisible())
        self.assertFalse(self.window._empty_logo.pixmap().isNull())
        self.assertEqual(self.window._empty_logo.width(), 150)
        self.assertEqual(self.window.statusBar().currentMessage(), "")
        self.assertEqual(
            self.window._empty_heading.alignment(),
            Qt.AlignmentFlag.AlignCenter,
        )
        self.assertTrue(self.window._empty_heading.font().bold())
        for width, height in ((1080, 760), (900, 640)):
            self.window.resize(width, height)
            self.app.processEvents()
            center = self.window._empty_heading.mapTo(
                self.window.centralWidget(), self.window._empty_heading.rect().center(),
            )
            expected = self.window.centralWidget().rect().center()
            self.assertLessEqual(abs(center.x() - expected.x()), 1)
            self.assertLessEqual(abs(center.y() - expected.y()), 1)
        self.assertEqual(
            self.window._empty_heading.font().pointSizeF(),
            self.window.font().pointSizeF() + 2,
        )
        self.assertFalse(self.window._analyze_button.isEnabled())
        self.assertEqual(self.window.windowTitle(), "Logreader")
        self.window.analyze_current()  # Safe in the empty state.
        path = self.make_log("empty.log", "")
        with patch("logreader.ui.qt_app.QFileDialog.getOpenFileNames", return_value=([str(path)], "")):
            self.window._open_button.click()
        page = self.window._document
        wait_for_load(page)
        self.assertEqual(self.window._tabs.count(), 1)
        self.assertFalse(self.window._empty_page.isVisible())
        self.assertFalse(self.window._empty_tab_label.isVisible())
        self.assertFalse(self.window._empty_version_label.isVisible())
        self.assertFalse(self.window._empty_logo.isVisible())
        self.assertTrue(self.window._analyze_button.isVisible())
        self.assertIs(self.window._analyze_button.parentWidget(), page.filter_panel._analyze_cell)
        self.assertTrue(self.window._tabs.isVisible())
        self.assertTrue(self.window._analyze_button.isEnabled())
        self.assertEqual(page.session.path, path)
        self.assertEqual(page.session.lines, ())
        self.assertEqual(page.results_view.editor.toPlainText(), "")
        self.assertEqual(page.results_view.editor.placeholderText(), "")
        self.assertIsNone(page.session.analysis)
        self.assertEqual(page.session.phase, AnalysisPhase.IDLE)
        self.assertEqual(page.results_view.editor.toPlainText(), "")

    def test_title_shadow_tracks_resize_and_blends_with_tab_states(self):
        self.open_log("first.log")
        self.open_log("second.log")
        self.window.show()
        self.app.processEvents()
        central = self.window.centralWidget()
        shadow = self.window._title_bar_shadow
        tabs = self.window._tabs

        for width in (975, 1100):
            self.window.resize(width, 720)
            self.app.processEvents()
            self.assertEqual(shadow.width(), central.width())
            self.assertEqual(shadow.pos(), QPoint(0, 0))

        sample = QPoint(tabs.tabRect(0).center().x(), 2)
        central_sample = tabs.mapTo(central, sample)
        self.assertIs(central.childAt(central_sample), tabs)

        colors = []
        for hovered in (False, True):
            if hovered:
                QTest.mouseMove(tabs, sample)
            else:
                QTest.mouseMove(tabs, tabs.tabRect(1).center())
            self.app.processEvents()
            shaded = central.grab().toImage()
            shadow.hide()
            plain = central.grab().toImage()
            shadow.show()
            actual = shaded.pixelColor(central_sample)
            original = plain.pixelColor(central_sample)
            colors.append(actual)
            for channel in ("red", "green", "blue"):
                self.assertLess(getattr(actual, channel)(), getattr(original, channel)())
            below = QPoint(central_sample.x(), shadow.height() + 2)
            self.assertEqual(shaded.pixelColor(below), plain.pixelColor(below))
        self.assertNotEqual(colors[0], colors[1])
        QTest.mouseClick(tabs, Qt.MouseButton.LeftButton, pos=sample)
        self.assertEqual(tabs.currentIndex(), 0)

    def test_results_loaded_fades_once_without_affecting_other_tabs_or_scan_counts(self):
        window = self.window
        other = self.open_log("other.log")
        other.show_performance = True
        other.analyze()
        wait_until(lambda: not other.session.is_busy)
        timings = window._loading_status.text()
        self.assertIn("Rendering:", timings)

        page = self.open_log("current.log", "ERROR: first\nERROR: second\n")
        page.analyze()
        wait_until(lambda: not page.session.is_busy)
        view = page.results_view
        label = window._loading_status
        fade = view.loading_fade
        fade.setCurrentTime(2000)
        self.assertEqual(label.text(), "Results loaded")
        self.assertEqual(label.graphicsEffect().opacity(), 1.0)
        fade.setCurrentTime(2150)
        self.assertAlmostEqual(label.graphicsEffect().opacity(), .5)
        window._select_document(other)
        self.assertEqual(label.graphicsEffect().opacity(), 1.0)
        fade.setCurrentTime(2300)
        self.assertEqual(label.text(), timings)
        window._select_document(page)
        self.assertEqual(label.text(), "")
        view.set_source_active(True)
        view.set_source_active(False)
        self.app.processEvents()
        self.assertEqual(label.text(), "")
        self.assertEqual(window.statusBar().currentMessage(), "All 2 lines scanned - UTF-8")

    def test_performance_option_applies_to_each_document(self):
        self.window.close()
        self.window = LogreaderWindow(show_performance=True)
        self.addCleanup(retire_window, self.window)
        self.window.show()
        for name in ("first.log", "second.log"):
            page = self.open_log(name)
            done = QSignalSpy(page.analysis_finished)
            page.analyze()
            wait_until(done.count)
            output = page.results_view.editor.toPlainText()
            self.assertIn("Analysis:", page.results_view.loading_status)
            self.assertIn("Rendering:", page.results_view.loading_status)
            self.assertEqual(page.results_view.loading_fade.state(), page.results_view.loading_fade.State.Stopped)
            self.assertIn("ERROR: example", output)

    def test_performance_cli_flag_preserves_qt_options(self):
        from logreader.ui.qt_app import main

        for flags, enabled in (([], False), (["-p"], True), (["--performance"], True)):
            with (
                self.subTest(flags=flags),
                patch("logreader.ui.qt_app.QApplication") as app,
                patch("logreader.ui.qt_app.LogreaderWindow") as window,
                patch("logreader.ui.qt_app.QThreadPool"),
                patch("logreader.ui.qt_app.set_windows_app_id") as set_app_id,
            ):
                app.return_value.exec.return_value = 0
                self.assertEqual(main(["logreader", *flags, "-platform", "offscreen"]), 0)
                window.assert_called_once_with(show_performance=enabled)
                app.assert_called_once_with(["logreader", "-platform", "offscreen"])
                set_app_id.assert_called_once_with()
                self.assertFalse(app.return_value.setWindowIcon.call_args.args[0].isNull())

    def test_normalized_duplicate_selects_existing_page_without_reloading(self):
        first = self.open_log("first.log")
        self.open_log("second.log")
        variants = [
            first.session.path,
            self.root / "subdir" / ".." / "first.log",
            Path(os.path.relpath(first.session.path)),
        ]
        if os.name == "nt":
            variants.append(Path(str(first.session.path).upper()))
        with patch("logreader.workers.load_worker.load_log", side_effect=AssertionError("Duplicate reread")):
            for path in variants:
                self.assertTrue(self.window.load_file(path))
                self.assertIs(self.window._document, first)
                self.assertEqual(self.window._tabs.count(), 2)

    def test_identical_filenames_have_distinct_labels_and_full_path_tooltips(self):
        first = self.open_log("one/shared/server.log")
        self.assertEqual(self.window._tabs.tabText(0), "server.log")
        second = self.open_log("two/shared/server.log")
        self.assertIs(self.window._document, second)
        self.assertNotEqual(self.window._tabs.tabText(0), self.window._tabs.tabText(1))
        for index, page in enumerate((first, second)):
            self.assertIn("server.log", self.window._tabs.tabText(index))
            self.assertEqual(self.window._tabs.tabToolTip(index), str(page.session.path))

    def test_window_activation_detects_appends_and_rotations_with_unchanged_timestamps(self):
        self.window.show()
        appended = self.open_log("one/server.log", "old")
        rotated = self.open_log("two/server.log", "old")
        active = self.open_log("unchanged.log")
        for page in (appended, rotated):
            path = page.session.path
            before = path.stat()
            if page is appended:
                with path.open("ab") as stream:
                    stream.write(b" data")
            else:
                self.make_log("replacement.log", "new").replace(path)
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))

        tabs = self.window._tabs
        self.app.sendEvent(self.window, QEvent(QEvent.Type.WindowActivate))
        wait_until(lambda: all("File changed on disk" in tabs.tabToolTip(i) for i in (0, 1)))
        self.assertIs(self.window._document, active)
        self.assertEqual(tabs.tabToolTip(2), str(active.session.path))
        tip = hover_tip(tabs, tabs.tabRect(1).center())
        self.assertIn(str(rotated.session.path.parent), tip.accessibleName())
        self.assertIn("Reload (F5)", tip.accessibleName())
        QTest.mouseMove(tabs, tabs.tabRect(2).center())
        self.assertFalse(tip.isVisible())
        self.assertNotIn("Reload", hover_tip(tabs, tabs.tabRect(2).center()).accessibleName())
        self.window.close_tab(0)
        self.assertEqual(tabs.tabText(0), "server.log")
        self.assertIn("File changed on disk", tabs.tabToolTip(0))
        self.assertEqual(rotated.session.lines, ("old",))

    def test_slow_file_check_does_not_overlap_or_mark_a_new_snapshot(self):
        page = self.open_log("server.log")
        with patch.object(QThreadPool, "start") as start:
            self.window._check_open_files()
            self.window._check_open_files()
            start.assert_called_once()
        check = start.call_args.args[0]
        page.reload_file()
        wait_for_load(page)
        page.session.path.unlink()
        check.run()
        self.assertEqual(self.window._tabs.tabToolTip(0), str(page.session.path))

    def test_tabs_differing_at_separators_keep_filename_prefix_and_distinct_endings(self):
        self.window.show()
        stem = "load_dbcore_fsc_loop_job_2026.09.04_08.22.04"
        self.open_log(stem + ".log")
        self.open_log(stem + "-results - Copy.txt")

        for index, ending in enumerate(("04.log", "04-results - Copy.txt")):
            text = self.displayed_tab_text(index)
            self.assertTrue(text.startswith("load_dbcore_fsc"), text)
            self.assertTrue(text.endswith(ending), text)

    def test_crowded_tabs_keep_distinguishing_folders_and_filename_parts(self):
        self.window.resize(820, 560)
        self.window.show()
        tabs = self.window._tabs
        cases = [
            ("node-0/2026-12-18-webservices-1.log", "node-0"),
            ("node-1/2026-12-18-webservices-1.log", "node-1"),
            ("2026-12-18-webservices-api.log", "api"),
            ("2026-12-18-webservices-auth.log", "auth"),
            ("2026-12-18-webservices-worker.log", "worker"),
            ("application-service-a&b-events.log", "a&b"),
            ("application-service-a&c-events.log", "a&c"),
        ]
        for name, _ in cases:
            self.open_log(name)

        for index, (_, part) in enumerate(cases):
            text = self.displayed_tab_text(index)
            self.assertIn(part, text.replace("&&", "&"))
            self.assertTrue(QKeySequence.mnemonic(text).isEmpty())

        # A second pair from the same folders needs both the file and folder identifiers.
        for node in (0, 1):
            self.open_log(f"node-{node}/2026-12-18-webservices-10.log")
        labels = [self.displayed_tab_text(i) for i in (0, 1, 7, 8)]
        self.assertEqual(len(set(labels)), 4, labels)

        while tabs.count() > 3:
            self.window.close_tab(tabs.count() - 1)
        self.window.resize(1100, 560)
        self.app.processEvents()
        self.assertEqual(self.displayed_tab_text(2), cases[2][0])

    def test_tab_arrows_scroll_whole_tabs_without_changing_the_active_file(self):
        self.window.resize(975, 560)
        self.window.show()
        tabs = self.window._tabs
        strip = self.window._tab_strip
        for name in ["logon", *(f"service-{i}.log" for i in range(11))]:
            self.open_log(name)
        active = self.window._document

        def visible_tabs():
            area = tabs.visibleRegion().boundingRect()
            visible = [i for i in range(tabs.count()) if area.intersects(tabs.tabRect(i))]
            for i in visible:
                self.assertTrue(area.contains(tabs.tabRect(i)))
            for arrow in (strip.left, strip.right):
                self.assertIs(strip.childAt(arrow.geometry().center()), arrow)
            return visible

        end = visible_tabs()
        self.assertEqual(end[-1], tabs.count() - 1)
        self.assertFalse(strip.right.isEnabled())
        for first in reversed(range(end[0])):
            QTest.mouseClick(strip.left, Qt.MouseButton.LeftButton)
            self.assertEqual(visible_tabs()[0], first)
        self.assertFalse(strip.left.isEnabled())
        QTest.mouseClick(strip.right, Qt.MouseButton.LeftButton)
        self.assertEqual(visible_tabs()[0], 1)
        self.assertIs(self.window._document, active)
        self.window.resize(1400, 560)
        self.app.processEvents()
        self.assertFalse(strip.left.isVisible() or strip.right.isVisible())
        self.assertTrue(tabs.visibleRegion().contains(tabs.tabRect(0)))

    def test_long_selected_tab_keeps_close_control_visible_with_overflow(self):
        self.window.resize(820, 560)
        self.window.show()
        self.open_log("ordinary.log")
        page = self.open_log("long_" + "a" * 180 + ".log")
        path = page.session.path
        self.app.processEvents()
        self.assertLessEqual(self.window._tabs.tabRect(1).width(), 280)
        self.assertGreater(self.window._tabs.tabRect(0).width(),
                           self.window._tabs.fontMetrics().horizontalAdvance("ordinary.log") + 20)
        for index in range(11):
            self.open_log(f"document-{index}.log")
        index = self.window._pages.indexOf(page)
        for selected in (0, index, 5, index):
            self.window._tabs.setCurrentIndex(selected)
            self.app.processEvents()
            button = self.window._tabs.tabButton(selected, QTabBar.ButtonPosition.RightSide)
            self.assertTrue(self.window._tabs.visibleRegion().boundingRect().contains(button.geometry()))
            self.assertIs(self.window._tabs.childAt(button.geometry().center()), button)
        self.assertEqual(self.window._tabs.tabToolTip(index), str(path))
        button.click()
        self.assertEqual(self.window._tabs.count(), 12)
        self.assertNotIn(str(path), [self.window._tabs.tabToolTip(i) for i in range(12)])

    def test_ampersands_in_filenames_and_duplicate_parent_labels_are_literal(self):
        pages = [self.open_log(f"{parent}/error&warning.log") for parent in ("one&two", "three&four")]
        for index, page in enumerate(pages):
            label = self.window._tabs.tabText(index)
            self.assertTrue(QKeySequence.mnemonic(label).isEmpty())
            self.assertIn(page.session.path.name, label.replace("&&", "&"))
            self.assertIn(page.session.path.parent.name, label.replace("&&", "&"))
            self.assertEqual(self.window._tabs.tabToolTip(index), str(page.session.path))

    def test_switching_preserves_filters_drafts_and_results_interaction(self):
        first = self.open_log(
            "first.log", "".join(f"ERROR: first {i} {'x' * 200}\n" for i in range(300))
        )
        self.window.show()
        self.app.processEvents()
        first.filter_panel._tabs.setCurrentIndex(2)
        first.findChild(QSpinBox, "contextSpin").setValue(1)
        first.findChild(QCheckBox, "combinedViewCheck").setChecked(False)
        first.findChild(QLineEdit, "customPattern").setText("noise")
        first.findChild(QPushButton, "customPatternAddButton").click()
        # Exercise the per-item match-case and exclusion flags as well.
        trigger_pattern_action(first.filter_panel._custom_pattern_list, 0, "Case sensitive")
        trigger_pattern_action(first.filter_panel._custom_pattern_list, 0, "Exclude")
        first.findChild(QLineEdit, "regexPattern").setText("ignored.*")
        first.findChild(QPushButton, "regexPatternAddButton").click()
        trigger_pattern_action(first.filter_panel._regex_pattern_list, 0, "Exclude")
        first.findChild(QLineEdit, "customPattern").setText("unfinished text")
        first.findChild(QLineEdit, "regexPattern").setText("unfinished [")
        before_config = first.build_config()
        done = QSignalSpy(first.analysis_finished)
        self.window.analyze_current()
        wait_until(done.count)
        view = first.results_view
        view.findChild(QLineEdit, "resultsSearch").setText("first")
        view.search_results()
        wait_for_search(self.window)
        view.find_next()
        wait_source(self.window._document.results_view)
        wait_for_search(self.window)
        editor = view.editor
        cursor = editor.textCursor()
        cursor.setPosition(100)
        cursor.setPosition(125, QTextCursor.MoveMode.KeepAnchor)
        editor.setTextCursor(cursor)
        editor.verticalScrollBar().setValue(40)
        before_output = editor.toPlainText()
        before_selection = (cursor.position(), cursor.anchor())
        before_scroll = editor.verticalScrollBar().value()
        editor.horizontalScrollBar().setValue(30)
        before_horizontal = editor.horizontalScrollBar().value()
        before_match = view._current_search_match
        before_matches = view._search_matches
        self.assertGreater(before_scroll, 0)
        self.assertGreater(before_horizontal, 0)
        self.assertGreater(len(before_matches), 100)
        self.assertEqual(before_config.custom_pattern_match_case, (True,))
        self.assertEqual(before_config.custom_pattern_exclude, (True,))
        self.assertEqual(before_config.regex_pattern_exclude, (True,))

        second = self.open_log("second.log")
        self.assertEqual(second.build_config(), LogreaderConfig())
        self.assertEqual(second.filter_panel._tabs.currentIndex(), 0)
        self.assertEqual(second.findChild(QLineEdit, "customPattern").text(), "")
        self.assertEqual(second.findChild(QLineEdit, "regexPattern").text(), "")
        self.assertEqual(second.findChild(QLineEdit, "resultsSearch").text(), "")
        second.findChild(QCheckBox, "lineWrapCheck").setChecked(True)
        second.filter_panel._options_tab.click()
        second.findChild(QSpinBox, "contextSpin").setValue(8)
        self.window._select_document(first)
        self.app.processEvents()
        self.assertEqual(first.build_config(), before_config)
        self.assertEqual(first.filter_panel._tabs.currentIndex(), 2)
        self.assertEqual(first.findChild(QLineEdit, "customPattern").text(), "unfinished text")
        self.assertEqual(first.findChild(QLineEdit, "regexPattern").text(), "unfinished [")
        self.assertEqual(editor.toPlainText(), before_output)
        self.assertEqual((editor.textCursor().position(), editor.textCursor().anchor()), before_selection)
        self.assertEqual(editor.verticalScrollBar().value(), before_scroll)
        self.assertEqual(editor.horizontalScrollBar().value(), before_horizontal)
        self.assertEqual(view._current_search_match, before_match)
        self.assertIs(view._search_matches, before_matches)
        self.assertEqual(view.findChild(QLineEdit, "resultsSearch").text(), "first")
        self.assertFalse(first.findChild(QCheckBox, "lineWrapCheck").isChecked())
        self.window._select_document(second)
        self.assertTrue(second.findChild(QCheckBox, "lineWrapCheck").isChecked())
        self.assertEqual(second.build_config().context, 8)
        self.assertEqual(second.filter_panel._pages.currentIndex(), 3)
        self.assertTrue(second.filter_panel._options_tab.isChecked())
        self.assertIs(self.window._analyze_button.parentWidget(), second.filter_panel._analyze_cell)

    def test_failed_open_keeps_error_in_its_tab_and_preserves_other_documents(self):
        first = self.open_log("first.log")
        with patch("logreader.ui.qt_app.show_warning") as error:
            self.assertTrue(self.window.load_file(self.root / "missing.log"))
            failed = self.window._document
            wait_for_load(failed)
            error.assert_not_called()
        self.assertEqual(self.window._tabs.count(), 2)
        self.assertIs(self.window._document, failed)
        self.assertFalse(failed.session.has_document)
        self.assertIn("Could not load missing.log", failed.status_message)
        self.assertTrue(self.window._analyze_button.isEnabled())
        self.window._select_document(first)
        self.assertTrue(self.window._analyze_button.isEnabled())
        self.assertEqual(self.window.statusBar().currentMessage(), first.status_message)

    def test_background_completion_and_switching_keep_correct_owner_and_status(self):
        first = self.open_log("first.log", "ERROR: first\n")
        workers = []
        with capture_analysis(workers):
            self.window.analyze_current()
            second = self.open_log("second.log", "ERROR: second\n")
            self.window.analyze_current()
        self.assertEqual(workers[0].request_id, workers[1].request_id)
        done = QSignalSpy(second.analysis_finished)
        workers[1].run()
        wait_until(done.count)
        status = self.window.statusBar().currentMessage()
        first_done = QSignalSpy(first.analysis_finished)
        workers[0].run()
        self.assertIsNone(first.results_view._renderer)
        self.assertEqual(first_done.count(), 0)
        self.assertIs(self.window._document, second)
        self.assertEqual(self.window.statusBar().currentMessage(), status)
        self.assertIn("ERROR: second", second.results_view.editor.toPlainText())
        self.window._select_document(first)
        wait_until(first_done.count)
        self.assertIn("ERROR: first", first.results_view.editor.toPlainText())
        self.assertEqual(self.window.statusBar().currentMessage(), first.status_message)
        self.assertEqual(self.window.windowTitle(), "Logreader")
        self.assertEqual(self.app.applicationDisplayName(), self.window.windowTitle())
        first.results_view.set_maximized(True)
        self.window._select_document(second)
        self.assertFalse(second.results_view.is_maximized)
        self.assertFalse(second.controls_container.isHidden())
        self.window._select_document(first)
        self.assertTrue(first.results_view.is_maximized)
        self.assertTrue(first.controls_container.isHidden())
        self.assertFalse(self.window._tabs.isHidden())

    def test_ctrl_f_selects_the_active_views_search_text_without_submitting(self):
        self.window.show()
        self.window.activateWindow()
        self.open_log("first.log")
        page = self.open_log("second.log")
        view = page.results_view
        page.filter_panel._tabs.setCurrentIndex(2)
        for source_active, query in ((False, "ERROR"), (True, "example")):
            with self.subTest(source=source_active):
                view.set_source_active(source_active)
                view._search_input.setText(query)
                page.filter_panel._custom_pattern.setFocus()
                QTest.keyClick(self.window.windowHandle(), Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
                self.assertTrue(view._search_input.hasFocus())
                self.assertEqual(view._search_input.selectedText(), query)
                self.assertIsNone(view.source_view.searched_query if source_active else view._searched_query)

    def test_keyboard_navigation_wraps_from_controls_and_maximized_results(self):
        self.window.show()
        self.window.activateWindow()
        self.app.processEvents()
        QTest.keyClick(self.window, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
        self.assertIsNone(self.window._document)
        first = self.open_log("first.log")
        QTest.keyClick(self.window, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
        self.assertIs(self.window._document, first)
        second = self.open_log("second.log")
        third = self.open_log("third.log")
        for target in (
            third.findChild(QLineEdit, "customPattern"),
            third.findChild(QLineEdit, "resultsSearch"),
            third.findChild(QSpinBox, "contextSpin"),
            third.results_view.editor,
            self.window._open_button,
            self.window._tabs,
        ):
            with self.subTest(target=target.objectName()):
                self.window._select_document(third)
                if target is third.filter_panel._custom_pattern:
                    third.filter_panel._tabs.setCurrentIndex(2)
                target.setFocus()
                self.app.processEvents()
                QTest.keyClick(target, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
                self.assertIs(self.window._document, first)
                QTest.keyClick(self.app.focusWidget(), Qt.Key.Key_Tab,
                               Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
                self.assertIs(self.window._document, third)
        third.results_view.set_maximized(True)
        third.results_view.editor.setFocus()
        QTest.keyClick(third.results_view.editor, Qt.Key.Key_Backtab,
                       Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        self.assertIs(self.window._document, second)
        self.window._select_document(third)
        self.assertTrue(third.results_view.is_maximized)
        self.assertTrue(self.window._tabs.isVisible())
        self.assertTrue(self.window._open_button.isVisible())

    def test_completion_preserves_focus_after_user_moves_to_filter_input(self):
        page = self.open_log("first.log")
        self.window.show()
        self.window.activateWindow()
        self.app.processEvents()
        workers = []
        with capture_analysis(workers):
            self.window.analyze_current()
        draft = page.findChild(QLineEdit, "customPattern")
        draft.setText("continue editing")
        draft.selectAll()
        draft.setFocus()
        done = QSignalSpy(page.analysis_finished)
        workers[0].run()
        wait_until(done.count)
        self.assertIs(self.app.focusWidget(), draft)
        self.assertEqual(draft.selectedText(), "continue editing")

    def test_switching_during_analysis_and_rendering_restores_busy_state(self):
        first = self.open_log("first.log", "ERROR: first\n" * 100)
        self.window.show()
        self.window.activateWindow()
        self.app.processEvents()
        workers = []
        with capture_analysis(workers):
            self.window.analyze_current()
            first._show_analysis_busy()
            second = self.open_log("second.log")
        self.assertTrue(self.window._analyze_button.isEnabled())
        self.assertNotEqual(self.window.cursor().shape(), Qt.CursorShape.WaitCursor)
        self.window._select_document(first)
        self.assertFalse(self.window._analyze_button.isEnabled())
        self.assertEqual(self.window.cursor().shape(), Qt.CursorShape.WaitCursor)
        self.assertEqual(self.window.statusBar().currentMessage(), "")
        self.window._select_document(second)
        draft = second.findChild(QLineEdit, "customPattern")
        draft.setText("second draft")
        draft.selectAll()
        draft.setFocus()
        status = self.window.statusBar().currentMessage()
        done = QSignalSpy(first.analysis_finished)
        with patch.object(first.results_view, "focus_editor", wraps=first.results_view.focus_editor) as focus:
            workers[0].run()
            self.assertEqual(first.session.phase, AnalysisPhase.RENDERING)
            self.assertIsNone(first.results_view._renderer)
            self.assertIs(self.app.focusWidget(), draft)
            self.assertEqual(draft.selectedText(), "second draft")
            self.assertEqual(self.window.statusBar().currentMessage(), status)
            self.window._select_document(first)
            renderer = first.results_view._renderer
            self.assertIsNotNone(renderer)
            first._show_analysis_busy()
            self.assertEqual(self.window.statusBar().currentMessage(), "")
            self.assertFalse(self.window._analyze_button.isEnabled())
            self.assertEqual(self.window.cursor().shape(), Qt.CursorShape.ArrowCursor)
            self.assertEqual(first.results_view.editor.viewport().cursor().shape(), Qt.CursorShape.IBeamCursor)
            self.window._select_document(second)
            draft.setFocus()
            partial = first.results_view.editor.toPlainText()
            QTest.qWait(20)
            self.assertFalse(first.results_view.loader.timer.isActive())
            self.assertEqual(first.results_view.editor.toPlainText(), partial)
            self.assertEqual(done.count(), 0)
            self.assertIs(self.app.focusWidget(), draft)
            self.assertEqual(self.window.statusBar().currentMessage(), status)
            self.assertTrue(self.window._analyze_button.isEnabled())
            self.assertNotEqual(self.window.cursor().shape(), Qt.CursorShape.WaitCursor)
            self.window._select_document(first)
            wait_until(done.count)
            focus.assert_not_called()
        self.assertTrue(self.window._analyze_button.isEnabled())
        self.assertEqual(self.window._analyze_button.text(), "&Analyze")
        self.assertFalse(first.busy_visible)

    def test_background_worker_and_renderer_failures_retain_details_in_owner(self):
        for phase in ("analysis", "rendering"):
            with self.subTest(phase=phase):
                first = self.open_log(f"{phase}-first.log")
                workers = []
                with capture_analysis(workers):
                    self.window.analyze_current()
                    second = self.open_log(f"{phase}-second.log")
                    self.window.analyze_current()
                self.assertEqual(workers[0].request_id, workers[1].request_id)
                status = self.window.statusBar().currentMessage()
                message = f"{phase} failed for first"
                with patch("logreader.ui.qt_app.show_warning") as warning:
                    if phase == "analysis":
                        with patch("logreader.workers.analysis_worker.analyze_lines", side_effect=RuntimeError(message)):
                            workers[0].run()
                    else:
                        workers[0].run()
                        self.window._select_document(first)
                        renderer = first.results_view._renderer
                        self.window._select_document(second)
                        # A failure already dispatched before a switch still
                        # belongs to this renderer, even after it is paused.
                        renderer.signals.failed.emit(renderer.request_id, message)
                    warning.assert_not_called()
                    self.assertEqual(self.window.statusBar().currentMessage(), status)
                    self.assertEqual(second.session.phase, AnalysisPhase.ANALYZING)
                    self.assertFalse(self.window._analyze_button.isEnabled())
                    self.window._select_document(first)
                    self.assertIn(message, self.window.statusBar().currentMessage())
                    self.assertEqual(first.session.phase, AnalysisPhase.IDLE)
                    self.assertTrue(self.window._analyze_button.isEnabled())
                    warning.assert_not_called()
                    # An active-tab failure still displays its own dialog.
                    self.window._select_document(second)
                    workers[1].signals.failed.emit(workers[1].request_id, "second failure")
                    warning.assert_called_once()
                    self.assertEqual(warning.call_args.args, (self.window, "Analysis failed", "second failure"))
                    self.assertEqual(warning.call_args.kwargs["subject"], second.session.path.name)
                    self.assertEqual(self.window.statusBar().currentMessage(), "")

    def test_open_dialog_uses_active_directory_even_with_maximized_results(self):
        first = self.open_log("first/server.log")
        self.open_log("second/server.log")
        self.window._select_document(first)
        first.results_view.set_maximized(True)
        with patch("logreader.ui.qt_app.QFileDialog.getOpenFileNames", return_value=([], "")) as dialog:
            self.window._open_button.click()
        self.assertEqual(dialog.call_args.args[2], str(first.session.path.parent))
        self.assertIs(self.window._document, first)
        self.assertTrue(first.results_view.is_maximized)
