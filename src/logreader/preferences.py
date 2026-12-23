"""Application preferences shared by all tabs."""

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from .filter_snapshot import object_fields
from .local_storage import data_directory, write_json


@dataclass(frozen=True, slots=True)
class Preferences:
    analyze_on_open: bool = False
    reopen_previous_session: bool = False
    remember_recent_files: bool = True


def preferences_path() -> Path:
    return data_directory("", "LOGREADER_SETTINGS_DIR") / "preferences.json"


def load_preferences() -> Preferences:
    try:
        contents = preferences_path().read_text(encoding="utf-8")
    except FileNotFoundError:
        return Preferences()
    try:
        data = object_fields(json.loads(contents), {"version", *asdict(Preferences())}, "Preferences")
    except RecursionError as error:
        raise ValueError("Preferences are too deeply nested") from error
    version = data.pop("version")
    if type(version) is not int or version != 1:
        raise ValueError(f"Unsupported preferences version: {version!r}")
    if any(type(value) is not bool for value in data.values()):
        raise ValueError("Preferences must be true or false")
    return Preferences(**data)


def save_preferences(preferences: Preferences) -> None:
    write_json(preferences_path(), {"version": 1, **asdict(preferences)})
