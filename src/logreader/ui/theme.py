"""Theme colors and small visual helpers for the Logreader interface."""

from functools import cache
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton, QToolButton, QWidget

from ..appearance import DEFAULT_FONT_FAMILY, FONT_PRESETS

THEME_COLORS = {
    # Keep the controls area visibly raised above the results well, with its
    # nested islands another step lighter.
    "ui_canvas": "#202b38",
    "ui_caption": "#1A262E",
    "ui_surface": "#202b38",
    "ui_island": "#2f3e50",
    "ui_field": "#202b38",
    "ui_viewer_field": "#16202c",
    "ui_viewer_check_border": "#788ba0",
    "ui_border": "#344255",
    "ui_field_border": "#405167",
    "ui_border_strong": "#53657a",
    "ui_text": "#e6edf3",
    "ui_menu_text": "#c5cdd5",
    "ui_menu_divider": "#485d70",
    "ui_menu_number": "#b9c9d6",
    "ui_muted": "#9aa7b5",
    "ui_pattern_heading": "#96b8da",
    "ui_accent": "#79c0ff",
    "ui_file_changed": "#ff7b72",
    "ui_play_fill": "#365775",
    "ui_exclusive": "#7ee787",
    "ui_excluded": "#ff7b72",
    "ui_button": "#263445",
    "ui_button_hover": "#32445a",
    "ui_button_hover_on_selected": "#3b4f66",
    "ui_button_pressed": "#1d2937",
    "ui_open_tab": "#384b60",
    "ui_primary": "#1f6feb",
    "ui_primary_hover": "#185fc7",
    "ui_disabled": "#151d27",
    "ui_disabled_text": "#778392",
    "background": "#0d1117",
    "body": "#d8dee9",
    "border": "#30363d",
    "summary_background": "#263445",
    "summary_border": "#344255",
    "summary_heading": "#e6edf3",
    "summary_subheading": "#c5cdd5",
    "summary_unmatched": "#b1bfcd",
    "summary_hover": "#32445a",
    "summary_pressed": "#3d526b",
    "summary_active": "#203c55",
    "selection": "#264f78",
    "search_current": "#f2cc60",
    "bookmark": "#403719",
    "bookmark_hover": "#2c3c4f",
    "bookmark_pressed": "#425973",
    "bookmark_selected": "#35495f",
    "bookmark_accent": "#efc15c",
    "bookmark_action": "#b3c3d5",
    "bookmark_related": "#272617",
    "bookmark_marker": "#d6b65a",
    "bookmark_text": "#e6edf3",
    "bookmark_source_text": "#a4b5c8",
    "bookmark_note": "#e0be68",
    "bookmark_related_marker": "#827444",
    "muted": "#8b949e",
    "scrollbar_track": "#161b22",
    "scrollbar_handle": "#6e7681",
    "scrollbar_handle_hover": "#8b949e",
    "heading": "#d2a8ff",
    "match": "#ff7b72",
    "matched_text": "#7ee787",
    "line_number": "#79c0ff",
    "hit_count": "#a9d1f0",
    "limit_notice": "#79c0ff",
    "warning": "#c47c7c",
}


_RESULT_DIVIDER_HEIGHT = 21


@cache
def register_viewer_fonts() -> None:
    directory = Path(__file__).resolve().parents[1] / "assets" / "fonts"
    for name in (
        "Go-Mono.ttf", "Go-Mono-Bold.ttf",
        "MonaspaceXenon-Regular.otf", "MonaspaceXenon-Light.otf", "MonaspaceXenon-Bold.otf",
        "CourierLogline-Regular.ttf", "CourierLogline-Bold.ttf",
        "CourierPrime-Regular.ttf", "CourierPrime-Bold.ttf",
        "CourierPrimeSans-Regular.ttf", "CourierPrimeSans-Bold.ttf",
        "Cousine-Regular.ttf", "Cousine-Bold.ttf",
        "GoogleSansCode-Variable.ttf",
        "Inconsolata-Variable.ttf",
        "SourceCodePro-Regular.ttf", "SourceCodePro-Bold.ttf",
    ):
        QFontDatabase.addApplicationFont(str(directory / name))


def viewer_font_available(family: str) -> bool:
    if family == "Monaspace Xenon Light":
        return "Light" in QFontDatabase.styles("Monaspace Xenon")
    return QFontDatabase.hasFamily(family)


def viewer_font_preset(font: QFont) -> str:
    family = font.family()
    if family == "Monaspace Xenon" and font.weight() == QFont.Weight.Light:
        return "Monaspace Xenon Light"
    return family if family in FONT_PRESETS else DEFAULT_FONT_FAMILY


def viewer_font(family: str = DEFAULT_FONT_FAMILY, points: float | None = None) -> QFont:
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    if viewer_font_available(family):
        if family == "Monaspace Xenon Light":
            font.setFamily("Monaspace Xenon")
            font.setWeight(QFont.Weight.Light)
        else:
            font.setFamily(family)
    elif QFontDatabase.hasFamily(DEFAULT_FONT_FAMILY):
        font.setFamily(DEFAULT_FONT_FAMILY)
    font.setPointSizeF(FONT_PRESETS[family] if points is None else points)
    if family in ("Courier Prime", "Courier Prime Sans") and font.pointSizeF() == 9:
        # Use 14 px rows at 96 dpi and preserve the original column width.
        width = QFontMetricsF(font).horizontalAdvance("0")
        if family == "Courier Prime Sans":
            if hasattr(QFont.StyleStrategy, "PreferTypoLineMetrics"):  # Qt 6.8+
                font.setStyleStrategy(font.styleStrategy() | QFont.StyleStrategy.PreferTypoLineMetrics)
            font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
        else:
            font.setHintingPreference(QFont.HintingPreference.PreferVerticalHinting)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, width - QFontMetricsF(font).horizontalAdvance("0"))
    return font


