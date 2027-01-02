"""Local application data folders and atomic file writes."""

import json
import os
from collections.abc import Iterable
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep

from PySide6.QtCore import QFileDevice, QIODevice, QSaveFile, QStandardPaths


class _RenameError(OSError):
    pass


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
            if os.name == "nt" and output.error() == QFileDevice.FileError.RenameError:
                raise _RenameError(output.errorString())
            raise OSError(output.errorString())
    finally:
        # Release the handle before cleaning up a staging directory on Windows,
        # including when an exception traceback still references this frame.
        del output


def write_json(path: Path, data: dict, *, overwrite: bool = True) -> None:
    payload = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    if overwrite:
        # Windows can briefly lock the previous settings file during rapid
        # changes. Only retry atomic JSON replacements, starting at 1 ms.
        for attempt in range(7):
            try:
                write_chunks(path, (payload,))
                return
            except _RenameError:
                sleep(0.001 * 2**attempt)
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
