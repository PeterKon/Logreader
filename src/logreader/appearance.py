"""Default reading appearance for newly opened files."""

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from sys import float_info

from .filter_snapshot import object_fields
from .local_storage import data_directory, write_json

DEFAULT_FONT_FAMILY = "Courier Logline"
FONT_GROUPS = {
    "Serif": {
        DEFAULT_FONT_FAMILY: 9,
        "Courier New": 9,
        "Courier Prime": 9,
        "Go Mono": 9,
        "Monaspace Xenon": 9,
        "Monaspace Xenon Light": 8.5,
    },
    "Sans serif": {
        "Consolas": 9,
        "Courier Prime Sans": 9,
        "Cousine": 9,
        "Google Sans Code": 8.5,
        "Inconsolata": 10,
        "Source Code Pro": 8.5,
    },
}
FONT_PRESETS = {family: points for group in FONT_GROUPS.values() for family, points in group.items()}


def size_after_font_change(points: float, old_family: str, new_family: str) -> float:
    # Each zoom step adds one point to the selected preset.
    return max(1.0, FONT_PRESETS[new_family] + (points - FONT_PRESETS[old_family]))


@dataclass(frozen=True, slots=True)
class AppearanceSettings:
    font_size_points: float = FONT_PRESETS[DEFAULT_FONT_FAMILY]
    line_wrapping: bool = False
    font_family: str = DEFAULT_FONT_FAMILY

    def __post_init__(self) -> None:
        if type(self.font_size_points) not in (float, int) or not 0 < self.font_size_points <= float_info.max:
            raise ValueError("Zoom must be a positive, finite font size")
        if type(self.line_wrapping) is not bool:
            raise ValueError("Line wrapping must be true or false")
        if not isinstance(self.font_family, str) or self.font_family not in FONT_PRESETS:
            raise ValueError("Unknown viewer font")

    def with_font(self, family: str) -> "AppearanceSettings":
        points = size_after_font_change(self.font_size_points, self.font_family, family)
        return AppearanceSettings(points, self.line_wrapping, family)


def default_appearance_path() -> Path:
    return data_directory("", "LOGREADER_SETTINGS_DIR") / "default-appearance.json"


def load_default_appearance() -> AppearanceSettings | None:
    try:
        contents = default_appearance_path().read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    try:
        data = json.loads(contents)
    except RecursionError as error:
        raise ValueError("Default appearance is too deeply nested") from error
    fields = {"version", "font_size_points", "line_wrapping"}
    if isinstance(data, dict) and data.get("version") == 2:
        fields.add("font_family")
    data = object_fields(data, fields, "Appearance")
    version = data.pop("version")
    if type(version) is not int or version not in (1, 2):
        raise ValueError("Unsupported default appearance version")
    # Version 1 and retired font presets previously used Courier New.
    if version == 1 or data["font_family"] in ("Cascadia Mono", "Lucida Sans Typewriter"):
        data["font_family"] = "Courier New"
    return AppearanceSettings(**data)


def save_default_appearance(settings: AppearanceSettings) -> None:
    write_json(default_appearance_path(), {"version": 2, **asdict(settings)})
