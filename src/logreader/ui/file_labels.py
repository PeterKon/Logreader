import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from os.path import commonprefix
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics

_SEPARATOR = re.compile(r"[._/\\ -]")


def file_label(path: Path, paths: Sequence[Path]) -> str:
    peers = [other for other in paths if other != path and other.name.casefold() == path.name.casefold()]
    if not peers:
        return path.name
    for depth in range(1, len(path.parent.parts) + 1):
        suffix = Path(*path.parent.parts[-depth:])
        if all(suffix != Path(*peer.parent.parts[-depth:]) for peer in peers):
            break
    return f"{path.name} - {suffix}"


@dataclass(frozen=True)
class TabLabel:
    text: str
    detail_start: int
    difference: int  # First character beyond the longest prefix shared with another tab.
    word: str
    qualifier: str = ""

    def shortened(self, metrics: QFontMetrics, width: int, status: str) -> str:
        measure = metrics.horizontalAdvance
        detail = self.text[self.detail_start:]
        if self.qualifier:
            # Two files can share both a prefix and a shortened folder, e.g. api and auth on node-0.
            short_key = self.word[self.difference - self.detail_start:]
            for key in (self.word, short_key):
                compact = f"{self.qualifier}…{key}"
                if measure(compact) <= width:
                    return compact + status if measure(compact + status) <= width else compact
            prefix = metrics.elidedText(self.qualifier + "…", Qt.ElideRight, width - measure(short_key))
            if prefix and prefix != "…":
                return prefix + short_key
        if measure(self.word + status) > width:
            status = ""
        available = width - measure(status)
        if measure(detail) <= available:
            prefix = self.text[:self.detail_start]
            separator = " - " if prefix.endswith(" - ") else ""
            space = available - measure(separator + detail)
            if space < measure("…"):
                return detail + status
            lead = metrics.elidedText(prefix.removesuffix(separator), Qt.ElideRight, space)
            if lead.endswith("…"):
                # End on a whole part of the shared prefix when possible.
                boundary = max((m.start() for m in _SEPARATOR.finditer(prefix, 0, len(lead))), default=0)
                lead = prefix[:boundary] + "…"
            return lead + separator + detail + status
        if measure(self.word) <= available:
            clipped = metrics.elidedText(detail, Qt.ElideRight, available)
            return (clipped if len(clipped) > len(self.word) + 2 else self.word) + status
        # Keep the differing character even inside a long, unbroken word.
        tail = self.text[self.difference:]
        if measure("…" + tail) <= available:
            return metrics.elidedText(self.text, Qt.ElideLeft, available)
        return metrics.elidedText(tail, Qt.ElideRight, available)


def _tab_label(text: str, peers: Sequence[str], folder_start: int = 0) -> TabLabel:
    folded = text.casefold()
    others = [other.casefold() for other in peers if other != text]
    shared = max((len(commonprefix((folded, other))) for other in others), default=0)
    difference = min(shared, len(text) - 1)
    if difference > folder_start and _SEPARATOR.match(text, difference):
        # Keep "1" for 1.log vs 10.log, but include the next word for 1.log vs 1-results.txt.
        prefix = folded[:difference]
        if not any(other.startswith(prefix) and _SEPARATOR.match(other, difference) for other in others):
            difference -= 1
    start = folder_start or max((m.end() for m in _SEPARATOR.finditer(text, 0, difference)), default=0)
    end = _SEPARATOR.search(text, difference + 1)
    return TabLabel(text, start, difference, text[start:end.start()] if end else text[start:])


def tab_labels(paths: Sequence[Path]) -> list[TabLabel]:
    texts = [file_label(path, paths) for path in paths]
    result = []
    groups: dict[str, list[int]] = {}
    for index, (path, text) in enumerate(zip(paths, texts, strict=True)):
        folder_start = len(path.name) + len(" - ") if text != path.name else 0
        label = _tab_label(text, texts, folder_start)
        result.append(label)
        groups.setdefault(label.word.casefold(), []).append(index)
    for indices in groups.values():
        if len(indices) > 1:
            peers = [texts[i] for i in indices]
            for i in indices:
                qualifier = _tab_label(texts[i], peers).word
                result[i] = replace(result[i], qualifier=qualifier)
    return result
