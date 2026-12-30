"""Qt filter controls and configuration generation for Logreader."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import (
    QEvent,
    QPoint,
    QPointF,
    QRectF,
    QSignalBlocker,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QCursor,
    QFont,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QRegion,
    QValidator,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QStyle,
    QStyleOptionButton,
    QStyleOptionSpinBox,
    QTabBar,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from ..config import (
    ADVANCED_PATTERN_KEYS,
    APPLICATION_PATTERN_KEYS,
    DATABASE_PATTERN_KEYS,
    DEFAULT_CONTEXT,
    DEFAULT_ENABLED_PATTERNS,
    MAX_CONTEXT,
    MAX_LINES_SCANNED,
    PAIRED_PATTERN_KEYS,
    PATTERN_KEYS,
    PATTERN_PRESETS_BY_KEY,
    SYSTEM_RUNTIME_PATTERN_KEYS,
    TEXT_PATTERN_KEYS,
    LogreaderConfig,
    pattern_result_label,
    validate_pattern_name,
)
from ..file_loader import DEFAULT_MAX_LINES_SCANNED
from ..filter_snapshot import FilterSnapshot, PatternSnapshot
from ..regex_presets import REGEX_PRESET_NAMES, REGEX_PRESETS
from .dialog_icons import ERROR_PATH, REGEX_PATH, TEXT_PATH
from .dialog_messages import regex_advice
from .dialog_widgets import ElidedLabel, FieldError, TextBlock
from .dialog_widgets import label as dialog_label
from .dialogs import ActionDialog, NameDialog
from .menu_icons import FILTER_PATH, NAME_TAG_PATH, PLUS_PATH, menu_icon
from .theme import (
    THEME_COLORS,
    configure_action_button,
    configure_clear_button,
    paint_checkmark,
)
from .tip_icons import CHECK_PATH, CLOSE_PATH, MINUS_PATH
from .title_bar import TITLE_MENU_STYLE_SHEET, TitleMenu
from .tooltips import TipEvents, TipLine, set_tip, set_tip_rows, show_tip
from .widgets.input_menus import InputContextMenu, ScrollbarContextMenu
from .widgets.menu_style import add_menu_heading
from .widgets.row_menu_button import RowMenuButton

MATCH_CASE_ROLE = Qt.ItemDataRole.UserRole + 1
EXCLUDE_ROLE = Qt.ItemDataRole.UserRole + 2
EXCLUSIVE_ROLE = Qt.ItemDataRole.UserRole + 3
DISABLED_ROLE = Qt.ItemDataRole.UserRole + 4
NAME_ROLE = Qt.ItemDataRole.UserRole + 5
RESULT_KEY_ROLE = Qt.ItemDataRole.UserRole + 6
EXCLUSIVE_TOOLTIP = "Only lines matching at least one exclusive pattern qualify."
EXCLUDE_TOOLTIP = "Skip all matches on lines containing this pattern."
PATTERN_LINE_ERROR = "Pattern must be on one line."


def _mode_tip(target, role):
    if role in (EXCLUSIVE_ROLE, EXCLUDE_ROLE):
        title, detail = (("Exclusive", EXCLUSIVE_TOOLTIP) if role == EXCLUSIVE_ROLE
                         else ("Exclude", EXCLUDE_TOOLTIP))
        set_tip_rows(target, TipLine(title, FILTER_PATH), TipLine(detail, role="detail"), plain=detail)
    else:
        set_tip_rows(target)


class PatternEditor(QPlainTextEdit):
    @staticmethod
    def has_line_break(text: str) -> bool:
        return any(character in text for character in "\r\n\u2028\u2029")

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()
            return
        super().keyPressEvent(event)

    def canInsertFromMimeData(self, source) -> bool:  # noqa: N802
        return not self.has_line_break(source.text()) and super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source) -> None:  # noqa: N802
        if self.canInsertFromMimeData(source):
            super().insertFromMimeData(source)


def _pattern_heading(is_regex: bool) -> str:
    return "Regular expression" if is_regex else "Text to match"


class PatternEditDialog(ActionDialog):
    def __init__(self, pattern: str, *, is_regex: bool, parent: QWidget, name: str = "") -> None:
        super().__init__("Edit regex" if is_regex else "Edit pattern", parent,
                         REGEX_PATH if is_regex else TEXT_PATH, resizable=True)
        self._is_regex = is_regex
        self.setObjectName("patternEditDialog")
        self.resize(578, 286)
        self.setMinimumWidth(400)
        layout = self.body_layout
        header = QHBoxLayout()
        header.addWidget(dialog_label(_pattern_heading(is_regex), "heading"))
        if name and name != pattern:
            caption = ElidedLabel(name, "detail")
            caption.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            header.addWidget(caption, 1)
        layout.addLayout(header)
        self.editor = PatternEditor(pattern)
        self.editor.setObjectName("patternEditor")
        self.editor.setMinimumHeight(56)
        self.editor.setAccessibleName(_pattern_heading(is_regex))
        self.editor.setTabChangesFocus(True)
        layout.addWidget(self.editor, 1)
        self.feedback = FieldError(self.editor)
        self.error_label = self.feedback.label
        layout.addWidget(self.feedback)
        self.editor.textChanged.connect(self.feedback.clear)
        self.set_buttons(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
            default=QDialogButtonBox.StandardButton.Save,
        )
        self.buttons.layout().insertWidget(0, dialog_label("One line only", "detail"))
        self.editor.setFocus()

    def pattern(self) -> str:
        return self.editor.toPlainText().strip()

    def accept(self) -> None:
        pattern = self.pattern()
        error = ""
        if self.editor.has_line_break(self.editor.toPlainText()):
            error = PATTERN_LINE_ERROR
        elif not pattern:
            error = "Enter a regular expression." if self._is_regex else "Enter the text to match."
        elif self._is_regex:
            try:
                re.compile(pattern)
            except (re.error, OverflowError, RecursionError) as exc:
                error = regex_advice(exc)
        if error:
            self.feedback.set_message(error)
            self.editor.setFocus()
            return
        super().accept()


class SearchPatternMenu(TitleMenu):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(
            TITLE_MENU_STYLE_SHEET
            + "QMenu { min-width: 206px; padding: 0 5px; border-radius: 6px;"
            + f" border-color: {THEME_COLORS['ui_border_strong']}; }}"
            + "QMenu::item { padding: 3px 8px 4px 31px; border-radius: 0; }"
            + "QMenu::indicator { width: 0; height: 0; }"
            + "QMenu::separator { margin: 0 3px; }"
        )
        self.setToolTipsVisible(True)
        TipEvents(self)
        self.hovered.connect(lambda _action: self.update())
        add_menu_heading(self, "Matching")

    def event(self, event) -> bool:
        if event.type() in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonPress,
                            QEvent.Type.MouseButtonRelease):
            point = event.position().toPoint()
            for action in self.actions():
                if (action.isVisible() and not action.isSeparator()
                        and not isinstance(action, QWidgetAction)
                        and self._item_rect(action).contains(point)):
                    bounds = self.actionGeometry(action)
                    if not bounds.contains(point):
                        point = QPoint(max(bounds.left(), min(point.x(), bounds.right())),
                                       max(bounds.top(), min(point.y(), bounds.bottom())))
                        event = QMouseEvent(event.type(), QPointF(point), event.globalPosition(),
                                            event.button(), event.buttons(), event.modifiers(),
                                            event.pointingDevice())
                    break
            result = super().event(event)
            # Qt invalidates only its original item bounds when hover changes.
            self.update()
            return result
        if event.type() == QEvent.Type.Leave:
            self.update()
        if event.type() == QEvent.Type.ToolTip:
            action = self.actionAt(event.pos())
            if action is None or action.toolTip() == action.text():
                return True
        return super().event(event)

    def _item_rect(self, action):
        bounds = self.actionGeometry(action)
        bounds.setLeft(1)
        bounds.setRight(self.width() - 2)
        return bounds

    @staticmethod
    def _trigger_without_closing(action) -> bool:
        if action is not None and action.isEnabled() and (
            action.isCheckable() or action.objectName() == "enablePattern"
        ):
            action.trigger()
            return True
        return False

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._trigger_without_closing(
            self.actionAt(event.position().toPoint())
        ):
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and (
            self._trigger_without_closing(self.activeAction())
        ):
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_hover(painter)
        for action in self.actions():
            if not action.isVisible() or action.isSeparator():
                continue
            painter.save()
            self._paint_action_icon(painter, action)
            painter.restore()

    def _paint_hover(self, painter: QPainter) -> None:
        active = self.activeAction()
        if active is None or not active.isEnabled() or active.isSeparator():
            return
        bounds = self.actionGeometry(active)
        highlight = self._item_rect(active)
        painter.save()
        outline = QPainterPath()
        outline.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 5, 5)
        painter.setClipPath(outline)
        painter.setClipRegion(QRegion(highlight).subtracted(QRegion(bounds)),
                              Qt.ClipOperation.IntersectClip)
        painter.fillRect(highlight, QColor(THEME_COLORS["ui_button_hover"]))
        painter.restore()

    def _paint_action_icon(self, painter: QPainter, action: QAction) -> None:
        bounds = self.actionGeometry(action)
        icon_center = bounds.center().y() + 0.5
        painter.translate(bounds.left() + 8, icon_center - 7)
        color = QColor(THEME_COLORS[
            "ui_disabled_text" if not action.isEnabled()
            else "ui_accent" if action.isChecked() else "ui_muted"
        ])
        painter.setPen(QPen(color, 1.2, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        name = action.objectName()
        if name == "caseSensitive":
            painter.drawRoundedRect(QRectF(1, 1, 12, 12), 2, 2)
            if action.isChecked():
                paint_checkmark(painter, QRectF(0, 0, 14, 14), enabled=action.isEnabled())
        elif action.isCheckable():
            painter.drawEllipse(QRectF(1, 1, 12, 12))
            if action.isChecked():
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(color)
                painter.drawEllipse(QPointF(7, 7), 2.5, 2.5)
        elif name == "editPattern":
            self._paint_edit_icon(painter)
        elif name == "renamePattern":
            self._paint_rename_icon(painter)
        elif name in ("enablePattern", "disablePattern"):
            self._paint_toggle_icon(painter, enable=name == "enablePattern")

    @staticmethod
    def _paint_edit_icon(painter: QPainter) -> None:
        pencil = QPainterPath(QPointF(2, 9.4))
        pencil.lineTo(1.4, 12.6)
        pencil.lineTo(4.6, 12)
        pencil.lineTo(12.1, 4.5)
        pencil.quadTo(13, 3.6, 12.1, 2.7)
        pencil.lineTo(11.3, 1.9)
        pencil.quadTo(10.4, 1, 9.5, 1.9)
        pencil.closeSubpath()
        painter.drawPath(pencil)
        painter.drawLine(QPointF(8.3, 3.1), QPointF(10.9, 5.7))

    @staticmethod
    def _paint_rename_icon(painter: QPainter) -> None:
        tag = QPainterPath(QPointF(1.5, 1.5))
        tag.lineTo(6.9, 1.5)
        tag.lineTo(12.3, 6.9)
        tag.quadTo(13.1, 7.7, 12.3, 8.5)
        tag.lineTo(8.5, 12.3)
        tag.quadTo(7.7, 13.1, 6.9, 12.3)
        tag.lineTo(1.5, 6.9)
        tag.closeSubpath()
        painter.drawPath(tag)
        painter.drawEllipse(QPointF(4.1, 4.1), 0.65, 0.65)

    @staticmethod
    def _paint_toggle_icon(painter: QPainter, *, enable: bool) -> None:
        painter.drawEllipse(QRectF(1, 1, 12, 12))
        if enable:
            play = QPainterPath(QPointF(5.5, 4.5))
            play.lineTo(9.5, 7)
            play.lineTo(5.5, 9.5)
            play.closeSubpath()
            painter.drawPath(play)
        else:
            for x in (5.5, 8.5):
                painter.drawLine(QPointF(x, 4.5), QPointF(x, 9.5))


class SearchPatternRow(QWidget):
    def __init__(self, item: QListWidgetItem, *, is_regex: bool) -> None:
        super().__init__()
        self.item = item
        self.is_regex = is_regex
        self.pattern = str(item.data(Qt.ItemDataRole.UserRole))
        self.preset_name = REGEX_PRESET_NAMES.get(self.pattern) if is_regex else None
        self.label = self.preset_name or item.data(NAME_ROLE) or self.pattern
        self._context_target = False
        self._hovered = False
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.menu_button = RowMenuButton(self)
        self.menu_button.setObjectName("patternMenuButton")
        set_tip(self.menu_button, "Change how this pattern matches", FILTER_PATH)
        self.remove_button = QPushButton("-", self)
        self.remove_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        policy = self.remove_button.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.remove_button.setSizePolicy(policy)
        self.remove_button.hide()

        self.setFixedHeight(18)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 0, 2, 0)
        layout.setSpacing(4)
        self._text_row = self._build_labels()
        layout.addWidget(self._text_row)
        layout.addStretch(1)

        self.menu_button.setAccessibleName(f"Options for {self.label}")
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.menu_button.clicked.connect(self._open_menu)
        layout.addWidget(self.menu_button)
        self.remove_button.setObjectName("regexPatternRemoveButton" if is_regex else "customPatternRemoveButton")
        self.remove_button.setAccessibleName(f"Remove {self.label}")
        set_tip(self.remove_button, f"Remove “{self.label}”", CLOSE_PATH)
        self.remove_button.setFixedSize(24, 16)
        layout.addWidget(self.remove_button)
        self.update_mode(EXCLUSIVE_ROLE, bool(item.data(EXCLUSIVE_ROLE)))

    def _open_menu(self) -> None:
        self.customContextMenuRequested.emit(self.menu_button.geometry().bottomLeft() + QPoint(0, 1))

    def _build_labels(self) -> QWidget:
        text_row = QWidget()
        layout = QHBoxLayout(text_row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self._item_label = QLabel(self.label)
        self._item_label.setTextFormat(Qt.TextFormat.PlainText)
        font = self._item_label.font()
        font.setBold(False)
        font.setWeight(QFont.Weight.Normal)
        self._item_label.setFont(font)
        self._item_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self._item_label.setMinimumWidth(1)
        heading = self.label if self.label != self.pattern else _pattern_heading(self.is_regex)
        tip = (TipLine(heading, REGEX_PATH if self.is_regex else TEXT_PATH), TipLine(self.pattern, role="code"))
        set_tip_rows(self._item_label, *tip, plain=self.pattern)
        layout.addWidget(self._item_label, 1)

        self._tag = None
        if self.preset_name:
            self._tag = QLabel("(preset)")
            self._tag.setObjectName("regexPresetLabel")
        elif self.item.data(NAME_ROLE):
            self._tag = QLabel()
            self._tag.setObjectName("renamedPatternLabel")
            self._tag.setAccessibleName("(renamed)")
            icon = menu_icon(NAME_TAG_PATH, enabled_color=THEME_COLORS["ui_muted"])
            self._tag.setPixmap(icon.pixmap(QSize(12, 12), self.devicePixelRatioF()))
        if self._tag is not None:
            set_tip_rows(self._tag, *tip, plain=self.pattern)
            layout.addWidget(self._tag)
        self._mode_label = QLabel()
        self._mode_label.setObjectName("patternModeLabel")
        layout.addWidget(self._mode_label)
        self._case_label = QLabel("(case)")
        self._case_label.setObjectName("patternCaseLabel")
        self._case_label.setStyleSheet(f"color: {THEME_COLORS['ui_muted']};")
        layout.addWidget(self._case_label)
        return text_row

    def update_mode(self, role: int | None, checked: bool) -> None:
        if role is None:
            self.item.setData(EXCLUSIVE_ROLE, False)
            role, checked = EXCLUDE_ROLE, False
        if checked and role in (EXCLUSIVE_ROLE, EXCLUDE_ROLE):
            self.item.setData(EXCLUDE_ROLE if role == EXCLUSIVE_ROLE else EXCLUSIVE_ROLE, False)
        self.item.setData(role, checked)
        self._refresh_labels()

    def _refresh_labels(self) -> None:
        disabled = bool(self.item.data(DISABLED_ROLE))
        if disabled:
            annotation, color, mode = "(disabled)", "ui_muted", None
        elif self.item.data(EXCLUSIVE_ROLE):
            annotation, color, mode = "(exclusive)", "ui_exclusive", EXCLUSIVE_ROLE
        elif self.item.data(EXCLUDE_ROLE):
            annotation, color, mode = "(excluded)", "ui_excluded", EXCLUDE_ROLE
        else:
            annotation, color, mode = "", "ui_excluded", None

        self._item_label.setStyleSheet(f"color: {THEME_COLORS['ui_muted']};" if disabled else "")
        visible = [self._item_label]
        if self._tag is not None:
            self._tag.setVisible(not disabled)
            if not disabled:
                visible.append(self._tag)
        self._mode_label.setText(annotation)
        self._mode_label.setStyleSheet(f"color: {THEME_COLORS[color]};")
        _mode_tip(self._mode_label, mode)
        self._mode_label.setVisible(bool(annotation))
        if annotation:
            visible.append(self._mode_label)
        match_case = bool(self.item.data(MATCH_CASE_ROLE))
        self._case_label.setVisible(match_case)
        if match_case:
            visible.append(self._case_label)

        accessible_text = " ".join(label.accessibleName() or label.text() for label in visible)
        self.item.setData(Qt.ItemDataRole.AccessibleTextRole, accessible_text)
        spacing = self._text_row.layout().spacing()
        width = sum(label.sizeHint().width() for label in visible)
        self._text_row.setMaximumWidth(width + spacing * (len(visible) - 1))

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self._update_hover()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self._update_hover()
        super().leaveEvent(event)

    def _update_hover(self) -> None:
        active = self._hovered and not self._context_target
        self.menu_button.setVisible(active)
        self.remove_button.setVisible(active)
        self.update()

    def set_context_target(self, active: bool) -> None:
        self._context_target = active
        self._update_hover()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        if self._hovered or self._context_target:
            color = QColor(THEME_COLORS["ui_accent"])
            color.setAlpha(20)
            painter.fillRect(self.rect(), color)
        if self._context_target:
            painter.setPen(QPen(QColor(THEME_COLORS["ui_accent"]), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            bounds = self.rect().adjusted(0, 0, -1, -1)
            painter.drawRect(bounds)


class VisibleCheckBox(QCheckBox):
    """Checkbox with a platform-independent painted checkmark."""

    def _show_mark(self) -> bool:
        return self.checkState() != Qt.CheckState.Unchecked

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API name
        super().paintEvent(event)
        if not self._show_mark():
            return

        option = QStyleOptionButton()
        self.initStyleOption(option)
        indicator = self.style().subElementRect(
            QStyle.SubElement.SE_CheckBoxIndicator,
            option,
            self,
        )
        if not indicator.isValid():
            return

        painter = QPainter(self)
        self._paint_mark(painter, indicator)

    def _paint_mark(self, painter, indicator) -> None:
        paint_checkmark(painter, indicator, enabled=self.isEnabled(),
                        partial=self.checkState() == Qt.CheckState.PartiallyChecked)


class MutedCheckBox(VisibleCheckBox):
    def __init__(self, title: str = "") -> None:
        super().__init__(title)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def _paint_mark(self, painter, indicator) -> None:
        painter.translate(indicator.topLeft())
        painter.scale(indicator.width() / 16, indicator.height() / 16)
        paint_checkmark(
            painter, QRectF(0, 0, 16, 16), enabled=self.isEnabled(),
            color=THEME_COLORS["ui_muted"],
        )


class PatternGroupCheckBox(MutedCheckBox):
    def __init__(self, title: str, pattern_keys: tuple[str, ...]) -> None:
        super().__init__(title)
        self.pattern_keys = pattern_keys
        self.setTristate(True)

    def update_selection(self, patterns: dict[str, QCheckBox]) -> int:
        selected = sum(patterns[key].isChecked() for key in self.pattern_keys)
        if not selected:
            self.setCheckState(Qt.CheckState.Unchecked)
        elif selected == len(self.pattern_keys):
            self.setCheckState(Qt.CheckState.Checked)
        else:
            self.setCheckState(Qt.CheckState.PartiallyChecked)
        return selected

    def nextCheckState(self) -> None:  # noqa: N802
        # Only the individual patterns can produce a partial selection.
        full = self.checkState() == Qt.CheckState.Checked
        self.setCheckState(Qt.CheckState.Unchecked if full else Qt.CheckState.Checked)

    def _show_mark(self) -> bool:
        return self.checkState() == Qt.CheckState.Checked


class VisibleSpinBox(QSpinBox):
    """Spin box with platform-independent painted up/down chevrons."""

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt API name
        super().resizeEvent(event)
        option = QStyleOptionSpinBox()
        self.initStyleOption(option)
        up_button = self.style().subControlRect(
            QStyle.ComplexControl.CC_SpinBox,
            option,
            QStyle.SubControl.SC_SpinBoxUp,
            self,
        )
        editor_geometry = self.lineEdit().geometry()
        editor_geometry.setRight(up_button.left() - 1)
        self.lineEdit().setGeometry(editor_geometry)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API name
        super().paintEvent(event)

        option = QStyleOptionSpinBox()
        self.initStyleOption(option)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(
            QPen(
                QColor(THEME_COLORS["ui_text"]),
                1.7,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )

        for subcontrol, points_down in (
            (QStyle.SubControl.SC_SpinBoxUp, False),
            (QStyle.SubControl.SC_SpinBoxDown, True),
        ):
            button = self.style().subControlRect(
                QStyle.ComplexControl.CC_SpinBox,
                option,
                subcontrol,
                self,
            )
            if not button.isValid():
                continue

            left, center, right = self._chevron_points(button, points_down)
            painter.drawLine(left, center)
            painter.drawLine(center, right)

    @staticmethod
    def _chevron_points(button, points_down: bool) -> tuple[QPointF, ...]:
        center_x = button.center().x() + 1
        center_y = button.center().y() + (0 if points_down else 1)
        vertical_offset = 1.5 if points_down else -1.5
        return (
            QPointF(center_x - 3.5, center_y - vertical_offset),
            QPointF(center_x, center_y + vertical_offset),
            QPointF(center_x + 3.5, center_y - vertical_offset),
        )


class TieredSpinBox(VisibleSpinBox):
    """Move through step boundaries, using the smaller tier when stepping down."""

    STEP_TIERS: tuple[tuple[int, int], ...] = ()

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._stepping_with_mouse = False
        InputContextMenu(self.lineEdit(), spin_box=self)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        option = QStyleOptionSpinBox()
        self.initStyleOption(option)
        control = self.style().hitTestComplexControl(
            QStyle.ComplexControl.CC_SpinBox, option, event.position().toPoint(), self,
        )
        self._stepping_with_mouse = event.button() == Qt.MouseButton.LeftButton and control in (
            QStyle.SubControl.SC_SpinBoxUp, QStyle.SubControl.SC_SpinBoxDown,
        )
        super().mousePressEvent(event)
        if self._stepping_with_mouse:
            self.clearFocus()
            self.lineEdit().deselect()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        super().mouseReleaseEvent(event)
        if self._stepping_with_mouse:
            self.clearFocus()
            self.lineEdit().deselect()
        self._stepping_with_mouse = False

    def stepBy(self, steps: int) -> None:  # noqa: N802 - Qt API name
        self.interpretText()
        value = self.value()
        for _ in range(abs(steps)):
            lower = self.minimum()
            for upper, increment in self.STEP_TIERS:
                if value < upper or (steps < 0 and value == upper):
                    if steps > 0:
                        target = min(upper, (value // increment + 1) * increment)
                    else:
                        target = max(lower, ((value - 1) // increment) * increment)
                    break
                lower = upper
            else:
                target = self.maximum()
            target = max(self.minimum(), min(self.maximum(), target))
            if target == value:
                break
            value = target
        self.setValue(value)
        if self._stepping_with_mouse:
            self.lineEdit().deselect()


class ContextSpinBox(TieredSpinBox):
    STEP_TIERS = ((5, 1), (10, 5), (100, 10), (1_000, 100))

    def __init__(self) -> None:
        super().__init__()
        self.setRange(0, MAX_CONTEXT)
        self.setValue(DEFAULT_CONTEXT)
        self.setSuffix(" lines")
        self.setAlignment(Qt.AlignmentFlag.AlignRight)


class ScanLimitSpinBox(TieredSpinBox):
    """Positive source-line count with locale-independent space grouping."""

    STEP_TIERS = (
        (10_000, 1_000),
        (1_000_000, 100_000),
        (10_000_000, 1_000_000),
        (2_147_483_647, 10_000_000),
    )

    def __init__(self) -> None:
        super().__init__()
        self.setRange(1, MAX_LINES_SCANNED)
        self.setValue(DEFAULT_MAX_LINES_SCANNED)
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.setKeyboardTracking(False)
        self.setAccessibleName("Max lines scanned")
        set_tip(self, "Scan this many lines from the end of the file.")

    def textFromValue(self, value: int) -> str:  # noqa: N802
        return f"{value:,}".replace(",", " ")

    def valueFromText(self, text: str) -> int:  # noqa: N802
        digits = "".join(text.split())
        return int(digits) if digits else self.minimum()

    def validate(self, text: str, position: int):
        digits = "".join(text.split())
        state = QValidator.State.Invalid
        if not digits:
            state = QValidator.State.Intermediate
        elif digits.isascii() and digits.isdecimal() and len(digits) <= 10:
            value = int(digits)
            if self.minimum() <= value <= self.maximum():
                state = QValidator.State.Acceptable
            elif value < self.minimum():
                state = QValidator.State.Intermediate
        return state, text, position


class BorderTitleGroupBox(QGroupBox):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._border_widgets: tuple[QWidget, ...] = ()

    def set_border_widgets(self, *widgets: QWidget) -> None:
        self._border_widgets = widgets
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self._border_widgets:
            return
        heading = self._border_widgets[0]
        bounds = QRectF(self.rect()).adjusted(0.5, 0, -0.5, -0.5)
        bounds.setTop(heading.geometry().center().y() + 0.5)
        clip = QRegion(self.rect())
        for widget in self._border_widgets:
            clip -= QRegion(widget.geometry().adjusted(-4, 0, 4, 0))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(THEME_COLORS["ui_button"]))
        painter.drawRoundedRect(bounds, 5, 5)
        painter.setClipRegion(clip)
        painter.setPen(QPen(QColor(THEME_COLORS["ui_border"]), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(bounds, 5, 5)


class FilterPages(QStackedWidget):
    """Reserve space for the visible editor only."""

    def sizeHint(self) -> QSize:  # noqa: N802
        page = self.currentWidget()
        return page.sizeHint() if page is not None else super().sizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        page = self.currentWidget()
        return page.minimumSizeHint() if page is not None else super().minimumSizeHint()


class SearchListResizeHandle(QWidget):
    """Resize both search lists from a shared drag grip."""

    height_changed = Signal(int)
    DEFAULT_LIST_HEIGHT = 160

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("searchListResizeHandle")
        self.setAccessibleName("Resize search lists")
        set_tip(self, "Drag to resize both lists")
        self.setCursor(Qt.CursorShape.SizeVerCursor)
        self.setFixedHeight(10)
        self._list_height = self.DEFAULT_LIST_HEIGHT
        self._drag_origin: tuple[float, int] | None = None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = (event.globalPosition().y(), self._list_height)
            event.accept()
            self.update()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
            y, height = self._drag_origin
            new_height = max(124, min(310, height + round(event.globalPosition().y() - y)))
            if new_height != self._list_height:
                self._list_height = new_height
                self.height_changed.emit(new_height)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = None
            event.accept()
            self.update()
        else:
            super().mouseReleaseEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._drag_origin = None
        super().hideEvent(event)

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        active = self.underMouse() or self._drag_origin is not None
        center_y = self.height() / 2 + 0.5
        line_color = QColor(THEME_COLORS["ui_accent" if active else "ui_border"])
        if active:
            line_color.setAlpha(140)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(line_color)
        painter.drawRect(QRectF(12, center_y - 0.5, self.width() - 24, 2))
        painter.setBrush(QColor(THEME_COLORS["ui_accent" if active else "ui_border_strong"]))
        painter.drawRoundedRect(QRectF((self.width() - 64) / 2, center_y - 1.5, 64, 4), 2, 2)


class FilterPanel(QGroupBox):
    """Own all filter controls and build their shared configuration."""

    filters_changed = Signal()
    result_label_changed = Signal(str, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("filterGroup")
        self.setAccessibleName("Filters")
        self._pattern_checkboxes: dict[str, QCheckBox] = {}
        self._group_toggles: list[tuple[QPushButton, tuple[str, ...]]] = []
        self._tab_pattern_toggles: list[PatternGroupCheckBox] = []
        self._build_interface()
        for checkbox in self._pattern_checkboxes.values():
            checkbox.toggled.connect(self._update_summary)
        for pattern_list in (self._custom_pattern_list, self._regex_pattern_list):
            pattern_list.itemChanged.connect(self._update_summary)
        for spin in (self._context_spin, self._limit_spin):
            spin.valueChanged.connect(self.filters_changed)
        for checkbox in (self._combined_view, self._separate_entries):
            checkbox.toggled.connect(self.filters_changed)
        self._update_summary()

    def _build_interface(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        options = self._build_options_page()
        self._filter_header = self._build_filter_header()
        layout.addWidget(self._filter_header)
        layout.addSpacing(3)

        self._pages = FilterPages(self)
        self._pages.setObjectName("filterPages")
        self._pages.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._pages.addWidget(self._build_common_patterns_page())
        self._pages.addWidget(self._build_advanced_patterns_page())
        self._pages.addWidget(self._build_custom_searches_page())
        self._pages.addWidget(options)
        self._tabs.currentChanged.connect(self._select_editor)
        # The remembered pattern tab can be clicked again after visiting Options.
        self._tabs.tabBarClicked.connect(self._select_editor)
        pages_container = QWidget(self)
        pages_layout = QVBoxLayout(pages_container)
        pages_layout.setContentsMargins(0, 0, 12, 0)
        pages_layout.setSpacing(0)
        pages_layout.addWidget(self._pages)
        layout.addWidget(pages_container)
        layout.addStretch(1)
        QWidget.setTabOrder(self._combined_view, self._separate_entries)
        QWidget.setTabOrder(self._separate_entries, self._context_spin)
        QWidget.setTabOrder(self._context_spin, self._limit_spin)

    def _build_options_page(self) -> QWidget:
        options = QWidget(self)
        options.setObjectName("optionsPage")
        options_layout = QHBoxLayout(options)
        options_layout.setContentsMargins(18, 10, 12, 14)
        options_layout.setSpacing(20)
        options_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

        results = self._build_option_group(options, "Results", "resultsOptionsGroup")
        results_layout = QHBoxLayout()
        results_layout.setContentsMargins(0, 0, 0, 0)
        results_layout.setSpacing(20)
        results.layout().addLayout(results_layout)
        options_layout.addWidget(results, 0, Qt.AlignmentFlag.AlignTop)

        scan = self._build_option_group(options, "Scan", "scanOptionsGroup")
        options_layout.addWidget(scan, 0, Qt.AlignmentFlag.AlignTop)

        field_width = max(160, self.fontMetrics().horizontalAdvance("2 147 483 647") + 48)
        self._context_spin = ContextSpinBox()
        set_tip(self._context_spin, "Lines shown before and after each match.")
        context = self._build_spin_control(
            results, self._context_spin, "context", "Context around matches", field_width,
        )
        self._limit_spin = ScanLimitSpinBox()
        scan.layout().addWidget(self._build_spin_control(
            scan, self._limit_spin, "limit", "Max lines scanned", field_width,
        ))
        results_layout.addWidget(self._build_display_controls(results), 0, Qt.AlignmentFlag.AlignVCenter)
        results_layout.addWidget(context)
        return options

    @staticmethod
    def _build_option_group(parent: QWidget, title: str, object_name: str) -> QGroupBox:
        group = QGroupBox(parent)
        group.setObjectName(object_name)
        group.setAccessibleName(title)
        group.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(group)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)
        header = QHBoxLayout()
        header.setSpacing(9)
        heading = QLabel(title)
        heading.setObjectName("filterSectionTitle")
        header.addWidget(heading)
        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background: {THEME_COLORS['ui_field_border']};")
        header.addWidget(divider, 1)
        layout.addLayout(header)
        return group

    @staticmethod
    def _build_spin_control(
        parent: QWidget, spin: QSpinBox, name: str, title: str, width: int,
    ) -> QWidget:
        controls = QWidget(parent)
        controls.setObjectName(f"{name}ControlsGroup")
        layout = QVBoxLayout(controls)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        spin.setObjectName(f"{name}Spin")
        spin.setAccessibleName(title)
        spin.setFixedWidth(width)
        label = QLabel(title)
        label.setObjectName(f"{name}Label")
        label.setBuddy(spin)
        layout.addWidget(label)
        layout.addWidget(spin)
        return controls

    def _build_display_controls(self, parent: QWidget) -> QWidget:
        display_controls = QWidget(parent)
        display_controls.setObjectName("displayControlsGroup")
        display_controls.setMinimumWidth(132)
        display_layout = QVBoxLayout(display_controls)
        display_layout.setContentsMargins(0, 0, 0, 0)
        display_layout.setSpacing(8)

        self._combined_view = VisibleCheckBox("Combined view")
        self._combined_view.setObjectName("combinedViewCheck")
        self._combined_view.setProperty("islandIndicator", True)
        self._combined_view.setChecked(True)
        set_tip(self._combined_view, "Show all matches together in file order.")
        display_layout.addWidget(self._combined_view)

        self._separate_entries = VisibleCheckBox("Line spacing")
        self._separate_entries.setObjectName("separateEntriesCheck")
        self._separate_entries.setProperty("islandIndicator", True)
        self._separate_entries.setChecked(True)
        set_tip(self._separate_entries, "Add a gap between separate groups of lines.")
        display_layout.addWidget(self._separate_entries)
        return display_controls

    def _build_filter_header(self) -> QWidget:
        filter_header = QWidget(self)
        filter_header.setObjectName("filterHeader")
        header_layout = QHBoxLayout(filter_header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(12)
        self._tabs = self._build_filter_tabs(filter_header)
        header_layout.addWidget(self._tabs)
        header_layout.addStretch(1)
        self._exclusions_label = QLabel()
        self._exclusions_label.setObjectName("filterExclusions")
        header_layout.addWidget(self._exclusions_label)
        header_layout.addWidget(self._build_filter_actions(filter_header))
        return filter_header

    def _build_filter_tabs(self, parent: QWidget) -> QTabBar:
        tabs = QTabBar(parent)
        tabs.setObjectName("filterTabs")
        tabs.setAccessibleName("Filter editors")
        tabs.setDrawBase(False)
        tabs.setExpanding(False)
        self._tab_counts: list[QLabel] = []
        for title, keys, name in (
            ("Common patterns", PAIRED_PATTERN_KEYS + TEXT_PATTERN_KEYS, "toggleCommonButton"),
            ("Advanced patterns", ADVANCED_PATTERN_KEYS, "toggleAdvancedButton"),
            ("Text and Regex", (), ""),
        ):
            index = tabs.addTab(title)
            count = QLabel(tabs)
            count.setObjectName("filterTabCount")
            count.setContentsMargins(0, 0, 8, 0)
            if keys:
                toggle = PatternGroupCheckBox("", keys)
                toggle.setObjectName(name)
                toggle.setProperty("patternTabToggle", True)
                toggle.setAccessibleName(f"All {title.lower()}")
                set_tip(toggle, f"Select or clear all {title.lower()}", CHECK_PATH)
                toggle.clicked.connect(lambda _checked=False, keys=keys: self.toggle_patterns(keys))
                # Keep both slots installed so changing tabs never moves the labels.
                toggle.setFixedSize(26, 16)
                tabs.setTabButton(index, QTabBar.ButtonPosition.LeftSide, toggle)
                toggle.setVisible(index == tabs.currentIndex())
                self._tab_pattern_toggles.append(toggle)
                total = len(keys)
                width = 0
                for selected in range(total + 1):
                    count.setText(f"({selected}/{total})")
                    width = max(width, count.sizeHint().width())
                count.setFixedWidth(width)
                count.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            count.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            tabs.setTabButton(index, QTabBar.ButtonPosition.RightSide, count)
            self._tab_counts.append(count)
        return tabs

    def _build_filter_actions(self, parent: QWidget) -> QWidget:
        actions = QWidget(parent)
        actions_layout = QHBoxLayout(actions)
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setSpacing(0)
        self._options_tab = QPushButton("Options", actions)
        self._options_tab.setObjectName("optionsTab")
        self._options_tab.setCheckable(True)
        configure_action_button(self._options_tab)
        self._options_tab.clicked.connect(lambda: self._select_editor(3))
        actions_layout.addWidget(self._options_tab)
        self._analyze_cell = QFrame(actions)
        self._analyze_cell.setObjectName("analyzeCell")
        analyze_layout = QHBoxLayout(self._analyze_cell)
        analyze_layout.setContentsMargins(0, 0, 0, 0)
        analyze_layout.setSpacing(0)
        actions_layout.addWidget(self._analyze_cell)
        return actions

    def _build_common_patterns_page(self) -> QWidget:
        patterns = QWidget()
        patterns.setObjectName("commonPatternsPage")
        patterns_layout = QVBoxLayout(patterns)
        patterns_layout.setContentsMargins(12, 4, 0, 4)
        patterns_layout.setSpacing(10)
        pattern_groups = QHBoxLayout()
        pattern_groups.setSpacing(16)
        pattern_groups.addWidget(
            self._build_pattern_group(
                "Other matches",
                TEXT_PATTERN_KEYS,
                object_name="textPatternGroup",
                columns=4,
                toggle_object_name="toggleTextButton",
            ),
        )
        pattern_groups.addWidget(
            self._build_pattern_group(
                "Colon / regular matches",
                PAIRED_PATTERN_KEYS,
                object_name="pairedPatternGroup",
                columns=2,
                toggle_object_name="togglePairedButton",
            ),
            0,
            Qt.AlignmentFlag.AlignTop,
        )
        pattern_groups.addStretch(1)
        patterns_layout.addLayout(pattern_groups)
        return patterns

    def _build_advanced_patterns_page(self) -> QWidget:
        advanced = QWidget()
        advanced.setObjectName("advancedPatternsPage")
        advanced_layout = QHBoxLayout(advanced)
        advanced_layout.setContentsMargins(12, 4, 0, 4)
        advanced_layout.setSpacing(12)
        network_keys = (
            "connection_failures", "tls_certificates", "reachability_timeouts", "http_4xx", "http_5xx",
        )
        for title, keys, group_name, toggle_name in (
            ("Network", network_keys, "networkPatternGroup", "toggleNetworkButton"),
            ("Application", APPLICATION_PATTERN_KEYS, "applicationPatternGroup", "toggleApplicationButton"),
            ("Database", DATABASE_PATTERN_KEYS, "databasePatternGroup", "toggleDatabaseButton"),
            ("System", SYSTEM_RUNTIME_PATTERN_KEYS, "systemRuntimePatternGroup", "toggleSystemButton"),
        ):
            group = self._build_pattern_group(
                title, keys, object_name=group_name, columns=1, toggle_object_name=toggle_name,
            )
            advanced_layout.addWidget(group, 0, Qt.AlignmentFlag.AlignTop)
        advanced_layout.addStretch(1)
        return advanced

    def _build_custom_searches_page(self) -> QWidget:
        searches = QWidget()
        searches.setObjectName("customSearchesPage")
        searches_layout = QVBoxLayout(searches)
        searches_layout.setContentsMargins(12, 4, 0, 0)
        searches_layout.setSpacing(0)
        searches_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        columns = QHBoxLayout()
        columns.setSpacing(16)
        columns.addWidget(self._build_custom_pattern_group(), 1, Qt.AlignmentFlag.AlignTop)
        columns.addWidget(self._build_regex_pattern_group(), 1, Qt.AlignmentFlag.AlignTop)
        searches_layout.addLayout(columns)
        self._resize_handle = SearchListResizeHandle(searches)
        self._resize_handle.height_changed.connect(self._resize_search_lists)
        searches_layout.addWidget(self._resize_handle)
        searches_layout.addStretch(1)
        return searches

    def set_analysis_buttons(self, analyze: QPushButton, dropdown: QPushButton) -> None:
        for button in (analyze, dropdown):
            if button.parentWidget() is not self._analyze_cell:
                self._analyze_cell.layout().addWidget(button)
            button.show()

    def _select_editor(self, index: int) -> None:
        if index < 0:
            return
        self._pages.setCurrentIndex(index)
        options_active = index == 3
        self._options_tab.setChecked(options_active)
        if self._tabs.property("optionsActive") != options_active:
            self._tabs.setProperty("optionsActive", options_active)
            self._tabs.style().unpolish(self._tabs)
            self._tabs.style().polish(self._tabs)
            self._tabs.update()
        for tab_index, button in enumerate(self._tab_pattern_toggles):
            button.setVisible(tab_index == index)
        self._pages.updateGeometry()

    def _resize_search_lists(self, height: int) -> None:
        for pattern_list in (self._custom_pattern_list, self._regex_pattern_list):
            pattern_list.setFixedHeight(height)
        self._pages.updateGeometry()
        # Grow the containing layouts before another frame can paint compressed controls.
        layouts = []
        widget = self._pages.currentWidget()
        while widget is not None:
            if widget.layout() is not None:
                widget.layout().invalidate()
                layouts.append(widget.layout())
            widget = widget.parentWidget()
        for layout in reversed(layouts):
            layout.activate()

    def _update_summary(self) -> None:
        for index, toggle in enumerate(self._tab_pattern_toggles):
            selected = toggle.update_selection(self._pattern_checkboxes)
            total = len(toggle.pattern_keys)
            self._set_tab_count(index, f"({selected}/{total})", f"{selected} of {total} selected")
        for heading, keys in self._group_toggles:
            action = "Clear" if all(self._pattern_checkboxes[key].isChecked() for key in keys) else "Select"
            scope = heading.text().lower()
            if not scope.endswith("matches"):
                scope += " patterns"
            set_tip(heading, f"{action} all {scope}", CHECK_PATH if action == "Select" else MINUS_PATH)
        search_count = 0
        for pattern_list in (self._custom_pattern_list, self._regex_pattern_list):
            count = pattern_list.count()
            search_count += count
            empty = count == 0
            if pattern_list.property("empty") != empty:
                pattern_list.setProperty("empty", empty)
                pattern_list.style().unpolish(pattern_list)
                pattern_list.style().polish(pattern_list)
                pattern_list.update()
        enabled_items = (
            self._enabled_list_items(self._custom_pattern_list)
            + self._enabled_list_items(self._regex_pattern_list)
        )
        enabled_count = len(enabled_items)
        self._set_tab_count(2, f"({enabled_count}/{search_count})",
                            f"{enabled_count} of {search_count} searches enabled")
        excluded = sum(
            bool(item.data(EXCLUDE_ROLE)) for item in enabled_items
        )
        self._exclusions_label.setText(f"{excluded} exclusion{'s' if excluded != 1 else ''}")
        self._exclusions_label.setVisible(excluded > 0)
        self.filters_changed.emit()

    def _set_tab_count(self, index: int, text: str, description: str) -> None:
        label = self._tab_counts[index]
        if label.text() == text:
            return
        label.setText(text)
        label.adjustSize()
        title = self._tabs.tabText(index)
        # Refresh the tab's cached width after its count label changes.
        self._tabs.setTabText(index, title)
        self._tabs.setAccessibleTabName(index, f"{title}: {description}")

    def _build_custom_pattern_group(self) -> QGroupBox:
        (
            group,
            self._custom_heading,
            self._custom_pattern,
            self._custom_pattern_list,
        ) = self._build_list_search_group(
            title="Plain text matches",
            name="customPattern",
            placeholder="Enter text",
            add_handler=self.add_custom_pattern,
        )
        return group

    def _build_regex_pattern_group(self) -> QGroupBox:
        (
            group,
            self._regex_heading,
            self._regex_pattern,
            self._regex_pattern_list,
        ) = self._build_list_search_group(
            title="Regex matches",
            name="regexPattern",
            placeholder="Enter regex",
            add_handler=self.add_regex_pattern,
            presets=REGEX_PRESETS,
        )
        return group

    def _build_list_search_group(
        self,
        *,
        title: str,
        name: str,
        placeholder: str,
        add_handler: Callable[[], None],
        presets: tuple[tuple[str, str], ...] = (),
    ) -> tuple[QGroupBox, QLabel, QLineEdit, QListWidget]:
        group = BorderTitleGroupBox()
        group.setObjectName(f"{name}Group")
        group.setAccessibleName(title)
        group.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        layout = QVBoxLayout(group)
        layout.setContentsMargins(12, 2, 12, 12)
        layout.setSpacing(8)
        # Keep controls anchored while a smaller list height propagates to its parents.
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        heading = QLabel(title)
        heading.setObjectName("filterSectionTitle")
        header = QHBoxLayout()
        header.addWidget(heading, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addStretch(1)
        if presets:
            preset_button = self._build_preset_button(presets)
            header.addWidget(preset_button, 0, Qt.AlignmentFlag.AlignVCenter)
            group.set_border_widgets(heading, preset_button)
        else:
            group.set_border_widgets(heading)
        layout.addLayout(header)

        entry_row, input_box = self._build_pattern_entry(name, placeholder, add_handler)
        layout.addLayout(entry_row)
        pattern_list = self._build_pattern_list(name)
        layout.addWidget(pattern_list)
        layout.addStretch(1)
        return group, heading, input_box, pattern_list

    def _build_preset_button(self, presets: tuple[tuple[str, str], ...]) -> QPushButton:
        button = QPushButton("Add preset")
        configure_action_button(button)
        button.setObjectName("regexPresetButton")
        menu = QMenu(button)
        menu.setObjectName("regexPresetMenu")
        for label, expression in presets:
            action = menu.addAction(label)
            action.setData(expression)
            action.triggered.connect(
                lambda _checked=False, pattern=expression: self._add_regex_preset(pattern)
            )
        menu.aboutToShow.connect(lambda: self._update_regex_preset_menu(menu))
        button.setMenu(menu)
        return button

    @staticmethod
    def _build_pattern_entry(
        name: str, placeholder: str, add_handler: Callable[[], None],
    ) -> tuple[QHBoxLayout, QLineEdit]:
        entry_row = QHBoxLayout()
        entry_row.setSpacing(6)
        input_box = QLineEdit()
        input_box.setObjectName(name)
        InputContextMenu(input_box, undo=True, redo=True, cut=True)
        configure_clear_button(input_box)
        input_box.setPlaceholderText(placeholder)
        input_palette = input_box.palette()
        placeholder_color = input_palette.color(
            QPalette.ColorRole.PlaceholderText
        )
        placeholder_color.setAlpha(153)
        input_palette.setColor(
            QPalette.ColorRole.PlaceholderText,
            placeholder_color,
        )
        input_box.setPalette(input_palette)
        input_box.returnPressed.connect(add_handler)
        entry_row.addWidget(input_box)

        icon = menu_icon(PLUS_PATH, enabled_color=THEME_COLORS["ui_text"])
        add_button = QPushButton(icon, "Add")
        configure_action_button(add_button)
        add_button.setObjectName(f"{name}AddButton")
        add_button.clicked.connect(add_handler)
        entry_row.addWidget(add_button)
        return entry_row, input_box

    @staticmethod
    def _build_pattern_list(name: str) -> QListWidget:
        pattern_list = QListWidget()
        for scrollbar in (pattern_list.verticalScrollBar(), pattern_list.horizontalScrollBar()):
            ScrollbarContextMenu(scrollbar)
        pattern_list.setObjectName(f"{name}List")
        pattern_list.setSpacing(0)
        pattern_list.setUniformItemSizes(True)
        pattern_list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        pattern_list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        pattern_list.setStyleSheet(
            "QListWidget::item { margin: 0; padding: 0; }"
            "QListWidget::item:hover, QListWidget::item:selected {"
            " background: transparent; }"
        )
        pattern_list.setFixedHeight(SearchListResizeHandle.DEFAULT_LIST_HEIGHT)
        return pattern_list

    def _build_pattern_group(
        self,
        title: str,
        pattern_keys: tuple[str, ...],
        *,
        object_name: str,
        columns: int,
        toggle_object_name: str,
        rows_per_column: int | None = None,
    ) -> QGroupBox:
        group = BorderTitleGroupBox()
        group.setObjectName(object_name)
        group.setAccessibleName(title)
        group.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Preferred,
        )
        outer_layout = QVBoxLayout(group)
        outer_layout.setContentsMargins(12, 2, 12, 13)
        outer_layout.setSpacing(9)
        outer_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        heading = QPushButton(title)
        heading.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        heading.setCursor(Qt.CursorShape.PointingHandCursor)
        heading.setObjectName(toggle_object_name)
        heading.setProperty("patternGroupToggle", True)
        heading.clicked.connect(lambda: self.toggle_patterns(pattern_keys))
        self._group_toggles.append((heading, pattern_keys))
        group.set_border_widgets(heading)
        outer_layout.addWidget(heading, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignAbsolute)
        layout = QGridLayout()
        layout.setContentsMargins(8, 0, 0, 0)
        layout.setHorizontalSpacing(10)
        layout.setVerticalSpacing(4)
        layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        outer_layout.addLayout(layout)

        checkboxes = []
        for index, key in enumerate(pattern_keys):
            checkbox = VisibleCheckBox(self._pattern_control_label(key))
            checkbox.setObjectName(f"pattern_{key}")
            checkbox.setProperty("islandIndicator", True)
            checkbox.setChecked(key in DEFAULT_ENABLED_PATTERNS)
            checkbox.setSizePolicy(
                QSizePolicy.Policy.Fixed,
                QSizePolicy.Policy.Fixed,
            )
            self._pattern_checkboxes[key] = checkbox
            checkboxes.append(checkbox)
            if rows_per_column is None:
                row, column = divmod(index, columns)
            else:
                column, row = divmod(index, rows_per_column)
            layout.addWidget(
                checkbox,
                row,
                column,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
            )

        for column in range(columns):
            column_checkboxes = (
                checkboxes if rows_per_column is None
                else checkboxes[column * rows_per_column:(column + 1) * rows_per_column]
            )
            layout.setColumnMinimumWidth(
                column, max((checkbox.sizeHint().width() for checkbox in column_checkboxes), default=0),
            )

        return group

    @staticmethod
    def _pattern_control_label(key: str) -> str:
        """Return a concise GUI label without changing result headings."""

        if key == "http_4xx":
            return "HTTP 4xx"
        if key == "http_5xx":
            return "HTTP 5xx"
        if key in ADVANCED_PATTERN_KEYS:
            return PATTERN_PRESETS_BY_KEY[key].label
        return PATTERN_PRESETS_BY_KEY[key].label.capitalize()

    def pattern_drafts(self) -> tuple[str, str]:
        return self._custom_pattern.text(), self._regex_pattern.text()

    def set_pattern_drafts(self, custom: str, regex: str) -> None:
        self._custom_pattern.setText(custom)
        self._regex_pattern.setText(regex)

    def capture_snapshot(self) -> FilterSnapshot:
        """Capture committed filters, including disabled entries and their options."""
        self._context_spin.interpretText()
        self._limit_spin.interpretText()

        def entries(pattern_list: QListWidget) -> tuple[PatternSnapshot, ...]:
            return tuple(
                PatternSnapshot(
                    text=str(item.data(Qt.ItemDataRole.UserRole)),
                    enabled=not bool(item.data(DISABLED_ROLE)),
                    match_case=bool(item.data(MATCH_CASE_ROLE)),
                    exclude=bool(item.data(EXCLUDE_ROLE)),
                    exclusive=bool(item.data(EXCLUSIVE_ROLE)),
                    name=item.data(NAME_ROLE) or "",
                )
                for index in range(pattern_list.count())
                for item in (pattern_list.item(index),)
            )

        return FilterSnapshot(
            enabled_patterns=tuple(key for key in PATTERN_KEYS if self._pattern_checkboxes[key].isChecked()),
            custom_patterns=entries(self._custom_pattern_list),
            regex_patterns=entries(self._regex_pattern_list),
            context=self._context_spin.value(),
            max_lines_scanned=self._limit_spin.value(),
            combined_view=self._combined_view.isChecked(),
            separate_entries=self._separate_entries.isChecked(),
        )

    def restore_snapshot(self, snapshot: FilterSnapshot | dict) -> None:
        """Validate before replacing filters; leave drafts and navigation untouched."""
        if not isinstance(snapshot, FilterSnapshot):
            snapshot = FilterSnapshot.from_dict(snapshot)
        controls = (
            *self._pattern_checkboxes.values(), self._custom_pattern_list, self._regex_pattern_list,
            self._context_spin, self._limit_spin, self._combined_view, self._separate_entries,
        )
        blockers = [QSignalBlocker(control) for control in controls]
        try:
            for key, checkbox in self._pattern_checkboxes.items():
                checkbox.setChecked(key in snapshot.enabled_patterns)
            self._context_spin.setValue(snapshot.context)
            self._limit_spin.setValue(snapshot.max_lines_scanned)
            self._combined_view.setChecked(snapshot.combined_view)
            self._separate_entries.setChecked(snapshot.separate_entries)
            for pattern_list, entries in (
                (self._custom_pattern_list, snapshot.custom_patterns),
                (self._regex_pattern_list, snapshot.regex_patterns),
            ):
                pattern_list.clear()
                for entry in entries:
                    self._append_search_list_item(
                        pattern_list, entry.text,
                        enabled=entry.enabled, match_case=entry.match_case,
                        exclude=entry.exclude, exclusive=entry.exclusive,
                        name=entry.name,
                    )
        finally:
            for blocker in blockers:
                blocker.unblock()
        self._update_summary()

    def build_config(self, *, patterns_from: LogreaderConfig | None = None) -> LogreaderConfig:
        """Use this file's scan and display options, even when borrowing patterns."""
        self._limit_spin.interpretText()
        options = dict(
            context=self._context_spin.value(),
            max_lines_scanned=self._limit_spin.value(),
            separate_entries=self._separate_entries.isChecked(),
            combined_view=self._combined_view.isChecked(),
        )
        if patterns_from is not None:
            return replace(patterns_from, **options)
        custom_items = self._enabled_list_items(self._custom_pattern_list)
        regex_items = self._enabled_list_items(self._regex_pattern_list)
        return LogreaderConfig(
            **options,
            enabled_patterns=tuple(
                key
                for key in PATTERN_KEYS
                if self._pattern_checkboxes[key].isChecked()
            ),
            custom_patterns=tuple(str(item.data(Qt.ItemDataRole.UserRole)) for item in custom_items),
            custom_pattern_names=tuple(item.data(NAME_ROLE) or "" for item in custom_items),
            custom_pattern_match_case=tuple(
                bool(item.data(MATCH_CASE_ROLE)) for item in custom_items
            ),
            custom_pattern_exclude=tuple(
                bool(item.data(EXCLUDE_ROLE)) for item in custom_items
            ),
            custom_pattern_exclusive=tuple(
                bool(item.data(EXCLUSIVE_ROLE)) for item in custom_items
            ),
            regex_patterns=tuple(str(item.data(Qt.ItemDataRole.UserRole)) for item in regex_items),
            regex_pattern_names=tuple(item.data(NAME_ROLE) or "" for item in regex_items),
            regex_pattern_match_case=tuple(
                bool(item.data(MATCH_CASE_ROLE)) for item in regex_items
            ),
            regex_pattern_exclude=tuple(
                bool(item.data(EXCLUDE_ROLE)) for item in regex_items
            ),
            regex_pattern_exclusive=tuple(
                bool(item.data(EXCLUSIVE_ROLE)) for item in regex_items
            ),
        )

    def bind_result_keys(self) -> None:
        """Keep the analysis category attached to its row across later list changes."""
        for kind, items in (("custom", self._custom_pattern_list), ("regex", self._regex_pattern_list)):
            with QSignalBlocker(items):
                enabled_count = 0
                for index in range(items.count()):
                    item = items.item(index)
                    key = None
                    if not item.data(DISABLED_ROLE):
                        enabled_count += 1
                        key = f"{kind}_{enabled_count}"
                    item.setData(RESULT_KEY_ROLE, key)

    @staticmethod
    def _enabled_list_items(pattern_list: QListWidget) -> tuple[QListWidgetItem, ...]:
        return tuple(
            item for index in range(pattern_list.count())
            if not (item := pattern_list.item(index)).data(DISABLED_ROLE)
        )

    @staticmethod
    def _list_values(pattern_list: QListWidget) -> tuple[str, ...]:
        return tuple(
            str(
                pattern_list.item(index).data(Qt.ItemDataRole.UserRole)
            )
            for index in range(pattern_list.count())
        )

    def add_custom_pattern(self) -> None:
        """Commit the current custom-pattern draft to the filter list."""

        self._add_search_list_item(self._custom_pattern, self._custom_pattern_list)

    def add_regex_pattern(self) -> None:
        """Commit the current regex draft to the filter list."""

        self._add_search_list_item(self._regex_pattern, self._regex_pattern_list)

    def _add_search_list_item(
        self, input_box: QLineEdit, pattern_list: QListWidget, *, pattern: str | None = None,
    ) -> None:
        from_draft = pattern is None
        if from_draft:
            pattern = input_box.text().strip()
            if PatternEditor.has_line_break(pattern):
                input_box.setFocus()
                show_tip(input_box, (TipLine(PATTERN_LINE_ERROR, ERROR_PATH),))
                return
        if not pattern:
            return

        self._append_search_list_item(pattern_list, pattern)

        if from_draft:
            input_box.clear()
        input_box.setFocus()
        self._update_summary()

    def _append_search_list_item(
        self, pattern_list: QListWidget, pattern: str, *,
        enabled: bool = True, match_case: bool = False, exclude: bool = False, exclusive: bool = False,
        name: str = "",
    ) -> None:
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, pattern)
        item.setData(NAME_ROLE, name)
        item.setData(EXCLUSIVE_ROLE, exclusive)
        item.setData(EXCLUDE_ROLE, exclude)
        item.setData(MATCH_CASE_ROLE, match_case)
        item.setData(DISABLED_ROLE, not enabled)
        item.setSizeHint(QSize(0, 18))
        pattern_list.addItem(item)
        self._set_search_list_item_widget(item)

    def _set_search_list_item_widget(self, item: QListWidgetItem) -> None:
        pattern_list = item.listWidget()
        row = SearchPatternRow(item, is_regex=pattern_list is self._regex_pattern_list)
        row.customContextMenuRequested.connect(lambda position: self._show_pattern_menu(row, position))
        remove = self.remove_regex_pattern if row.is_regex else self.remove_custom_pattern
        row.remove_button.clicked.connect(lambda: remove(item))
        previous = pattern_list.itemWidget(item)
        if previous is not None:
            previous.hide()
        pattern_list.setItemWidget(item, row)

    def _edit_pattern(self, row: SearchPatternRow) -> None:
        dialog = PatternEditDialog(row.pattern, is_regex=row.is_regex, parent=self, name=row.label)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            pattern = dialog.pattern()
            if pattern == row.pattern:
                return
            item = row.item
            item.setData(RESULT_KEY_ROLE, None)
            if row.is_regex and pattern in REGEX_PRESET_NAMES:
                item.setData(NAME_ROLE, "")
            item.setData(Qt.ItemDataRole.UserRole, pattern)
            self._set_search_list_item_widget(item)
        finally:
            dialog.deleteLater()

    def _rename_pattern(self, row: SearchPatternRow) -> None:
        def save(name: str) -> None:
            name = "" if name == row.pattern else name
            validate_pattern_name(name)
            item = row.item
            if name == (item.data(NAME_ROLE) or ""):
                return
            item.setData(NAME_ROLE, name)
            self._set_search_list_item_widget(item)
            if key := item.data(RESULT_KEY_ROLE):
                self.result_label_changed.emit(key, pattern_result_label(row.pattern, name, is_regex=row.is_regex))

        dialog = NameDialog(self, "Rename pattern", "pattern", save, initial_name=row.label, allow_empty=True,
                            field_title="Display name", width=482)
        context = QVBoxLayout()
        context.setSpacing(5)
        context.addWidget(dialog_label(_pattern_heading(row.is_regex), "heading"))
        context.addWidget(TextBlock(row.pattern, "code", lines=3))
        dialog.body_layout.insertLayout(0, context)
        dialog.name_input.setPlaceholderText(row.pattern)
        dialog.body_layout.addWidget(dialog_label("Leave the name blank to use the pattern itself.", "detail"))
        dialog.buttons.button(QDialogButtonBox.StandardButton.Save).setText("Rename")
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def _show_pattern_menu(self, row: SearchPatternRow, position: QPoint) -> None:
        item = row.item
        menu = SearchPatternMenu(row)
        disabled = bool(item.data(DISABLED_ROLE))
        modes = QActionGroup(menu)
        for label, role in (("Normal", None), ("Exclusive", EXCLUSIVE_ROLE), ("Exclude", EXCLUDE_ROLE)):
            action = menu.addAction(label)
            modes.addAction(action)
            action.setData(role)
            action.setCheckable(True)
            action.setChecked(bool(item.data(role)) if role is not None else not (
                item.data(EXCLUSIVE_ROLE) or item.data(EXCLUDE_ROLE)
            ))
            action.setEnabled(not disabled)
            _mode_tip(action, role)
        modes.triggered.connect(lambda action: row.update_mode(action.data(), True))
        menu.addSeparator()
        case_action = menu.addAction("Case sensitive")
        case_action.setObjectName("caseSensitive")
        case_action.setCheckable(True)
        case_action.setChecked(bool(item.data(MATCH_CASE_ROLE)))
        case_action.setEnabled(not disabled)
        case_action.toggled.connect(lambda checked: row.update_mode(MATCH_CASE_ROLE, checked))
        menu.addSeparator()
        requested = None

        def request(callback) -> None:
            nonlocal requested
            requested = callback

        edit_action = menu.addAction("Edit…")
        edit_action.setObjectName("editPattern")
        edit_action.triggered.connect(lambda: request(self._edit_pattern))
        if not row.preset_name:
            rename_action = menu.addAction("Rename…")
            rename_action.setObjectName("renamePattern")
            rename_action.triggered.connect(lambda: request(self._rename_pattern))
        enabled_action = menu.addAction("Enable" if disabled else "Disable")
        enabled_action.setObjectName("enablePattern" if disabled else "disablePattern")

        def toggle_enabled() -> None:
            disabled = not bool(item.data(DISABLED_ROLE))
            row.update_mode(DISABLED_ROLE, disabled)
            for action in (*modes.actions(), case_action):
                action.setEnabled(not disabled)
            enabled_action.setText("Enable" if disabled else "Disable")
            enabled_action.setObjectName("enablePattern" if disabled else "disablePattern")

        enabled_action.triggered.connect(toggle_enabled)
        row.set_context_target(True)
        try:
            menu.exec(row.mapToGlobal(position))
        finally:
            row.set_context_target(False)
            menu.deleteLater()
        if requested is not None:
            requested(row)

    def _update_regex_preset_menu(self, menu: QMenu) -> None:
        expressions = set(self._list_values(self._regex_pattern_list))
        for action in menu.actions():
            action.setEnabled(action.data() not in expressions)

    def _add_regex_preset(self, pattern: str) -> None:
        if pattern in self._list_values(self._regex_pattern_list):
            return
        self._add_search_list_item(self._regex_pattern, self._regex_pattern_list, pattern=pattern)

    def remove_custom_pattern(self, item: QListWidgetItem) -> None:
        """Remove one committed custom pattern from the filter list."""

        self._remove_search_list_item(self._custom_pattern_list, item)

    def remove_regex_pattern(self, item: QListWidgetItem) -> None:
        """Remove one committed regex from the filter list."""

        self._remove_search_list_item(self._regex_pattern_list, item)

    def _remove_search_list_item(
        self,
        pattern_list: QListWidget,
        item: QListWidgetItem,
    ) -> None:
        row = pattern_list.row(item)
        if row < 0:
            return

        item_widget = pattern_list.itemWidget(item)
        pattern_list.removeItemWidget(item)
        pattern_list.takeItem(row)
        if item_widget is not None:
            item_widget.deleteLater()
        self._update_summary()
        QTimer.singleShot(0, pattern_list, lambda: self._refresh_search_list_hover(pattern_list))

    @staticmethod
    def _refresh_search_list_hover(pattern_list: QListWidget) -> None:
        # Deletion moves rows under a stationary pointer without a new enter event.
        pattern_list.doItemsLayout()
        position = QCursor.pos()
        target = QApplication.widgetAt(position)
        for index in range(pattern_list.count()):
            row = pattern_list.itemWidget(pattern_list.item(index))
            row._hovered = target is row or (target is not None and row.isAncestorOf(target))
            row._update_hover()
        # Newly revealed buttons also need their hit-test hover state refreshed.
        target = QApplication.widgetAt(position)
        if isinstance(target, QPushButton) and pattern_list.isAncestorOf(target):
            QApplication.sendEvent(target, QMouseEvent(
                QEvent.Type.MouseMove, QPointF(target.mapFromGlobal(position)),
                QPointF(target.window().mapFromGlobal(position)), QPointF(position),
                Qt.MouseButton.NoButton, QApplication.mouseButtons(), QApplication.keyboardModifiers(),
            ))

    def toggle_patterns(self, pattern_keys: tuple[str, ...]) -> None:
        """Toggle every checkbox in one pattern category as a unit."""

        enable_all = not all(
            self._pattern_checkboxes[key].isChecked() for key in pattern_keys
        )
        for key in pattern_keys:
            checkbox = self._pattern_checkboxes[key]
            with QSignalBlocker(checkbox):
                checkbox.setChecked(enable_all)
        self._update_summary()
