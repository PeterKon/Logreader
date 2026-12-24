"""Check the paths of loaded snapshots without blocking the window."""

from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Signal, Slot


class FileCheckSignals(QObject):
    finished = Signal(object)


class FileCheck(QRunnable):
    def __init__(self, paths: dict[str, Path]) -> None:
        super().__init__()
        self.paths = paths
        self.signals = FileCheckSignals()

    @Slot()
    def run(self) -> None:
        results = {}
        for snapshot_id, path in self.paths.items():
            try:
                results[snapshot_id] = path.stat()
            except OSError:
                results[snapshot_id] = None
        self.signals.finished.emit(results)
