"""Result labels and summary formatting."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from ...config import LogreaderConfig
from ...core import AnalysisResult
from .presentation import display_counts

SUMMARY_ENTRY_GAP = 3
SUMMARY_LINE_LENGTH = 100
RESULT_LABEL_OVERRIDES = {"http_4xx": "HTTP 4xx", "http_5xx": "HTTP 5xx"}

RenderOperation = tuple[str, str, bool]


def result_label(key: str, config: LogreaderConfig) -> str:
    return RESULT_LABEL_OVERRIDES.get(key, config.label_for(key))


@dataclass(frozen=True, slots=True)
class CategoryLabel:
    key: str
    role: str
    count: int = 0

    def fragment(self, name: str) -> RenderOperation:
        if self.role == "hit_count":
            # Keep the label and its count together when Qt wraps the line.
            name = name.replace(" ", "\u00a0") + "\u00a0"
        return name, self.role, self.role == "heading"

    def resolve(self, config: LogreaderConfig) -> RenderOperation:
        return self.fragment(result_label(self.key, config))

    def fragments(self, name: str) -> Iterator[RenderOperation]:
        yield self.fragment(name)
        if self.count:
            yield str(self.count), "body", False


def summary_operations(analysis: AnalysisResult, config: LogreaderConfig) -> Iterator[RenderOperation | CategoryLabel]:
    counts = display_counts(analysis)
    positive_entries = []
    zero_entries = []
    # Stable ordering keeps presets first, then custom literals, then regexes.
    ordered_counts = sorted(
        counts.items(),
        key=lambda item: 2 if item[0].startswith("regex_") else
        1 if item[0].startswith("custom_") else 0,
    )
    for key, match_count in ordered_counts:
        if match_count == 0:
            zero_entries.append((key, match_count))
        else:
            positive_entries.append((key, match_count))

    total_matches = sum(counts.values())
    yield f"Matches ({total_matches:,} total):\n", "summary_heading", True
    if positive_entries:
        yield from _iter_summary_entries(positive_entries, config)
    else:
        yield "0", "muted", False
    yield "\n", "body", False

    if zero_entries:
        yield "\nNo matches:\n", "summary_heading", False
        yield from _iter_summary_entries(zero_entries, config)
        yield "\n", "muted", False


def _iter_summary_entries(
    entries: list[tuple[str, int]], config: LogreaderConfig,
) -> Iterator[RenderOperation | CategoryLabel]:
    line_length = 0
    for key, count in entries:
        label = CategoryLabel(key, "hit_count" if count else "muted", count)
        entry_length = len(label.resolve(config)[0]) + (len(str(count)) if count else 0)
        separator = " " * SUMMARY_ENTRY_GAP if count else ", "
        if line_length:
            if line_length + len(separator) + entry_length > SUMMARY_LINE_LENGTH:
                yield "\n", "muted", False
                line_length = 0
            else:
                yield separator, "muted", False
                line_length += len(separator)
        yield label
        line_length += entry_length
