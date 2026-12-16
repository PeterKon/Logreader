"""Visual line offsets for a partially laid out, wrapped document."""

from array import array
from bisect import bisect_right
from itertools import accumulate, islice
from time import perf_counter

from logreader.search_storage import BlockSet


class WrappedLines:
    # Store offsets only for pages with wrapping. A Fenwick tree of page
    # totals keeps both seeking and correcting a measured row logarithmic.
    PAGE = 256
    _single = range(PAGE + 1)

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
        self.estimated_hits = set()
        self.revision = 0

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
        # Queue corrections until the scrollbar can publish them together.
        # The pointer must continue to use the same offsets throughout a drag.
        if row in self.estimated_hits:
            # This also handles a previously evicted layout being recreated.
            self.estimated_hits.discard(row)
            self.revision += 1
        if row in self._measured:
            return
        self._measured.add(row)
        count = block.layout().lineCount()
        if count != self.count(row):
            self._pending.setdefault(row // self.PAGE, {})[row % self.PAGE] = count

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
        while not self.complete:
            page = self._scanned // self.PAGE
            texts = list(islice(self._texts, self.PAGE))
            if max(map(len, texts)) > columns:
                counts = [1] * len(texts)
                for i, text in enumerate(texts):
                    row = self._scanned + i
                    if row in self._measured:
                        counts[i] = self.count(row)
                    elif len(text) > columns:
                        # A prefix followed by an unbroken payload wraps before
                        # the payload, even when the first line has room left.
                        first = text.rfind(" ", 0, columns + 1) + 1 or columns
                        counts[i] = 1 + (len(text) - first + columns - 1) // columns
                self._replace(page, counts)
            self._scanned += len(texts)
            if perf_counter() >= deadline:
                break
        if self.complete:
            self._texts = None
