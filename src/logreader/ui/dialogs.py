from collections.abc import Callable

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPen, QTransform
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizeGrip,
    QVBoxLayout,
    QWidget,
)

from .app_icon import application_icon
from .dialog_icons import ALERT_PATH
from .dialog_widgets import (
    CONTENT_STYLE,
    DiagnosticText,
    FieldError,
    TextBlock,
    divider,
    label,
    target_row,
)
from .menu_icons import DOWN_PATH, FILE_PATH, NAME_TAG_PATH, menu_icon
from .theme import THEME_COLORS as C
from .widgets.input_menus import InputContextMenu
from .widgets.menu_style import MenuTheme

Button = QDialogButtonBox.StandardButton

COMPACT_DIALOG_STYLE = f"""
QDialog {{ background: transparent; color: {C['ui_text']}; }}
QFrame#compactDialogFrame {{
    background: {C['ui_canvas']}; border: 1px solid {C['ui_border_strong']};
    border-radius: 8px;
}}
QWidget#compactDialogCaption {{
    background: transparent; border-bottom: 1px solid {C['ui_border']};
}}
QLabel {{ color: {C['ui_text']}; background: transparent; border: none; }}
QLabel#compactDialogTitle {{ font-size: 17px; font-weight: 600; }}
QLabel[secondary="true"] {{ color: {C['ui_muted']}; }}
QLineEdit, QPlainTextEdit {{
    color: {C['ui_text']}; background: #131c26;
    border: 1px solid {C['ui_border_strong']}; border-radius: 4px;
    padding: 8px 10px; selection-background-color: {C['selection']};
    selection-color: {C['ui_text']};
}}
QLineEdit:focus, QPlainTextEdit:focus {{ border-color: {C['ui_border_strong']}; }}
QPushButton {{
    color: {C['ui_text']}; background: {C['ui_button']};
    border: 1px solid {C['ui_border_strong']}; border-radius: 5px;
    min-width: 58px; min-height: 18px; padding: 7px 10px;
}}
QPushButton:hover {{ background: {C['ui_button_hover']}; }}
QPushButton:pressed {{ background: {C['ui_button_pressed']}; }}
QPushButton:focus {{ border-color: {C['ui_border_strong']}; }}
QPushButton[primary="true"] {{ background: {C['ui_primary']}; border-color: {C['ui_primary']}; color: #ffffff; }}
QPushButton[primary="true"]:hover {{ background: {C['ui_primary_hover']}; }}
QPushButton[destructive="true"] {{ background: #a52e35; border-color: #a52e35; color: #ffffff; }}
QPushButton[destructive="true"]:hover {{ background: #bd353b; }}
QPushButton[primary="true"]:focus {{ border-color: {C['ui_primary']}; }}
QPushButton[destructive="true"]:focus {{ border-color: #a52e35; }}
QPushButton#compactDialogClose {{
    background: transparent; color: {C['ui_menu_text']}; border: none; border-radius: 5px;
    min-width: 0; min-height: 0; padding: 0;
}}
QPushButton#compactDialogClose:hover {{ background: {C['ui_button_hover']}; }}
QPushButton#compactDialogClose:focus {{ border: none; }}
QDialogButtonBox {{ button-layout: 3; }}
QScrollBar:vertical {{ background: #19232f; width: 12px; margin: 2px; border: none; }}
QScrollBar::handle:vertical {{ background: #718297; min-height: 24px; border-radius: 3px; }}
QScrollBar::handle:vertical:hover {{ background: #98a8ba; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; border: none; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
"""


class DialogCloseButton(QPushButton):
    def paintEvent(self, event):  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(self.palette().buttonText().color(), 1.2))
        center = self.rect().center()
        painter.drawLine(center.x() - 4, center.y() - 4, center.x() + 4, center.y() + 4)
        painter.drawLine(center.x() + 4, center.y() - 4, center.x() - 4, center.y() + 4)


class _ResizeHandle(QWidget):
    def __init__(self, dialog, edges, cursor):
        super().__init__(dialog)
        self.edges = edges
        self.setCursor(cursor)

    def fit_border(self, width, height):
        border = 5
        x, w = border, width - 2 * border
        y, h = border, height - 2 * border
        if self.edges & Qt.Edge.LeftEdge:
            x, w = 0, border
        elif self.edges & Qt.Edge.RightEdge:
            x, w = width - border, border
        if self.edges & Qt.Edge.TopEdge:
            y, h = 0, border
        elif self.edges & Qt.Edge.BottomEdge:
            y, h = height - border, border
        self.setGeometry(x, y, w, h)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.window().windowHandle().startSystemResize(self.edges):
            event.accept()
            return
        super().mousePressEvent(event)


