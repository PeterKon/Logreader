"""Local application data folders and atomic file writes."""

import json
import os
from collections.abc import Iterable
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QIODevice, QSaveFile, QStandardPaths


def data_directory(folder: str, override_variable: str) -> Path:
    override = os.environ.get(override_variable)
    if override is not None:
        if not override.strip():
            raise ValueError(f"{override_variable} cannot be empty")
        return Path(override).expanduser().resolve()
    location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    if not location:
        raise ValueError("Could not locate the application data folder")
    return Path(location) / "Logreader" / folder


def write_chunks(path: Path, chunks: Iterable[bytes]) -> None:
    output = QSaveFile(str(path))
    try:
        if not output.open(QIODevice.OpenModeFlag.WriteOnly):
            raise OSError(output.errorString())
        for chunk in chunks:
            if output.write(chunk) != len(chunk):
                message = output.errorString()
                output.cancelWriting()
                raise OSError(message)
        if not output.commit():
            raise OSError(output.errorString())
    finally:
        # Release the handle before cleaning up a staging directory on Windows,
        # including when an exception traceback still references this frame.
        del output


def write_json(path: Path, data: dict, *, overwrite: bool = True) -> None:
    payload = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    if overwrite:
        write_chunks(path, (payload,))
        return
    # QSaveFile replaces its target. For a new name, publish the complete file
    # without replacing a file created by another writer in the meantime.
    with TemporaryDirectory(dir=path.parent) as staging:
        staged = Path(staging) / "new"
        write_chunks(staged, (payload,))
        if os.name == "nt":
            staged.rename(path)  # On Windows rename fails if the target exists.
        else:
            os.link(staged, path)
