"""Result labels and summary formatting."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from ...config import LogreaderConfig
from ...core import AnalysisResult
from .presentation import display_counts

SUMMARY_ENTRY_GAP = "  "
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
        if self.role in ("hit_count", "summary_unmatched"):
            # Wrap between patterns, keeping each name and its count together.
            name = name.replace(" ", "\u00a0")
        if self.role == "hit_count":
            name += "\u00a0"
        return name, self.role, self.role == "heading"

    def resolve(self, config: LogreaderConfig) -> RenderOperation:
        return self.fragment(result_label(self.key, config))

    def fragments(self, name: str) -> Iterator[RenderOperation]:
        yield self.fragment(name)
        if self.count:
            yield str(self.count), "ui_text", True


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

    if positive_entries:
        total = sum(counts.values())
        noun = "match" if total == 1 else "matches"
        yield f"{total:,} {noun}:\n", "summary_heading", True
        yield from _iter_summary_entries(positive_entries, config)
        yield "\n", "body", False

    if zero_entries or not positive_entries:
        if positive_entries:
            yield "\n", "body", False
            yield "No matches:\n", "summary_subheading", True
        else:
            yield "No matches found\n", "summary_heading", True
        yield from _iter_summary_entries(zero_entries, config)
        yield "\n", "body", False


def _iter_summary_entries(
    entries: list[tuple[str, int]], config: LogreaderConfig,
) -> Iterator[RenderOperation | CategoryLabel]:
    line_length = 0
    for key, count in entries:
        label = CategoryLabel(key, "hit_count" if count else "summary_unmatched", count)
        entry_length = len(label.resolve(config)[0]) + (len(str(count)) if count else 0)
        if line_length:
            if line_length + len(SUMMARY_ENTRY_GAP) + entry_length > SUMMARY_LINE_LENGTH:
                yield "\n", "muted", False
                line_length = 0
            else:
                yield SUMMARY_ENTRY_GAP, "muted", False
                line_length += len(SUMMARY_ENTRY_GAP)
        yield label
        line_length += entry_length