class CompactDialog(QDialog):
    def __init__(self, title, parent=None, *, icon=None, resizable=False):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self._menu_theme = MenuTheme(self)
        self.setWindowTitle(title)
        self.setWindowIcon(application_icon())
        font = self.font()
        font.setPointSizeF(max(10, font.pointSizeF()))
        self.setFont(font)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(COMPACT_DIALOG_STYLE)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.frame = QFrame(self)
        self.frame.setObjectName("compactDialogFrame")
        root.addWidget(self.frame)
        frame_layout = QVBoxLayout(self.frame)
        frame_layout.setContentsMargins(0, 0, 0, 0)
        frame_layout.setSpacing(0)
        self.caption = self._build_caption(title, icon)
        frame_layout.addWidget(self.caption)
        frame_layout.addWidget(self._build_body(), 1)
        self.buttons = self._build_buttons()
        frame_layout.addWidget(self.buttons)

        self._resize_handles = self._build_resize_handles() if resizable else []
        self.grip = QSizeGrip(self) if resizable else None
        self.caption.installEventFilter(self)
        self.frame.setStyleSheet(f"""
            QFrame#compactDialogFrame {{ background: {C['ui_caption']}; }}
            QLabel#compactDialogTitle {{ font-size: 17px; }}
            QPushButton#compactDialogClose {{ padding: 0; }}
        """)

    def _build_caption(self, title: str, icon) -> QWidget:
        caption = QWidget(self.frame)
        caption.setObjectName("compactDialogCaption")
        caption.setFixedHeight(48)
        caption_layout = QHBoxLayout(caption)
        caption_layout.setContentsMargins(21, 0, 12, 0)
        caption_layout.setSpacing(10)
        self.caption_icon = QLabel(caption)
        self.caption_icon.setFixedSize(20, 20)
        self.caption_icon.setScaledContents(True)
        if isinstance(icon, QPainterPath):
            icon = menu_icon(icon, enabled_color=C["ui_text"], stroke_width=1.3)
        self.caption_icon.setPixmap((icon or self.windowIcon()).pixmap(QSize(16, 16), 3))
        caption_layout.addWidget(self.caption_icon)
        self.title_label = QLabel(title, caption)
        self.title_label.setObjectName("compactDialogTitle")
        self.title_label.setTextFormat(Qt.TextFormat.PlainText)
        caption_layout.addWidget(self.title_label, 1)
        self.windowTitleChanged.connect(self.title_label.setText)
        for widget in (self.caption_icon, self.title_label):
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.close_button = DialogCloseButton(caption)
        self.close_button.setObjectName("compactDialogClose")
        self.close_button.setAccessibleName("Close")
        self.close_button.setFixedSize(30, 30)
        self.close_button.setAutoDefault(False)
        self.close_button.clicked.connect(self.reject)
        caption_layout.addWidget(self.close_button)
        return caption

    def _build_body(self) -> QWidget:
        body = QWidget(self.frame)
        body.setObjectName("dialogBody")
        self.body_layout = QVBoxLayout(body)
        self.body_layout.setContentsMargins(14, 14, 14, 14)
        self.body_layout.setSpacing(12)
        return body

    def _build_buttons(self) -> QDialogButtonBox:
        buttons = QDialogButtonBox(self.frame)
        buttons.setContentsMargins(14, 0, 14, 14)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        return buttons

    def _build_resize_handles(self) -> list[_ResizeHandle]:
        left, right = Qt.Edge.LeftEdge, Qt.Edge.RightEdge
        top, bottom = Qt.Edge.TopEdge, Qt.Edge.BottomEdge
        shape = Qt.CursorShape
        return [_ResizeHandle(self, edges, cursor) for edges, cursor in (
            (left, shape.SizeHorCursor), (right, shape.SizeHorCursor),
            (top, shape.SizeVerCursor), (bottom, shape.SizeVerCursor),
            (top | left, shape.SizeFDiagCursor), (bottom | right, shape.SizeFDiagCursor),
            (top | right, shape.SizeBDiagCursor), (bottom | left, shape.SizeBDiagCursor),
        )]

    def show_and_activate(self) -> None:
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()

    def set_buttons(self, buttons, *, default, destructive=None, primary=None):
        if primary is None and destructive is None:
            primary = default
        self.buttons.setStandardButtons(buttons)
        for button in self.buttons.buttons():
            button.setAutoDefault(False)
            standard = self.buttons.standardButton(button)
            button.setProperty("primary", standard == primary)
            button.setProperty("destructive", standard == destructive)
            button.style().unpolish(button)
            button.style().polish(button)
        self.buttons.button(default).setDefault(True)

    def fit_content(self):
        self.ensurePolished()
        # Account for newly hidden details before the next Qt layout pass.
        for nested in (self.body_layout, self.frame.layout(), self.layout()):
            nested.invalidate()
            nested.activate()
        layout = self.layout()
        height = layout.totalHeightForWidth(self.width())
        self.resize(self.width(), height if height >= 0 else layout.sizeHint().height())

    def eventFilter(self, watched, event):  # noqa: N802
        if (watched is self.caption and event.type() == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.LeftButton):
            handle = self.windowHandle()
            if handle is not None:
                return handle.startSystemMove()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        for handle in self._resize_handles:
            handle.fit_border(self.width(), self.height())
        if self.grip is not None:
            self.grip.setGeometry(self.width() - 13, self.height() - 13, 12, 12)
            self.grip.raise_()


