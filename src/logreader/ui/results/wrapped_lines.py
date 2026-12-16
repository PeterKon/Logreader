"""Visual line offsets for a partially laid out, wrapped document."""

from array import array
from bisect import bisect_right
from itertools import accumulate, islice
from time import perf_counter

from PySide6.QtGui import QTextLayout

from logreader.search_storage import BlockSet, utf16_length


class WrappedLines:
    # Store offsets only for pages with wrapping. A Fenwick tree of page
    # totals keeps both seeking and correcting a measured row logarithmic.
    PAGE = 256
    _single = range(PAGE + 1)
    # Bound speculative work independently of file size. The normal loader
    # remains the only path that touches the editor's native document.
    _max_candidates = 512
    _max_characters = 1 << 20
    _max_row = 1 << 17

    def __init__(self, presentation, geometry, columns):
        self.geometry = geometry
        self.columns = max(1, columns)
        self.rows = presentation.row_count
        self.total = self.rows
        self._texts = presentation.iter_texts()
        self._scanned = 0
        self._pages = {}
        self._tree = array("q", [0]) * ((self.rows + self.PAGE - 1) // self.PAGE + 1)
        self._pending = {}
        self._measured = BlockSet()
        self._breaks = {}
        self.estimated_hits = set()
        self.hit_revision = 0
        self.revision = 0
        self._candidates = []
        self._work = None
        self._refined = {}

    def start(self, row):
        page, offset = divmod(row, self.PAGE)
        position = page * self.PAGE + self._pages.get(page, self._single)[offset]
        while page:
            position += self._tree[page]
            page &= page - 1
        return position

    def count(self, row):
        page, offset = divmod(row, self.PAGE)
        starts = self._pages.get(page, self._single)
        return starts[offset + 1] - starts[offset]

    def locate(self, position):
        """Return the display row and zero-based visual line inside it."""
        page = 0
        step = 1 << (len(self._tree).bit_length() - 1)
        while step:
            target = page + step
            if target < len(self._tree):
                length = step * self.PAGE + self._tree[target]
                if length <= position:
                    position -= length
                    page = target
            step >>= 1
        starts = self._pages.get(page, self._single)
        offset = bisect_right(starts, position) - 1
        return page * self.PAGE + offset, position - starts[offset]

    def _replace(self, page, counts):
        starts = array("Q", accumulate(counts, initial=0))
        delta = starts[-1] - self._pages.get(page, self._single)[len(counts)]
        self._pages[page] = starts
        self.total += delta
        self.revision += 1
        page += 1
        while delta and page < len(self._tree):
            self._tree[page] += delta
            page += page & -page

    def measure(self, row, block):
        if row in self._measured and row not in self.estimated_hits:
            return
        self._measured.add(row)
        layout = block.layout()
        count = layout.lineCount()
        # Ordinary scrolling only needs the count. Collect native breakpoints
        # for rows whose search pips actually depend on the hit column.
        if row in self.estimated_hits or row in self._breaks:
            if count > 1:
                self._remember_breaks(row, layout, count)
            else:
                self.estimated_hits.discard(row)
                self._breaks.pop(row, None)
        self._record_count(row, count)

    def _remember_breaks(self, row, layout, count):
        # Keep UTF-16 breakpoints independently of the evictable QTextLayout.
        # Bound native calls even for a single multi-megabyte line.
        stride = max(1, (count + 4095) // 4096)
        starts = array("I", (layout.lineAt(i).textStart() for i in range(stride, count, stride)))
        if row in self.estimated_hits or (row in self._breaks and self._breaks[row] != (starts, stride)):
            self.estimated_hits.discard(row)
            self.hit_revision += 1
        self._breaks[row] = starts, stride

    def _record_count(self, row, count):
        # Keep published offsets fixed while dragging.
        if count != self.count(row):
            self._pending.setdefault(row // self.PAGE, {})[row % self.PAGE] = count

    def breaks(self, row, editor):
        if row in self._breaks:
            return self._breaks[row]
        if row in self._measured:
            block = editor._block(row)
            count = self.count(row)
            if block.isValid() and block.layout().lineCount() == count:
                self._remember_breaks(row, block.layout(), count)
                return self._breaks[row]
        self.estimated_hits.add(row)
        return None

    def commit(self):
        for page, corrections in self._pending.items():
            starts = self._pages.get(page, self._single)
            size = min(self.PAGE, self.rows - page * self.PAGE)
            counts = [corrections.get(i, starts[i + 1] - starts[i]) for i in range(size)]
            self._replace(page, counts)
        self._pending.clear()

    @property
    def complete(self):
        return self._scanned == self.rows

    def estimate(self):
        # Only inspect the immutable strings. Never load a source range or
        # shape offscreen text just to set the scrollbar range.
        deadline = perf_counter() + .002
        columns = self.columns
        threshold = columns * max(1, self.rows // 4096)
        while not self.complete:
            page = self._scanned // self.PAGE
            texts = list(islice(self._texts, self.PAGE))
            if max(map(len, texts)) > columns:
                counts = [1] * len(texts)
                for i, text in enumerate(texts):
                    row = self._scanned + i
                    if row in self._measured:
                        counts[i] = self.count(row)
                    elif (size := len(text)) > columns:
                        # A prefix followed by an unbroken payload wraps before
                        # the payload, even when the first line has room left.
                        first = text.rfind(" ", 0, columns + 1) + 1 or columns
                        counts[i] = 1 + (size - first + columns - 1) // columns
                        if threshold < size <= self._max_row:
                            self._candidates.append((size, row))
                if len(self._candidates) > self._max_candidates:
                    self._candidates.sort(reverse=True)
                    del self._candidates[self._max_candidates:]
                self._replace(page, counts)
            self._scanned += len(texts)
            if perf_counter() >= deadline:
                break
        if self.complete:
            self._texts = None
            # With many similar short wraps, individual corrections are
            # subpixel. Reserve the limited layout budget for longer rows.
            if len(self._candidates) == self._max_candidates:
                cutoff = columns * max(2, self.total // 4096)
                self._candidates = [(n, row) for n, row in self._candidates if n > cutoff]

    @property
    def refining(self):
        return self.complete and bool(self._candidates)

    @property
    def settled(self):
        return self.complete and not self._candidates

    def refine(self, editor):
        if self._work is None:
            option = editor.document().defaultTextOption()
            option.setWrapMode(editor.wordWrapMode())
            width = self.geometry[0] - 2 * editor.document().documentMargin()
            self._work = self._measure_rows(self._candidates, self._measured, editor.presentation,
                                            editor.document().defaultFont(), option, width, editor._formats["match"])
        deadline = perf_counter() + .002
        for result in self._work:
            if result is not None:
                row, starts = result
                self._refined[row] = starts
            if perf_counter() >= deadline:
                return
        # One publication for the batch. Foreground navigation may already
        # have supplied native measurements during an earlier turn.
        for row, starts in self._refined.items():
            if row not in self._measured:
                if starts:
                    self._breaks[row] = starts, 1
                self._record_count(row, len(starts) + 1)
        self._work = None
        self._refined.clear()
        self._candidates.clear()

    @classmethod
    def _measure_rows(cls, candidates, measured, presentation, font, option, width, bold):
        remaining = cls._max_characters
        for size, row in sorted(candidates, reverse=True):
            if row in measured or size > remaining:
                continue
            entry = presentation.entry(row)
            if not isinstance(entry, int):
                continue
            line = presentation.line(row)
            if len(line.match_spans) > 256:
                continue
            remaining -= size
            layout = QTextLayout(line.text, font)
            layout.setTextOption(option)
            formats = []
            last = column = 0
            for span in line.match_spans:
                fmt = QTextLayout.FormatRange()
                fmt.start = column + utf16_length(line.text[last:span.start])
                fmt.length = utf16_length(line.text[span.start:span.end])
                fmt.format = bold
                formats.append(fmt)
                last, column = span.end, fmt.start + fmt.length
            layout.setFormats(formats)
            starts = array("I")
            layout.beginLayout()
            while (visual := layout.createLine()).isValid():
                visual.setLineWidth(width)
                if visual.textStart():
                    starts.append(visual.textStart())
                if len(starts) % 32 == 0:
                    yield
            layout.endLayout()
            yield row, starts