def paint_result_divider(painter: QPainter, x: int) -> None:
    device = painter.device()
    scale = device.devicePixelRatioF()
    width = max(1, int(scale)) / scale
    top = (device.height() - _RESULT_DIVIDER_HEIGHT) // 2
    color = QColor(THEME_COLORS["bookmark_text"])
    color.setAlphaF(0.29)
    painter.fillRect(QRectF(x, top, width, _RESULT_DIVIDER_HEIGHT), color)


class ResultRowHeading(QLabel):
    def __init__(self, text: str, parent: QWidget) -> None:
        super().__init__(text, parent)
        self.setMinimumHeight(_RESULT_DIVIDER_HEIGHT)
        self.setIndent(0)
        self.setStyleSheet(
            f"color: {THEME_COLORS['summary_heading']}; font-weight: bold; padding: 0 13px 1px 0;"
        )

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        paint_result_divider(painter, self.width() - 1)
        painter.end()


def configure_action_button(button: QPushButton) -> None:
    """Keep native hover feedback and keyboard access without sticky click focus."""
    button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    button.clicked.connect(button.clearFocus)


def paint_selection_bar(painter: QPainter, bounds: QRect) -> None:
    inset = bounds.height() // 5
    bar = QPainterPath()
    bar.addRoundedRect(bounds.left() + 6, bounds.top() + inset, 3, bounds.height() - 2 * inset, 1.5, 1.5)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.fillPath(bar, QColor(THEME_COLORS["ui_accent"]))


def paint_checkmark(painter, indicator, *, enabled=True, partial=False, color="#ffffff") -> None:
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    ink = QColor(color if enabled else THEME_COLORS["ui_disabled_text"])
    painter.setPen(QPen(ink, 2.0, Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    if partial:
        painter.drawLine(QPointF(indicator.left() + 4, indicator.center().y()),
                         QPointF(indicator.right() - 4, indicator.center().y()))
        return
    corner = QPointF(indicator.left() + 6.5, indicator.bottom() - 3.5)
    painter.drawLine(QPointF(indicator.left() + 3.5, indicator.center().y()), corner)
    painter.drawLine(corner, QPointF(indicator.right() - 3, indicator.top() + 3.5))


def analyze_icon() -> QIcon:
    icon = QIcon()
    path = QPainterPath(QPointF(5, 5))
    path.cubicTo(5, 3.46, 6.67, 2.50, 8.008, 3.272)
    path.lineTo(20.005, 10.27)
    path.cubicTo(21.34, 11.04, 21.34, 12.96, 20.008, 13.728)
    path.lineTo(8.008, 20.728)
    path.cubicTo(6.67, 21.50, 5, 20.54, 5, 19)
    path.closeSubpath()
    for mode, outline, fill in (
        (QIcon.Mode.Normal, "ui_accent", "ui_play_fill"),
        (QIcon.Mode.Disabled, "ui_disabled_text", "ui_border"),
    ):
        for scale in (1, 2, 3):
            pixmap = QPixmap(16 * scale, 16 * scale)
            pixmap.setDevicePixelRatio(scale)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.scale(16 / 24, 16 / 24)
            painter.setPen(QPen(QColor(THEME_COLORS[outline]), 2,
                                Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                                Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(QColor(THEME_COLORS[fill]))
            painter.drawPath(path)
            painter.end()
            icon.addPixmap(pixmap, mode)
    return icon


def diagonal_resize_icon(*, contract: bool = False) -> QIcon:
    tip, tail = (1.5, 6.5) if contract else (6.5, 1.5)
    arrow = QPainterPath()
    arrow.moveTo(tail, -tip)
    arrow.lineTo(tip, -tip)
    arrow.lineTo(tip, -tail)
    arrow.moveTo(tip, -tip)
    arrow.lineTo(tail, -tail)

    icon = QIcon()
    for scale in (1, 2, 3):
        pixmap = QPixmap(18 * scale, 18 * scale)
        pixmap.setDevicePixelRatio(scale)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(THEME_COLORS["ui_menu_text"]), 1.5, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.translate(9, 9)
        painter.drawPath(arrow)
        painter.rotate(180)
        painter.drawPath(arrow)
        painter.end()
        icon.addPixmap(pixmap)
    return icon


def configure_clear_button(line_edit: QLineEdit) -> None:
    """Enable a line edit's clear action with a high-contrast white glyph."""

    line_edit.setClearButtonEnabled(True)
    clear_button = line_edit.findChild(QToolButton)
    if clear_button is None:
        return

    icon_size = QSize(12, 12)
    icon_pixmap = QPixmap(icon_size)
    icon_pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(icon_pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor("#ffffff"), 1.75)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.drawLine(QPointF(2.5, 2.5), QPointF(9.5, 9.5))
    painter.drawLine(QPointF(9.5, 2.5), QPointF(2.5, 9.5))
    painter.end()

    clear_button.setObjectName(f"{line_edit.objectName()}ClearButton")
    clear_button.setIcon(QIcon(icon_pixmap))
    clear_button.setIconSize(icon_size)