ACTION_STYLE = CONTENT_STYLE + f"""
QWidget#dialogBody {{ background: {C['ui_canvas']}; }}
QLineEdit, QPlainTextEdit {{ font-size: 14px; padding: 8px 10px; }}
QLineEdit {{ min-height: 19px; }}
QLineEdit:read-only {{ background: {C['ui_caption']}; color: {C['ui_menu_text']}; }}
QLineEdit[invalid="true"], QPlainTextEdit[invalid="true"] {{ border-color: {C['ui_excluded']}; }}
QDialogButtonBox {{
    background: {C['ui_canvas']}; border-top: 1px solid {C['ui_border']};
    border-bottom-left-radius: 7px; border-bottom-right-radius: 7px;
}}
QDialogButtonBox QPushButton {{ min-height: 33px; padding: 0 10px; font-size: 13px; }}
QPushButton[primary="true"], QPushButton[destructive="true"] {{ min-width: 66px; font-weight: 600; }}
QDialogButtonBox QPushButton:focus {{ border-color: {C['ui_accent']}; }}
QPushButton#detailsToggle {{
    color: {C['ui_accent']}; background: transparent; border: none; padding: 0 6px;
}}
QPushButton#detailsToggle:hover, QPushButton#detailsToggle:focus {{ background: {C['ui_button']}; }}
"""


