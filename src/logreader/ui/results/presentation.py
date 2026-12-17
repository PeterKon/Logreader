"""Pure presentation projections shared by GUI rendering and tests."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ...core import COMBINED_CATEGORY_KEY, AnalysisResult, CategoryResult, LogExcerpt


def display_counts(analysis: AnalysisResult) -> Mapping[str, int]:
    counts = analysis.category_occurrence_counts or analysis.category_match_counts
    if counts is not None:
        return counts
    return {key: result.match_count for key, result in analysis.categories.items()}


@dataclass(frozen=True, slots=True)
class CategoryPresentation:
    """Every excerpt in one non-empty category of the scanned source portion."""

    key: str
    result: CategoryResult
    excerpts: tuple[LogExcerpt, ...]
    counts: Mapping[str, int]

    def heading(self, label: str) -> str:
        if self.key == COMBINED_CATEGORY_KEY:
            return f"{label} - {sum(self.counts.values())}"
        return f"{label} - {self.counts[self.key]} matches"


def build_category_presentations(
    analysis: AnalysisResult,
) -> tuple[CategoryPresentation, ...]:
    """Select non-empty categories without truncating their results."""
    counts = display_counts(analysis)
    return tuple(
        CategoryPresentation(key=key, result=result, excerpts=result.excerpts, counts=counts)
        for key, result in analysis.categories.items()
        if result.match_count
    )
