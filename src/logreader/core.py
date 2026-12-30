"""Pure log analysis primitives used by the Logreader interfaces.

This module deliberately contains no file or GUI operations. Callers provide
already-decoded lines and decide how the structured results are rendered.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from struct import Struct

from .cancellation import CANCELLATION_CHECK_INTERVAL, CancellationToken, checked

MatchValidator = Callable[[str, int, int], bool]
COMBINED_CATEGORY_KEY = "combined"
_PACKED_MATCH = Struct("<QQQ")  # Scanned line index, start and end in Python characters.


@dataclass(frozen=True, slots=True)
class CategoryIdentity:
    """Pattern identity independent of custom/regex list positions."""

    kind: str
    value: str
    case_sensitive: bool = False
    occurrence: int = 0


@dataclass(frozen=True, slots=True)
class SearchPattern:
    """Configuration for a literal or regex search, optionally matching case."""

    key: str
    needle: str
    context: int = 0
    excluded_substrings: tuple[str, ...] = ()
    is_regex: bool = False
    match_validator: MatchValidator | None = None
    case_sensitive: bool = False
    exclude: bool = False
    exclusive: bool = False
    excluded_suffix: str = ""

    def __post_init__(self) -> None:
        if not self.key:
            raise ValueError("Search pattern key cannot be empty")
        if not self.needle:
            raise ValueError("Search pattern needle cannot be empty")
        if self.context < 0:
            raise ValueError("Search pattern context cannot be negative")
        if self.exclude and self.exclusive:
            raise ValueError("A search pattern cannot be both excluded and exclusive")
        if self.match_validator is not None and not callable(self.match_validator):
            raise ValueError("Search pattern match validator must be callable")
        if self.is_regex:
            try:
                re.compile(self.needle)
            except re.error as error:
                raise ValueError(f"Invalid search pattern regex: {error}") from error


# Printable ASCII only. False rules out a hit, True requests a full scan,
# and a Python match represents the sole raw occurrence on this line.
RegexCheck = Callable[[str], bool | re.Match[str]]
RegexPrefilter = Callable[[SearchPattern], RegexCheck | None]


@dataclass(frozen=True, slots=True)
class MatchSpan:
    """Half-open character range identifying matched text in a source line."""

    start: int
    end: int

    def __post_init__(self) -> None:
        if self.start < 0 or self.end <= self.start:
            raise ValueError("Match span must have a non-empty positive range")


@dataclass(frozen=True, slots=True)
class ResultLine:
    """One source line included in an analysis excerpt."""

    number: int
    text: str
    match_spans: tuple[MatchSpan, ...] = ()

    @property
    def is_match(self) -> bool:
        return bool(self.match_spans)


@dataclass(frozen=True, slots=True)
class LogExcerpt:
    """A contiguous group containing one or more matches and their context."""

    lines: tuple[ResultLine, ...]


@dataclass(frozen=True, slots=True)
class CategoryResult:
    """All excerpts and match metadata for one result category."""

    pattern: SearchPattern | None
    match_count: int
    excerpts: tuple[LogExcerpt, ...]
    matched_line_count: int | None = None


@dataclass(frozen=True, slots=True)
class AnalysisResult:
    """Structured output from analyzing a collection of log lines."""

    line_count: int
    categories: Mapping[str, CategoryResult]
    pattern_count: int = 0
    category_match_counts: Mapping[str, int] | None = None
    category_occurrence_counts: Mapping[str, int] = field(default_factory=dict, kw_only=True)
    line_offset: int = field(default=0, kw_only=True)
    _packed_matches: Mapping[str, bytes] | None = field(default=None, kw_only=True, repr=False)

    def category(self, key: str) -> CategoryResult:
        return self.categories[key]

    def iter_pattern_matches(self, key: str) -> Iterator[tuple[int, int, int]]:
        """Yield (1-based source line, start, end) in order, with half-open character ranges."""
        for match in self.iter_pattern_match_steps(key):
            if match is not None:
                yield match

    def iter_pattern_match_steps(self, key: str) -> Iterator[tuple[int, int, int] | None]:
        """Like iter_pattern_matches, with checkpoints while traversing unmatched context."""
        if self._packed_matches is not None:
            for index, start, end in _PACKED_MATCH.iter_unpack(self._packed_matches[key]):
                yield self.line_offset + index + 1, start, end
            return

        for excerpt in self.category(key).excerpts:
            for line in excerpt.lines:
                if not line.is_match:
                    yield None
                for span in line.match_spans:
                    yield line.number, span.start, span.end


@dataclass(slots=True)
class _PatternMatchState:
    """Compiled pattern and its sparse, mutable scan results."""

    pattern: SearchPattern
    expression: re.Pattern[str]
    folded_exclusions: tuple[str, ...]
    match_spans_by_index: dict[int, tuple[MatchSpan, ...]]
    raw_only_match_indexes: set[int]
    may_match: RegexCheck | None = None


def analyze_lines(
    lines: Sequence[str] | Iterable[str],
    patterns: Iterable[SearchPattern],
    *,
    combined: bool = False,
    line_offset: int = 0,
    cancellation: CancellationToken | None = None,
    regex_prefilter: RegexPrefilter | None = None,
) -> AnalysisResult:
    """Analyze source lines, preserving match spans, context and line numbers."""
    if line_offset < 0:
        raise ValueError("Source line offset cannot be negative")
    if cancellation is not None:
        cancellation.check()
    source = lines if isinstance(lines, tuple) else tuple(checked(lines, cancellation))
    patterns = tuple(checked(patterns, cancellation))
    keys = set()
    states, exclusions = [], []
    for pattern in patterns:
        if pattern.key in keys:
            raise ValueError(f"Duplicate search pattern key: {pattern.key}")
        keys.add(pattern.key)
        state = _compile_pattern_state(pattern)
        if regex_prefilter is not None and pattern.is_regex and not (pattern.exclude or pattern.exclusive):
            if cancellation is not None:
                cancellation.check()
            state.may_match = regex_prefilter(pattern)
        (exclusions if pattern.exclude else states).append(state)
    _collect_pattern_matches(source, states, [s.expression for s in exclusions], cancellation)
    exclusive_states = [state for state in states if state.pattern.exclusive]
    if exclusive_states:
        qualifying_indexes = {
            index for state in exclusive_states
            for index in checked(state.match_spans_by_index, cancellation)
        }
        states = [state for state in states if not state.pattern.exclusive]
        for state in checked(states, cancellation):
            state.match_spans_by_index = {
                index: spans
                for index, spans in checked(state.match_spans_by_index.items(), cancellation)
                if index in qualifying_indexes
            }
            state.raw_only_match_indexes.intersection_update(qualifying_indexes)
    if cancellation is not None:
        cancellation.check()
    # Count accepted spans before the combined view merges adjacent and overlapping hits.
    line_counts = {}
    occurrence_counts = {}
    for state in checked(states, cancellation):
        spans_by_line = state.match_spans_by_index
        line_counts[state.pattern.key] = len(spans_by_line)
        occurrence_counts[state.pattern.key] = sum(map(len, checked(spans_by_line.values(), cancellation)))
    packed_matches = None
    if combined:
        category, packed_matches = _build_combined_results(
            source, states, match_count=sum(line_counts.values()), line_offset=line_offset,
            cancellation=cancellation,
        )
        categories = {COMBINED_CATEGORY_KEY: category}
    else:
        categories = {state.pattern.key: _build_category_result(source, state, cancellation, line_offset)
                      for state in states}
    if cancellation is not None:
        cancellation.check()
    return AnalysisResult(
        len(source), categories, len(states), line_counts,
        category_occurrence_counts=occurrence_counts,
        line_offset=line_offset, _packed_matches=packed_matches,
    )



def _compile_pattern_state(pattern: SearchPattern) -> _PatternMatchState:
    expression = re.compile(
        pattern.needle if pattern.is_regex else re.escape(pattern.needle),
        0 if pattern.case_sensitive else re.IGNORECASE,
    )
    return _PatternMatchState(
        pattern=pattern,
        expression=expression,
        folded_exclusions=tuple(
            exclusion.casefold() for exclusion in pattern.excluded_substrings
        ),
        match_spans_by_index={},
        raw_only_match_indexes=set(),
    )


def _collect_pattern_matches(
    source_lines: tuple[str, ...],
    states: list[_PatternMatchState],
    exclusions: list[re.Pattern[str]],
    cancellation: CancellationToken | None = None,
) -> None:
    literal_states = [state for state in states if not state.pattern.is_regex]
    regex_states = [state for state in states if state.pattern.is_regex]
    has_prefilters = any(state.may_match is not None for state in regex_states)
    # Both "error" and "error:" require "error". Check that prefix once,
    # then verify each full literal only on candidate lines.
    prefixes = {
        (s.pattern.needle + s.pattern.excluded_suffix).lower(): s.pattern.needle.lower()
        for s in literal_states if s.pattern.excluded_suffix
    }
    by_needle: dict[str, list[tuple[str, _PatternMatchState]]] = {}
    independent = []
    for state in literal_states:
        needle = state.pattern.needle
        if needle.isascii():
            needle = needle.lower()
            by_needle.setdefault(prefixes.get(needle, needle), []).append((needle, state))
        else:
            # A Unicode needle such as long s can match ASCII under IGNORECASE.
            independent.append(state)
    independent.extend(regex_states)
    groups = tuple(by_needle.items())

    # Mixed searches validate multiple literals in source order and a single
    # literal after the regexes. Keep that scan for custom literal validators.
    fallback = regex_states + literal_states if len(literal_states) == 1 else states
    use_groups = all(s.pattern.match_validator is None for s in literal_states)
    can_filter_unicode = use_groups and bool(groups) and not independent
    precheck = not independent and (bool(exclusions) or not use_groups)
    shared_candidates = None

    for line_index, line in checked(enumerate(source_lines), cancellation):
        ascii_line = line.isascii()
        folded = None
        if precheck and groups and ascii_line:
            folded = line.lower()
            if not any(needle in folded for needle in by_needle):
                continue
        if exclusions and any(
            expression.search(line) is not None
            for expression in checked(exclusions, cancellation)
        ):
            continue

        if use_groups and groups and ascii_line:
            if folded is None:
                folded = line.lower()
            checks = checked(groups, cancellation) if len(groups) > CANCELLATION_CHECK_INTERVAL else groups
            for prefix, group in checks:
                if prefix in folded:
                    for needle, state in checked(group, cancellation):
                        _record_ascii_literal(state, line_index, line, folded, needle, cancellation)
            candidates = independent
        elif len(literal_states) > 1 and independent:
            if shared_candidates is None:
                alternatives = "|".join(dict.fromkeys(re.escape(s.pattern.needle) for s in literal_states))
                shared_candidates = re.compile(rf"(?=(?:{alternatives}))", re.IGNORECASE)
            _collect_shared_literal_matches(line_index, line, literal_states, shared_candidates, cancellation)
            candidates = regex_states
        elif can_filter_unicode and "İ" not in line and "ı" not in line:
            # IGNORECASE matches both I variants as "i", but casefold() does not.
            # Folding can change offsets. Verify candidates on the original line.
            folded = line.casefold()
            checks = checked(groups, cancellation) if len(groups) > CANCELLATION_CHECK_INTERVAL else groups
            candidates = []
            for prefix, group in checks:
                if prefix in folded:
                    candidates.extend(state for _, state in group)
        else:
            candidates = fallback
        if not candidates:
            continue
        # Check once per line. Python's \s includes the ASCII separators
        # U+001C through U+001F, which other regex engines can miss.
        can_prefilter = has_prefilters and ascii_line and line.isprintable()
        for state in checked(candidates, cancellation):
            single = None
            if can_prefilter and state.may_match is not None:
                candidate = state.may_match(line)
                if candidate is False:
                    continue
                if isinstance(candidate, re.Match):
                    single = candidate
            spans, has_raw_match = _find_line_matches(
                line,
                state.expression,
                state.folded_exclusions,
                state.pattern.match_validator,
                cancellation,
                folded,
                single,
                state.pattern.excluded_suffix,
            )
            _record_line_matches(state, line_index, spans, has_raw_match)


def _record_ascii_literal(
    state: _PatternMatchState, index: int, line: str, folded: str, needle: str,
    cancellation: CancellationToken | None,
) -> None:
    # Lowercasing ASCII preserves offsets, including for repeated matches.
    text = folded
    if state.pattern.case_sensitive:
        text, needle = line, state.pattern.needle
    start = text.find(needle)
    if start < 0:
        return
    if state.folded_exclusions and any(part in folded for part in state.folded_exclusions):
        state.raw_only_match_indexes.add(index)
        return
    end = start + len(needle)
    suffix = state.pattern.excluded_suffix
    first = None if suffix and line.startswith(suffix, end) else MatchSpan(start, end)
    next_start = text.find(needle, end)
    if next_start < 0:
        if first is None:
            state.raw_only_match_indexes.add(index)
        else:
            state.match_spans_by_index[index] = (first,)
        return

    spans = [] if first is None else [first]
    for start, end in checked(_literal_positions(text, needle, next_start), cancellation):
        if not suffix or not line.startswith(suffix, end):
            spans.append(MatchSpan(start, end))
    _record_line_matches(state, index, tuple(spans), True)


def _literal_positions(text: str, needle: str, start: int) -> Iterator[tuple[int, int]]:
    while start >= 0:
        end = start + len(needle)
        yield start, end
        start = text.find(needle, end)


def _collect_shared_literal_matches(
    line_index: int,
    line: str,
    states: list[_PatternMatchState],
    candidate_expression: re.Pattern[str],
    cancellation: CancellationToken | None = None,
) -> None:
    line_spans: dict[int, list[MatchSpan]] = {}
    next_search_start: dict[int, int] = {}
    completed_exclusions: set[int] = set()
    excluded_state_indexes: set[int] | None = None

    for candidate in checked(candidate_expression.finditer(line), cancellation):
        start = candidate.start()
        if excluded_state_indexes is None:
            folded_line = line.casefold()
            excluded_state_indexes = {
                index
                for index, state in enumerate(states)
                if state.folded_exclusions
                and any(
                    exclusion in folded_line
                    for exclusion in state.folded_exclusions
                )
            }

        for state_index, state in checked(enumerate(states), cancellation):
            if state_index in completed_exclusions:
                continue
            if start < next_search_start.get(state_index, 0):
                continue

            match = state.expression.match(line, start)
            if match is None:
                continue
            end = match.end()
            next_search_start[state_index] = end
            if (
                state.pattern.match_validator is not None
                and not state.pattern.match_validator(line, start, end)
            ):
                continue

            if state_index in excluded_state_indexes:
                state.raw_only_match_indexes.add(line_index)
                completed_exclusions.add(state_index)
                continue
            spans = line_spans.setdefault(state_index, [])
            suffix = state.pattern.excluded_suffix
            if not suffix or not line.startswith(suffix, end):
                spans.append(MatchSpan(start, end))

    for state_index, spans in line_spans.items():
        _record_line_matches(states[state_index], line_index, tuple(spans), True)


def _record_line_matches(
    state: _PatternMatchState,
    line_index: int,
    spans: tuple[MatchSpan, ...],
    has_raw_match: bool,
) -> None:
    if spans:
        state.match_spans_by_index[line_index] = spans
    elif has_raw_match:
        state.raw_only_match_indexes.add(line_index)


def _build_category_result(
    source_lines: tuple[str, ...],
    state: _PatternMatchState,
    cancellation: CancellationToken | None = None,
    line_offset: int = 0,
) -> CategoryResult:
    pattern = state.pattern
    match_spans_by_index = state.match_spans_by_index
    ranges = _build_excerpt_ranges(
        len(source_lines),
        match_spans_by_index,
        state.raw_only_match_indexes,
        pattern.context,
        cancellation,
    )

    return _build_result_from_ranges(
        source_lines,
        match_spans_by_index,
        ranges,
        pattern=pattern,
        line_offset=line_offset,
        cancellation=cancellation,
    )


def _build_combined_results(
    source_lines: tuple[str, ...],
    states: list[_PatternMatchState],
    *,
    match_count: int,
    line_offset: int = 0,
    cancellation: CancellationToken | None = None,
) -> tuple[CategoryResult, dict[str, bytes]]:
    combined_spans: dict[int, list[MatchSpan]] = {}
    packed_matches: dict[str, bytes] = {}
    ranges = []

    for state in checked(states, cancellation):
        packed = bytearray()
        for line_index, spans in checked(state.match_spans_by_index.items(), cancellation):
            combined_spans.setdefault(line_index, []).extend(spans)
            for span in checked(spans, cancellation):
                packed.extend(_PACKED_MATCH.pack(line_index, span.start, span.end))
        packed_matches[state.pattern.key] = bytes(packed)
        del packed
        ranges.extend(
            _build_excerpt_ranges(
                len(source_lines),
                state.match_spans_by_index,
                state.raw_only_match_indexes,
                state.pattern.context,
                cancellation,
            )
        )
        # The combined display lists now own the spans needed for merging.
        state.match_spans_by_index.clear()
        state.raw_only_match_indexes.clear()

    merged_spans = {
        line_index: _merge_match_spans(spans, cancellation)
        for line_index, spans in checked(combined_spans.items(), cancellation)
    }
    category = _build_result_from_ranges(
        source_lines,
        merged_spans,
        _merge_ranges(ranges, cancellation),
        match_count=match_count,
        line_offset=line_offset,
        cancellation=cancellation,
    )
    return category, packed_matches


def _build_excerpt_ranges(
    line_count: int,
    match_spans_by_index: Mapping[int, tuple[MatchSpan, ...]],
    raw_only_match_indexes: set[int],
    context: int,
    cancellation: CancellationToken | None = None,
) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    for match_index in checked(match_spans_by_index, cancellation):
        start = max(0, match_index - context)
        end = match_index

        for candidate in checked(
            range(match_index + 1, min(line_count, match_index + context + 1)),
            cancellation,
        ):
            # Preserve the original reader's behavior: following context stops
            # before the next occurrence of the searched term.
            if (
                candidate in match_spans_by_index
                or candidate in raw_only_match_indexes
            ):
                break
            end = candidate

        ranges.append((start, end))

    return _merge_ranges(ranges, cancellation)


def _merge_ranges(
    ranges: Iterable[tuple[int, int]],
    cancellation: CancellationToken | None = None,
) -> list[tuple[int, int]]:
    merged_ranges: list[tuple[int, int]] = []
    for start, end in checked(sorted(checked(ranges, cancellation)), cancellation):
        if merged_ranges and start <= merged_ranges[-1][1] + 1:
            previous_start, previous_end = merged_ranges[-1]
            merged_ranges[-1] = (previous_start, max(previous_end, end))
        else:
            merged_ranges.append((start, end))
    return merged_ranges


def _merge_match_spans(
    spans: Iterable[MatchSpan],
    cancellation: CancellationToken | None = None,
) -> tuple[MatchSpan, ...]:
    merged_spans: list[MatchSpan] = []
    ordered = sorted(checked(spans, cancellation), key=lambda item: (item.start, item.end))
    for span in checked(ordered, cancellation):
        if merged_spans and span.start <= merged_spans[-1].end:
            previous = merged_spans[-1]
            merged_spans[-1] = MatchSpan(
                previous.start,
                max(previous.end, span.end),
            )
        else:
            merged_spans.append(span)
    return tuple(merged_spans)


def _build_result_from_ranges(
    source_lines: tuple[str, ...],
    match_spans_by_index: Mapping[int, tuple[MatchSpan, ...]],
    ranges: Iterable[tuple[int, int]],
    *,
    pattern: SearchPattern | None = None,
    match_count: int | None = None,
    line_offset: int = 0,
    cancellation: CancellationToken | None = None,
) -> CategoryResult:
    excerpts = tuple(
        LogExcerpt(
            lines=tuple(
                ResultLine(
                    number=line_offset + index + 1,
                    text=source_lines[index],
                    match_spans=match_spans_by_index.get(index, ()),
                )
                for index in checked(range(start, end + 1), cancellation)
            )
        )
        for start, end in checked(ranges, cancellation)
    )

    return CategoryResult(
        pattern=pattern,
        match_count=(
            len(match_spans_by_index)
            if match_count is None
            else match_count
        ),
        excerpts=excerpts,
        matched_line_count=len(match_spans_by_index),
    )


def _find_line_matches(
    line: str,
    expression: re.Pattern[str],
    folded_exclusions: tuple[str, ...] = (),
    match_validator: MatchValidator | None = None,
    cancellation: CancellationToken | None = None,
    folded_line: str | None = None,
    single: re.Match[str] | None = None,
    excluded_suffix: str = "",
) -> tuple[tuple[MatchSpan, ...], bool]:
    """Return accepted spans and whether the line has any raw occurrence."""

    is_excluded = False
    if folded_exclusions:
        if folded_line is None:
            folded_line = line.casefold()
        is_excluded = any(
            exclusion in folded_line for exclusion in folded_exclusions
        )

    has_raw_match = False
    spans = []
    matches = (single,) if single is not None else expression.finditer(line)
    for match in checked(matches, cancellation):
        start, end = match.start(), match.end()
        if start == end:
            continue
        if (
            match_validator is not None
            and not match_validator(line, start, end)
        ):
            continue
        if is_excluded:
            return (), True
        has_raw_match = True
        if not excluded_suffix or not line.startswith(excluded_suffix, end):
            spans.append(MatchSpan(start, end))

    return tuple(spans), has_raw_match
