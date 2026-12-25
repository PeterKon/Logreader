"""Mouse controls illustrated in the shortcut reference."""

from enum import Enum

from PySide6.QtCore import QRectF
from PySide6.QtGui import QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget

from .theme import THEME_COLORS as C


class MouseGesture(Enum):
    FORWARD = "Mouse Forward"
    BACK = "Mouse Back"
    WHEEL_UP = "Wheel up"
    WHEEL_DOWN = "Wheel down"


class MouseDiagram(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(218)
        self._renderer = QSvgRenderer(self)

    def show_gesture(self, gesture: MouseGesture):
        self.setAccessibleName(gesture.value)
        self._renderer.load(_mouse_svg(gesture).encode())
        self.update()

    def paintEvent(self, event):  # noqa: N802
        width = min(342, self.width() - 22)
        height = width * 202 / 330
        bounds = QRectF((self.width() - width) / 2, (self.height() - height) / 2, width, height)
        painter = QPainter(self)
        self._renderer.render(painter, bounds)


def _mouse_svg(gesture: MouseGesture) -> str:
    edge, accent = C["ui_border_strong"], C["ui_accent"]
    forward = accent if gesture is MouseGesture.FORWARD else edge
    back = accent if gesture is MouseGesture.BACK else edge
    wheel = accent if gesture in (MouseGesture.WHEEL_UP, MouseGesture.WHEEL_DOWN) else edge
    arrow = {
        MouseGesture.WHEEL_UP: "M165 31V12M159.5 17.5 165 12l5.5 5.5",
        MouseGesture.WHEEL_DOWN: "M165 78V97M159.5 91.5 165 97l5.5-5.5",
    }.get(gesture)

    def label(color, x, y, text, anchor="end"):
        ink = accent if color == accent else C["ui_menu_number"]
        weight = 600 if color == accent else 500
        return f'<text x="{x}" y="{y}" text-anchor="{anchor}" fill="{ink}" font-weight="{weight}">{text}</text>'

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 330 202"
        stroke-linecap="round" stroke-linejoin="round" font-family="Segoe UI" font-size="14">
        <path d="M110 86C110 37 126 15 165 15C205 15 220 39 220 86L222 119Q222 187 165 187T108 119Z"
              fill="{C['ui_caption']}" stroke="{edge}" stroke-width="1.4"/>
        <path d="M114 88Q114 21 165 21Q216 21 216 88L217 122C217 162 201 182 165 182C129 182 113 162 113 122Z"
              fill="{C['ui_button']}" stroke="{C['ui_border']}"/>
        <path d="M115 80Q115 21 163 21V80Q140 77 115 87Z M215 80Q215 21 167 21V80Q190 77 215 87Z"
              fill="{C['ui_island']}" stroke="{edge}"/>
        <path d="M114 90Q163 74 216 90" fill="none" stroke="{C['ui_caption']}" stroke-width="2"/>
        <rect x="155" y="32" width="20" height="42" rx="10" fill="{C['ui_caption']}" stroke="{edge}"/>
        <path d="M111 69Q107 69 106 73L105 88Q105 91 110 91L111 69Z" fill="{forward}"
              stroke="{accent if forward == accent else C['ui_muted']}"/>
        <path d="M109 97Q105 97 104.8 100L104.5 114Q104.5 118 108 118L109 97Z" fill="{back}"
              stroke="{accent if back == accent else C['ui_muted']}"/>
        <rect x="159" y="36" width="12" height="34" rx="6" fill="{wheel}"
              stroke="{accent if wheel == accent else C['ui_muted']}"/>
        <path d="M162 45H168M162 50H168M162 55H168M162 60H168" stroke="{C['ui_caption']}" stroke-width="1.35"/>
        <g fill="none" stroke-width="1.2">
            <path d="M102 80H95L83 68H76" stroke="{forward}"/>
            <path d="M101 108H95L83 120H76" stroke="{back}"/>
            <path d="M176 52H237L249 40H260" stroke="{wheel}"/>
            <path d="{arrow or ''}" stroke="{accent}" stroke-width="2"/>
        </g>
        {label(forward, 68, 72.5, "Forward")}
        {label(back, 68, 124.5, "Back")}
        {label(wheel, 268, 44.5, "Wheel", "start")}
    </svg>"""