class ActionDialog(CompactDialog):
    def __init__(self, title, parent, icon, *, resizable=False):
        super().__init__(title, parent, icon=icon, resizable=resizable)
        self.frame.setStyleSheet(self.frame.styleSheet() + ACTION_STYLE)
        self.body_layout.parentWidget().setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.body_layout.setContentsMargins(20, 18, 20, 20)
        self.body_layout.setSpacing(14)
        self.buttons.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.buttons.setContentsMargins(18, 13, 18, 12)
        self.buttons.layout().setSpacing(8)

    def showEvent(self, event):
        super().showEvent(event)
        if self.grip is None:
            self.fit_content()

    def add_summary(self, rows):
        self.body_layout.addWidget(divider())
        grid = QGridLayout()
        grid.setVerticalSpacing(9)
        grid.setHorizontalSpacing(12)
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 4)
        for index, (key, value) in enumerate(rows):
            grid.addWidget(label(key, "detail"), index, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(label(value, "secondary", wrap=True), index, 1)
        self.body_layout.addLayout(grid)

    def add_name_field(self, title: str, initial_name: str) -> QLineEdit:
        field = QLineEdit(initial_name)
        field.setAccessibleName(title)
        heading = label(title, "heading")
        heading.setBuddy(field)
        column = QVBoxLayout()
        column.setSpacing(8)
        column.addWidget(heading)
        column.addWidget(field)
        self.body_layout.addLayout(column)
        field.selectAll()
        field.setFocus()
        return field


class NameDialog(ActionDialog):
    def __init__(
        self, parent: QWidget, title: str, subject: str, save: Callable[[str], bool | None], *,
        icon=NAME_TAG_PATH, initial_name: str = "", allow_empty: bool = False,
        field_title: str = "", width: int = 446,
    ) -> None:
        super().__init__(title, parent, icon)
        self._subject = subject
        self._save = save
        self._allow_empty = allow_empty
        self.setObjectName(f"{subject}NameDialog")
        self.setFixedWidth(width)
        self.name_input = self.add_name_field(field_title or f"{subject.capitalize()} name", initial_name)
        self.name_input.setObjectName(f"{subject}NameInput")
        InputContextMenu(self.name_input, undo=True, redo=True, cut=True)
        self.feedback = FieldError(self.name_input)
        self.error_label = self.feedback.label
        self.feedback.setObjectName(f"{subject}NameError")
        self.body_layout.addWidget(self.feedback)
        self.name_input.textChanged.connect(self._clear_error)
        self.set_buttons(Button.Save | Button.Cancel, default=Button.Save)

    def _clear_error(self):
        if not self.feedback.isHidden() and not self.name_input.isReadOnly():
            self.feedback.clear()
            self.fit_content()

    def show_error(self, error):
        self.feedback.set_message(str(error), invalid=isinstance(error, ValueError))

    def accept(self) -> None:
        if self.name_input.isReadOnly():
            return
        name = self.name_input.text().strip()
        if not name and not self._allow_empty:
            self.feedback.set_message(f"Enter a {self._subject} name.")
        else:
            try:
                saved = self._save(name)
            except (ValueError, OSError) as error:
                self.show_error(error)
            else:
                if saved is not False:
                    super().accept()
                return
        self.fit_content()
        if not self.name_input.isReadOnly():
            self.name_input.setFocus()


class ConfirmationDialog(ActionDialog):
    def __init__(
        self, parent, title, action, *, icon, target, target_icon, detail="", message="", rows=(),
        consequence="", destructive=True, cancel=Button.No, width=456,
    ):
        super().__init__(title, parent, icon)
        self.setFixedWidth(width)
        self.target = TextBlock(target, "strong")
        self.body_layout.addLayout(target_row(target_icon, self.target, detail))
        self.message = TextBlock(message) if message else None
        if self.message is not None:
            self.body_layout.addWidget(self.message)
        if rows:
            self.add_summary(rows)
        if consequence:
            self.body_layout.addWidget(label(consequence, wrap=True))
        self.set_buttons(
            Button.Yes | cancel, default=cancel,
            destructive=Button.Yes if destructive else None, primary=None if destructive else Button.Yes,
        )
        self.buttons.button(Button.Yes).setText(action)
        self.buttons.button(cancel).setText("Cancel")
        self.buttons.button(cancel).setFocus()


def confirm_action(parent: QWidget, title: str, action: str, **options) -> bool:
    prompt = ConfirmationDialog(parent, title, action, **options)
    try:
        return prompt.exec() == QDialog.DialogCode.Accepted
    finally:
        prompt.deleteLater()


class AlertDialog(ActionDialog):
    def __init__(self, parent, title):
        super().__init__(title, parent, menu_icon(ALERT_PATH, enabled_color=C["ui_excluded"], stroke_width=1.3))
        self.set_buttons(Button.Ok, default=Button.Ok)
        self.buttons.button(Button.Ok).setFocus()


class WarningDialog(AlertDialog):
    def __init__(
        self, parent, title, message, *, subject="", icon=FILE_PATH, advice="", details=True,
    ):
        super().__init__(parent, title)
        self.setFixedWidth(500)
        if subject:
            self.subject = TextBlock(subject, "subject")
            self.body_layout.addLayout(target_row(icon, self.subject))
        self.message = label(advice or message, wrap=True)
        self.message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.body_layout.addWidget(self.message)
        if advice and details and message:
            self.rule = divider()
            self.details = DiagnosticText(message)
            self.body_layout.addWidget(self.rule)
            self.body_layout.addWidget(self.details)
            self.toggle = QPushButton()
            self.toggle.setObjectName("detailsToggle")
            self.toggle.setAutoDefault(False)
            self.toggle.setCheckable(True)
            self.toggle.toggled.connect(self._show_details)
            self.buttons.addButton(self.toggle, QDialogButtonBox.ButtonRole.ResetRole)
            self.setTabOrder(self.buttons.button(Button.Ok), self.toggle)
            self._show_details(False)

    def _show_details(self, visible):
        self.rule.setVisible(visible)
        self.details.setVisible(visible)
        self.toggle.setText("Hide details" if visible else "Show details")
        arrow = QTransform().translate(0, 14).scale(1, -1).map(DOWN_PATH) if visible else DOWN_PATH
        self.toggle.setIcon(menu_icon(arrow, enabled_color=C["ui_accent"], stroke_width=1.25))
        if self.isVisible():
            self.fit_content()


def show_warning(parent, title, message, **options):
    dialog = WarningDialog(parent, title, message, **options)
    try:
        dialog.exec()
    finally:
        dialog.deleteLater()
