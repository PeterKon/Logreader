"""Compact display index over logical result rows and structural rows."""
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass

from logreader.core import COMBINED_CATEGORY_KEY, ResultLine

from .result_formatting import CategoryLabel, result_label, summary_operations


@dataclass(frozen=True, slots=True)
class Fragment:
    text: str
    role: str
    bold: bool
    pattern_key: str | None


@dataclass
class Decoration:
    fragments: list
    kind: str = "structure"
    last: bool = False

    @property
    def text(self) -> str:
        return "".join(fragment.text for fragment in self.fragments)


class PresentationModel:
    """Index source runs and structural rows without expanding every source row."""

    def __init__(self, model, config, *, defer=False, header_operations=()):
        self._excerpt_gap = Decoration((), "gap")
        self.header_operations = header_operations
        self.logical = model
        self.config = config
        self.ready = False
        self.max_source_line = model.max_source_line
        self.row_count = 0
        self.starts, self.runs = [], []
        self.source_starts, self.display_starts = [], []
        self._section_rows = []
        self.match_labels: dict[str, str] = {}
        self.pinned_start = 0
        self._label_fragments = {}
        if not defer:
            for _ in self.prepare():
                pass

    def prepare(self):
        if self.ready:
            return
        model, config = self.logical, self.config
        if not model.ready:
            raise ValueError("Prepare the logical results before indexing display rows")
        self.row_count = 0
        self.starts.clear()
        self.runs.clear()
        self.source_starts.clear()
        self.display_starts.clear()
        self._section_rows.clear()
        self.match_labels.clear()
        self._label_fragments.clear()
        self._decorations(self.header_operations)
        summary_start = len(self.runs)
        self._decorations(summary_operations(model.analysis, config), "summary")
        if len(self.runs) > summary_start:
            self.runs[-1].last = True
        # A fixed summary replaces the leading counts and their blank separator.
        # Always keep any scan-limit warning at the start of the report accessible.
        if not self.header_operations and self.match_labels:
            self.pinned_start = next(
                (row for row, entry in enumerate(self.runs)
                 if entry.fragments and entry.fragments[0].role == "summary_subheading"),
                self.row_count + 1,
            )
        for section in model.sections:
            presentation = section.presentation
            if presentation.key == COMBINED_CATEGORY_KEY:
                self._decorations([("\n", "body", False)])
            else:
                self._decorations([("\n", "heading", True), CategoryLabel(presentation.key, "heading"),
                                   (presentation.heading("") + "\n\n", "heading", True)])
            for index, excerpt in enumerate(presentation.excerpts):
                if index == 0:
                    self._section_rows.append(self.row_count)
                self.source_starts.append(section.row_starts[index])
                self.display_starts.append(self.row_count)
                self._append(section.row_starts[index], len(excerpt.lines))
                if config.separate_entries and index < len(presentation.excerpts) - 1:
                    self._append(Decoration([], "gap"))
                yield None
        self._append(Decoration([]))  # Full renderer's final empty block.
        self.ready = True

    def _append(self, run, count=1):
        if isinstance(run, Decoration) and run.kind == "gap":
            run = self._excerpt_gap
        self.starts.append(self.row_count)
        self.runs.append(run)
        self.row_count += count

    def _decorations(self, operations, kind="structure"):
        fragments = []
        for operation in operations:
            key = None
            if isinstance(operation, CategoryLabel):
                if operation.key.startswith(("custom_", "regex_")):
                    self._label_fragments.setdefault(operation.key, []).append(
                        (self.row_count, len(fragments), operation)
                    )
                name = result_label(operation.key, self.config)
                if operation.count:
                    key = operation.key
                    self.match_labels[key] = name
                pieces = operation.fragments(name)
            else:
                pieces = (operation,)
            for text, role, bold in pieces:
                parts = text.split("\n")
                for index, part in enumerate(parts):
                    if part:
                        fragments.append(Fragment(part, role, bold, key))
                    if index < len(parts) - 1:
                        self._append(Decoration(fragments, kind))
                        fragments = []
        if fragments:
            self._append(Decoration(fragments, kind))

    def rename_category(self, key, name):
        # Keep display row addresses stable for selections, bookmarks and the sparse loader.
        changed = []
        for row, index, label in self._label_fragments.get(key, ()):
            if label.role == "hit_count":
                self.match_labels[key] = name
            fragments = self.entry(row).fragments
            replacement = Fragment(*label.fragment(name), fragments[index].pattern_key)
            if fragments[index] != replacement:
                fragments[index] = replacement
                changed.append(row)
        return changed

    def entry(self, row):
        index = bisect_right(self.starts, row) - 1
        run = self.runs[index]
        return run + row - self.starts[index] if isinstance(run, int) else run

    def display_row(self, logical_row):
        index = bisect_right(self.source_starts, logical_row) - 1
        return self.display_starts[index] + logical_row - self.source_starts[index]

    def gaps_before(self, row):
        if not self.config.separate_entries:
            return 0
        # Every excerpt except the first in a section has a separator.
        return bisect_right(self.display_starts, row) - bisect_right(self._section_rows, row)

    def line(self, row):
        entry = self.entry(row)
        if isinstance(entry, int):
            return self.logical.line(entry)
        return ResultLine(0, entry.text)

    def _iter_rows(self) -> Iterator[ResultLine | Decoration]:
        lines = self.logical.iter_lines()
        for i, run in enumerate(self.runs):
            if isinstance(run, int):
                for _ in range(self.starts[i], self.starts[i + 1]):
                    yield next(lines)
            else:
                yield run

    def iter_texts(self):
        return (entry.text for entry in self._iter_rows())

    def export_lines(self) -> Iterator[str]:
        # Only custom labels can change while the report is being written.
        labels = {row: self.entry(row).text for entries in self._label_fragments.values() for row, _, _ in entries}
        width = len(str(self.max_source_line))

        def report():
            for row, line in enumerate(self._iter_rows()):
                if isinstance(line, ResultLine):
                    marker = ">" if line.is_match else " "
                    yield f"{marker} {line.number:>{width}} | {line.text}"
                elif row < self.row_count - 1:
                    text = labels[row] if row in labels else line.text
                    yield text.replace("\u00a0", " ")

        return report()

    def resolve(self, location):
        row = self.logical.resolve(location)
        return self.display_row(row) if row is not None else None
