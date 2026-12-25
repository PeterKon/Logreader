"""Profile menu actions and the save-name dialog."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from math import ceil

from PySide6.QtCore import (
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QRectF,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QContextMenuEvent,
    QDesktopServices,
    QFont,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMenu,
    QVBoxLayout,
    QWidget,
)

from ..builtin_profiles import BUILTIN_PROFILES
from ..filter_snapshot import FilterSnapshot
from ..profiles import (
    InvalidProfileRegex,
    Profile,
    ProfileChanged,
    ProfileError,
    ProfileNameInUse,
    ProfileStore,
    ProfileUnavailable,
)
from .dialog_icons import OVERWRITE_PATH, REGEX_PATH
from .dialog_messages import (
    access_denied,
    pattern_counts,
    regex_advice,
    settings_rows,
    with_reason,
)
from .dialog_widgets import divider, file_line, label
from .dialogs import ConfirmationDialog, NameDialog, show_warning
from .document_page import DocumentPage
from .menu_icons import (
    DELETE_PATH,
    FOLDER_PATH,
    MENU_ICON_COLOR,
    MENU_ICON_STROKE,
    NAME_TAG_PATH,
    PROFILE_PATH,
    SAVE_PATH,
    menu_icon,
)
from .profile_errors import ProfileLoadDialog
from .theme import THEME_COLORS, paint_selection_bar
from .title_bar import TITLE_MENU_WIDTH, TitleMenu
from .widgets.menu_style import add_menu_heading
from .widgets.row_menu_button import RowMenuButton

_PRESET_IDS = frozenset(profile.profile_id for profile in BUILTIN_PROFILES)
_MODIFIED_SUFFIX = " (modified)"
_MAX_SAVED_HEADING_WIDTH = 300
_HEADING_PADDING = 34  # Margins, gap and a short divider.


class _ProfileMenuSymbols(QWidget):
    def __init__(self, menu: QMenu) -> None:
        super().__init__(menu)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        menu.installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() in (QEvent.Type.Show, QEvent.Type.Resize, QEvent.Type.LayoutRequest,
                            QEvent.Type.ActionAdded, QEvent.Type.ActionRemoved, QEvent.Type.ActionChanged):
            self.setGeometry(watched.rect())
            self.update()
        return False

    def paintEvent(self, event) -> None:  # noqa: N802
        menu = self.parentWidget()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for action in menu.actions():
            symbol = action.property("profileSymbol")
            if not symbol or not action.isVisible():
                continue
            bounds = menu.actionGeometry(action)
            if symbol == "edge":
                if action.isChecked():
                    paint_selection_bar(painter, bounds)
                continue
            painter.save()
            if action.isChecked():
                color = THEME_COLORS["ui_accent"]
            else:
                color = MENU_ICON_COLOR if action.isEnabled() else THEME_COLORS["ui_disabled_text"]
            painter.setPen(QPen(QColor(color), MENU_ICON_STROKE, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.translate(bounds.left() + 7, bounds.center().y() - 6)
            _paint_profile_symbol(painter, symbol)
            painter.restore()


def _paint_profile_symbol(painter: QPainter, symbol: str) -> None:
    def stroke(*points) -> None:
        path = QPainterPath(QPointF(*points[0]))
        for point in points[1:]:
            path.lineTo(QPointF(*point))
        painter.drawPath(path)

    if symbol == "save":
        painter.drawPath(SAVE_PATH)
    elif symbol == "profile":
        painter.drawPath(PROFILE_PATH)
    elif symbol == "presets":
        stroke((1, 2.5), (7, 2.5))
        stroke((10, 2.5), (13, 2.5))
        painter.drawEllipse(QPointF(8.5, 2.5), 1.5, 1.5)
        stroke((1, 6), (7, 9), (13, 6))
        stroke((1, 9.5), (7, 12.5), (13, 9.5))
    elif symbol == "folder":
        painter.drawPath(FOLDER_PATH)
    elif symbol == "overwrite":
        painter.drawArc(QRectF(1.5, 1.5, 11, 11), 30 * 16, 150 * 16)
        painter.drawArc(QRectF(1.5, 1.5, 11, 11), 210 * 16, 150 * 16)
        stroke((9, 4.5), (12.5, 4.5), (12.5, 1))
        stroke((5, 9.5), (1.5, 9.5), (1.5, 13))
    elif symbol == "rename":
        path = QPainterPath(QPointF(2, 9.5))
        path.lineTo(1.5, 12.5)
        path.lineTo(4.5, 12)
        path.lineTo(12.2, 4.3)
        path.quadTo(13, 3.5, 12.2, 2.7)
        path.lineTo(11.3, 1.9)
        path.quadTo(10.4, 1, 9.5, 1.9)
        path.closeSubpath()
        painter.drawPath(path)
        stroke((8.5, 3), (11, 5.5))
    elif symbol == "delete":
        painter.drawPath(DELETE_PATH)


class _ProfileSubmenu(TitleMenu):
    def event(self, event: QEvent) -> bool:
        action = None
        if event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            action = self.actionAt(event.position().toPoint())
        elif event.type() == QEvent.Type.KeyPress and event.key() in (
            Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space,
        ):
            action = self.activeAction()

        if action is not None and action.isEnabled() and action.isCheckable():
            action.trigger()
            event.accept()
            return True
        return super().event(event)


class _ProfileRowOptions(QObject):
    requested = Signal(object, QPoint)

    def __init__(self, menu: QMenu) -> None:
        super().__init__(menu)
        self.menu = menu
        self.actions = []
        self._action = None
        self._context_target = False
        self.button = RowMenuButton(menu, hover_color=THEME_COLORS['ui_button_hover_on_selected'])
        dots = QPainterPath()
        for x in (2, 7, 12):
            dots.addEllipse(QPointF(x, 7), 0.6, 0.6)
        self.button.setText("")
        self.button.setIcon(menu_icon(dots, stroke_width=1.2))
        self.button.setFixedWidth(38)
        self.button.setObjectName("profileMenuButton")
        self.button.clicked.connect(self._request_from_button)
        self.button.installEventFilter(self)
        self.outline = QWidget(menu)
        self.outline.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.outline.setStyleSheet(f"background: transparent; border: 1px solid {THEME_COLORS['ui_accent']};")
        self.outline.hide()
        self._layout_timer = QTimer(self)
        self._layout_timer.setSingleShot(True)
        self._layout_timer.timeout.connect(self._refresh)
        menu.installEventFilter(self)
        menu.hovered.connect(self.show_for)

    def set_actions(self, actions) -> None:
        if actions is self.actions:
            return
        self.show_for(None)
        self.actions = actions

    def show_for(self, action) -> None:
        if not self._context_target:
            self._action = action if action in self.actions else None
        self._refresh()

    def _refresh(self) -> None:
        action = self._action
        visible = self.menu.isVisible() and action in self.actions and action is not None
        self.button.setVisible(visible and not self._context_target)
        self.outline.setVisible(visible and self._context_target)
        if not visible:
            return
        bounds = self.menu.actionGeometry(action)
        self.button.setGeometry(bounds.right() + 1 - self.button.width(), bounds.top(),
                                self.button.width(), bounds.height())
        self.button.setAccessibleName(f"Options for {action.property('profileName')}")
        self.outline.setGeometry(bounds)
        self.outline.raise_()
        self.button.raise_()

    def set_context_target(self, active: bool) -> None:
        self._context_target = active
        self._refresh()

    def _request_from_button(self) -> None:
        if self._action in self.actions:
            self.requested.emit(self._action, self.button.mapToGlobal(self.button.rect().bottomLeft()))

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        kind = event.type()
        if kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease) and (
            event.button() == Qt.MouseButton.RightButton
        ):
            if kind == QEvent.Type.MouseButtonRelease:
                action = self._action if watched is self.button else watched.actionAt(event.position().toPoint())
                if action in self.actions:
                    self.show_for(action)
                    self.requested.emit(action, event.globalPosition().toPoint())
            return True
        if kind == QEvent.Type.ContextMenu:
            # Mouse releases above also work on platforms that do not synthesize
            # context-menu events. Consume the subsequent native event once.
            if watched in (self.menu, self.button) and event.reason() == QContextMenuEvent.Reason.Keyboard:
                self.show_for(self.menu.activeAction())
                self._request_from_button()
            return True
        if watched is not self.menu:
            return False
        if kind == QEvent.Type.KeyPress and (
            event.key() in (Qt.Key.Key_Menu, Qt.Key.Key_Right)
            or (event.key() == Qt.Key.Key_F10 and event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        ) and self.menu.activeAction() in self.actions:
            self.show_for(self.menu.activeAction())
            self._request_from_button()
            return True
        if kind == QEvent.Type.MouseMove:
            self.show_for(self.menu.actionAt(event.position().toPoint()))
        elif kind in (QEvent.Type.Show, QEvent.Type.Resize, QEvent.Type.LayoutRequest, QEvent.Type.ActionChanged):
            self._layout_timer.start(0)
        elif kind == QEvent.Type.Hide:
            self._layout_timer.stop()
            self._action = None
            self.button.hide()
            self.outline.hide()
        return False


class ProfileNameDialog(NameDialog):
    def __init__(
        self, parent: QWidget, save: Callable[[str], None], *, initial_name: str = "",
        snapshot: FilterSnapshot | None = None, filename: str = "",
    ) -> None:
        super().__init__(parent, "Rename profile" if initial_name else "Save as new profile",
                         "profile", save, initial_name=initial_name, icon=NAME_TAG_PATH if initial_name else PROFILE_PATH)
        if initial_name:
            self.buttons.button(QDialogButtonBox.StandardButton.Save).setText("Rename")
        elif snapshot is not None:
            self.body_layout.addWidget(divider())
            summary = QVBoxLayout()
            summary.setSpacing(7)
            header = QHBoxLayout()
            header.addWidget(label("Patterns and options", "heading"))
            header.addLayout(file_line(filename, right=True), 1)
            summary.addLayout(header)
            summary.addWidget(label(pattern_counts(snapshot), "secondary", wrap=True))
            self.body_layout.addLayout(summary)

    def show_error(self, error):
        if isinstance(error, ProfileNameInUse):
            self.feedback.set_message("This name is in use. Choose another profile name.")
        elif isinstance(error, (ProfileChanged, ProfileUnavailable)):
            message = ("This profile changed on disk. Reopen Profiles to review the changes before renaming it."
                       if isinstance(error, ProfileChanged) else str(error))
            self.feedback.set_message(message, invalid=False)
            self.name_input.setReadOnly(True)
            button = QDialogButtonBox.StandardButton
            self.set_buttons(button.Close, default=button.Close, primary=button.NoButton)
            self.buttons.button(button.Close).setFocus()
        elif access_denied(error):
            self.feedback.set_message("Access denied. Check that you can save in the profiles folder.",
                                      invalid=False)
        else:
            self.feedback.set_message(str(error), invalid=str(error).startswith("Profile name"))


class ProfileDeletionDialog(ConfirmationDialog):
    def __init__(self, parent: QWidget, name: str) -> None:
        super().__init__(parent, "Delete profile", "Delete", icon=DELETE_PATH, target=name, target_icon=PROFILE_PATH,
                         message="Open tabs will keep the patterns and options from this profile.")


class ProfileOverwriteDialog(ConfirmationDialog):
    def __init__(self, parent: QWidget, name: str, filename: str, snapshot: FilterSnapshot) -> None:
        super().__init__(
            parent, "Overwrite profile", "Overwrite", icon=OVERWRITE_PATH, target=name, target_icon=PROFILE_PATH,
            message=f"Replace the saved patterns and options with those from {filename}?",
            rows=settings_rows(snapshot), width=476,
        )


class ProfileMenuController(QObject):
    def __init__(
        self, window: QWidget, menu: QMenu, current_page: Callable[[], DocumentPage | None],
        all_pages: Callable[[], tuple[DocumentPage, ...]],
    ) -> None:
        super().__init__(window)
        self.window = window
        self.menu = menu
        self.current_page = current_page
        self.all_pages = all_pages
        self._store: ProfileStore | None = None
        self._profiles: tuple[Profile, ...] = ()
        self._load_errors = ()
        self._folder_error = ""
        menu.setStyleSheet(f"""
            QMenu#profilesMenu::item {{ padding-left: 30px; padding-right: 40px; }}
            QMenu#savedProfilesMenu::item {{ padding-left: 20px; padding-right: 62px; }}
            QMenu#profilePresetsMenu::item {{ padding-left: 20px; padding-right: 30px; }}
            QMenu#profileOptionsMenu::item {{ padding-left: 30px; }}
            QMenu#savedProfilesMenu::item:checked:!selected,
            QMenu#profilePresetsMenu::item:checked:!selected {{ background: {THEME_COLORS['ui_island']}; }}
            QMenu::indicator {{ width: 0; height: 0; }}
        """)
        _ProfileMenuSymbols(menu)
        self._saved_menu = _ProfileSubmenu("Saved profiles", menu)
        self._saved_menu.setObjectName("savedProfilesMenu")
        self._saved_menu.menuAction().setProperty("profileSymbol", "profile")
        self._saved_menu.menuAction().setCheckable(True)
        _ProfileMenuSymbols(self._saved_menu)
        self._row_options = _ProfileRowOptions(self._saved_menu)
        self._row_options.requested.connect(self._show_profile_options)
        self._presets_menu = _ProfileSubmenu("Presets", menu)
        self._presets_menu.setObjectName("profilePresetsMenu")
        self._presets_menu.menuAction().setProperty("profileSymbol", "presets")
        self._presets_menu.menuAction().setCheckable(True)
        # Consume right-clicks outside saved rows so Qt cannot trigger an action on release.
        menu.installEventFilter(self._row_options)
        self._presets_menu.installEventFilter(self._row_options)
        _ProfileMenuSymbols(self._presets_menu)
        for profile in BUILTIN_PROFILES:
            self._add_profile_action(self._presets_menu, profile)
        self._rebuild_menu()
        self.menu.aboutToShow.connect(self.refresh)

    @property
    def store(self) -> ProfileStore:
        if self._store is None:
            self._store = ProfileStore()
        return self._store

    @property
    def _folder_available(self) -> bool:
        return not self._folder_error

    def refresh(self) -> None:
        try:
            result = self.store.load_all()
            self._profiles = result.profiles
            self._load_errors = result.errors
            self._folder_error = ""
        except (ValueError, OSError) as error:
            self._profiles = ()
            self._load_errors = ()
            self._folder_error = str(error)
        saved = {profile.profile_id: profile for profile in self._profiles}
        for page in self.all_pages():
            if page.applied_profile is not None and page.applied_profile.profile_id not in _PRESET_IDS:
                page.sync_saved_profile(saved.get(page.applied_profile.profile_id))
        self._rebuild_menu()

    def _add_profile_action(self, menu: QMenu, profile: Profile) -> QAction:
        action = menu.addAction(profile.name.replace("&", "&&"))
        action.setData(profile.profile_id)
        action.setProperty("profileName", profile.name)
        action.setProperty("profileSymbol", "edge")
        action.setCheckable(True)
        action.triggered.connect(lambda _checked=False: self.apply(profile))
        return action

    def _rebuild_menu(self) -> None:
        self._row_options.set_actions([])
        self.menu.clear()
        self._saved_menu.clear()
        add_menu_heading(self.menu, "Browse")
        self._profile_actions = [self._add_profile_action(self._saved_menu, profile) for profile in self._profiles]
        if self._profile_actions:
            self.menu.addMenu(self._saved_menu)
        else:
            empty = self.menu.addAction("No saved profiles" if self._folder_available else "Saved profiles unavailable")
            empty.setProperty("profileSymbol", "profile")
            empty.setEnabled(False)
        self.menu.addMenu(self._presets_menu)
        if self._load_errors or self._folder_error:
            self.menu.addAction("Show load errors…").triggered.connect(self.show_load_errors)
        folder = self.menu.addAction("Open profiles folder")
        folder.setProperty("profileSymbol", "folder")
        folder.triggered.connect(self.open_folder)

        self._profile_label = QLabel()
        self._profile_heading = add_menu_heading(self.menu, self._profile_label)
        self._size_for_profiles()
        self._save_changes_action = self.menu.addAction("Save changes…")
        self._save_changes_action.setProperty("profileSymbol", "overwrite")
        self._save_changes_action.triggered.connect(self._save_changes)
        self._save_action = self.menu.addAction("Save as new profile…")
        self._save_action.setProperty("profileSymbol", "save")
        self._save_action.triggered.connect(self.save_new)
        self.update_state()

    def _size_for_profiles(self) -> None:
        # Reserve room before opening a submenu so switching profiles cannot move it.
        self._profile_label.ensurePolished()
        self._heading_metrics = QFontMetricsF(self._profile_label.font(), self._profile_label)

        def widest(profiles: tuple[Profile, ...]) -> int:
            widths = (self._heading_metrics.horizontalAdvance(p.name + _MODIFIED_SUFFIX) for p in profiles)
            return ceil(max(widths, default=0))

        saved_width = min(widest(self._profiles), _MAX_SAVED_HEADING_WIDTH)
        heading_width = max(TITLE_MENU_WIDTH - _HEADING_PADDING, widest(BUILTIN_PROFILES), saved_width)
        self._saved_heading_width = min(_MAX_SAVED_HEADING_WIDTH, heading_width)
        self.menu.setMinimumWidth(heading_width + _HEADING_PADDING)

    def _set_profile_heading(self, profile: Profile | None, modified: bool) -> None:
        suffix = _MODIFIED_SUFFIX if modified else ""
        name = profile.name if profile is not None else "Current tab"
        self._profile_heading.setText(name + suffix)
        if profile is not None and profile.profile_id not in _PRESET_IDS:
            available = self._saved_heading_width - self._heading_metrics.horizontalAdvance(suffix)
            name = self._heading_metrics.elidedText(name, Qt.TextElideMode.ElideRight, available)
            if name != profile.name and name.endswith("…"):
                name = name[:-1].rstrip() + "…"
        self._profile_label.setText(name + suffix)

    def _show_profile_options(self, action, position: QPoint) -> None:
        profile = next((profile for profile in self._profiles if profile.profile_id == action.data()), None)
        if profile is None:
            return
        options = TitleMenu(self._saved_menu)
        options.setObjectName("profileOptionsMenu")
        _ProfileMenuSymbols(options)
        overwrite = options.addAction("Overwrite with current settings…")
        overwrite.setProperty("profileSymbol", "overwrite")
        overwrite.setEnabled(self._editable_page() is not None and self._folder_available)
        rename = options.addAction("Rename…")
        rename.setProperty("profileSymbol", "rename")
        delete = options.addAction("Delete…")
        delete.setProperty("profileSymbol", "delete")
        self._saved_menu.setActiveAction(action)
        self._row_options.show_for(action)
        self._row_options.set_context_target(True)
        try:
            selected = options.exec(position)
        finally:
            self._row_options.set_context_target(False)
            options.deleteLater()
        if selected is not None:
            self.menu.close()
            if selected is overwrite:
                self.update_profile(profile)
            elif selected is rename:
                self.rename(profile)
            elif selected is delete:
                self.delete(profile)

    def update_state(self) -> None:
        page = self.current_page()
        has_page = page is not None and not page._disposed
        self._row_options.set_actions(self._profile_actions if has_page else [])
        available = has_page and not page.session.is_busy
        self._saved_menu.setEnabled(has_page and self._folder_available)
        self._presets_menu.setEnabled(available)

        profile = page.applied_profile if has_page and page.profile_available else None
        modified = profile is not None and page.profile_modified
        saved = profile is not None and profile.profile_id not in _PRESET_IDS
        can_save = available and self._folder_available
        self._set_profile_heading(profile, modified)
        self._save_changes_action.setVisible(saved)
        self._save_changes_action.setEnabled(can_save and saved and modified)
        self._save_action.setEnabled(can_save)

        applied = None if modified else profile
        for submenu, actions in (
            (self._saved_menu, self._profile_actions),
            (self._presets_menu, self._presets_menu.actions()),
        ):
            normal_font = submenu.font()
            active_font = QFont(normal_font)
            active_font.setWeight(QFont.Weight.DemiBold)
            for action in actions:
                action.setEnabled(available)
                action.setChecked(applied is not None and applied.profile_id == action.data())
                action.setFont(active_font if action.isChecked() else normal_font)
            submenu.menuAction().setChecked(any(action.isChecked() for action in actions))

    def _editable_page(self) -> DocumentPage | None:
        page = self.current_page()
        if page is None or page._disposed or page.session.is_busy:
            self.update_state()
            return None
        return page

    def _save_changes(self) -> None:
        page = self.current_page()
        if page is not None and page.applied_profile is not None and self._save_changes_action.isEnabled():
            self.update_profile(page.applied_profile)

    def _profile_warning(self, operation: str, subject: str, error: Exception) -> None:
        icon = PROFILE_PATH
        details = True
        if isinstance(error, InvalidProfileRegex):
            icon = REGEX_PATH
            subject = f"Regex matches · Entry {error.index}"
            advice = f"{regex_advice(error.__cause__)} Then save the profile again."
        elif isinstance(error, ProfileChanged):
            action = "deleting" if operation == "delete" else "saving"
            advice = f"This profile changed on disk. Reopen Profiles and review the changes before {action}."
        elif isinstance(error, ProfileUnavailable):
            advice = ("This profile is no longer available. Reopen Profiles to see the current list."
                      if operation == "apply" else "This profile is no longer available. "
                      "Reopen Profiles and check for load errors.")
            details = "\n\n" in str(error)
        elif access_denied(error):
            verb = {"delete": "delete", "apply": "read"}.get(operation, "save")
            advice = f"Access denied. Check that you can {verb} files in the profiles folder."
        elif operation == "save":
            advice = "Review the patterns and options for this tab, then save the profile again."
        else:
            advice = "Reopen Profiles and check the saved profile before trying again."
        show_warning(self.window, f"Could not {operation} profile", str(error), subject=subject,
                     icon=icon, advice=advice, details=details)

    def save_new(self) -> None:
        page = self._editable_page()
        if page is None:
            return
        try:
            snapshot = page.filter_panel.capture_snapshot()
            # Validate filters before asking for a name.
            Profile("New profile", snapshot)
        except ValueError as error:
            self._profile_warning("save", page.session.path.name, error)
            return
        dialog = ProfileNameDialog(
            self.window, lambda name: self._save_named(page, snapshot, name),
            snapshot=snapshot, filename=page.session.path.name,
        )
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.refresh()
        finally:
            dialog.deleteLater()

    def _save_named(self, page: DocumentPage, snapshot: FilterSnapshot, name: str) -> None:
        if page is not self._editable_page():
            raise ProfileError("The tab is no longer available. Close this dialog and try again.")
        profile = Profile(name, snapshot)
        self.store.create(profile)
        page.applied_profile = profile
        page._set_status(f"Profile saved: {profile.name}")

    def update_profile(self, selected: Profile) -> None:
        page = self._editable_page()
        if page is None:
            return
        try:
            snapshot = page.filter_panel.capture_snapshot()
            dialog = ProfileOverwriteDialog(self.window, selected.name, page.session.path.name, snapshot)
            try:
                if dialog.exec() != QDialog.DialogCode.Accepted:
                    return
            finally:
                dialog.deleteLater()
            updated = self.store.update(selected, snapshot)
            page.applied_profile = updated
            page._set_status(f"Profile updated: {updated.name}")
            self.refresh()
        except (ValueError, OSError) as error:
            self._profile_warning("update", selected.name, error)

    def rename(self, selected: Profile) -> None:
        try:
            current = self.store.get(selected.profile_id)
        except (ValueError, OSError) as error:
            self._profile_warning("rename", selected.name, error)
            return
        dialog = ProfileNameDialog(
            self.window, lambda name: self.store.rename(current, name), initial_name=current.name,
        )
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.refresh()
        finally:
            dialog.deleteLater()

    def delete(self, selected: Profile) -> None:
        try:
            current = self.store.get(selected.profile_id)
            dialog = ProfileDeletionDialog(self.window, current.name)
            try:
                if dialog.exec() != QDialog.DialogCode.Accepted:
                    return
            finally:
                dialog.deleteLater()
            self.store.delete(current)
            for page in self.all_pages():
                if page.applied_profile is not None and page.applied_profile.profile_id == current.profile_id:
                    page.applied_profile = None
                    page._set_status(f"Profile deleted: {current.name}")
            self.refresh()
        except (ValueError, OSError) as error:
            self._profile_warning("delete", selected.name, error)

    def apply(self, selected: Profile) -> None:
        page = self._editable_page()
        if page is None:
            return
        try:
            if selected.profile_id in _PRESET_IDS:
                current = page.filter_panel.capture_snapshot()
                filters = replace(selected.filters, max_lines_scanned=current.max_lines_scanned,
                                  separate_entries=current.separate_entries)
                page.apply_profile(replace(selected, filters=filters))
                return
            # Read again so a file edited or deleted since opening the menu
            # cannot silently apply the old in-memory copy.
            result = self.store.load_all()
            profile = next((item for item in result.profiles
                            if item.profile_id == selected.profile_id), None)
            if profile is None:
                details = "\n\n".join(error.message for error in result.errors)
                raise ProfileUnavailable(f"Profile '{selected.name}' is no longer available."
                                         + (f"\n\n{details}" if details else ""))
            page.apply_profile(profile)
        except (ValueError, OSError) as error:
            self._profile_warning("apply", selected.name, error)
        finally:
            self.update_state()

    def show_load_errors(self) -> None:
        if self._folder_error:
            show_warning(self.window, "Could not load profiles", self._folder_error, subject="Profiles folder",
                         icon=FOLDER_PATH, advice="Check that you have permission to read the profiles folder, "
                                                "then reopen Profiles.")
        elif self._load_errors:
            dialog = ProfileLoadDialog(self.window, self._load_errors)
            try:
                dialog.exec()
            finally:
                dialog.deleteLater()

    def open_folder(self) -> None:
        directory = None
        try:
            directory = self.store.directory
            directory.mkdir(parents=True, exist_ok=True)
        except (ValueError, OSError) as error:
            show_warning(self.window, "Could not open profiles folder", str(error), icon=FOLDER_PATH,
                         subject=str(directory or "Profiles folder"),
                         advice=with_reason(error, "Check the profiles folder location and its permissions."))
            return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory))):
            show_warning(self.window, "Could not open profiles folder", "Check that you can open this folder in File Explorer.",
                         subject=str(directory), icon=FOLDER_PATH)
