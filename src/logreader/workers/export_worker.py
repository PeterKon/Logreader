"""Stream a prepared text report to disk without blocking the viewer."""

from collections.abc import Iterable, Iterator
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from ..local_storage import write_chunks


def _encode_lines(lines: Iterable[str]) -> Iterator[bytes]:
    buffer = bytearray()
    for line in lines:
        buffer.extend(line.encode("utf-8"))
        buffer.extend(b"\n")
        if len(buffer) >= 64 * 1024:
            yield bytes(buffer)
            buffer.clear()
    if buffer:
        yield bytes(buffer)


class ExportSignals(QObject):
    finished = Signal(str)


class ExportWorker(QRunnable):
    def __init__(self, path: Path, lines: Iterable[str]):
        super().__init__()
        self.path = path
        self.lines = lines
        self.signals = ExportSignals()

    @Slot()
    def run(self):
        error = ""
        try:
            write_chunks(self.path, _encode_lines(self.lines))
        except Exception as exc:
            error = str(exc) or type(exc).__name__
        finally:
            self.lines = ()
            self.signals.finished.emit(error)
