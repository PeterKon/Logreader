import unittest
from dataclasses import replace

from logreader.config import LogreaderConfig
from logreader.core import AnalysisResult, SearchPattern, analyze_lines
from logreader.ui.results.presentation import build_category_presentations
from logreader.ui.results.result_presentation import PresentationModel
from logreader.ui.results.results_model import ResultsModel


class PresentationTests(unittest.TestCase):
    def present(self, analysis, config):
        model = ResultsModel(analysis, "snapshot")
        for _ in model.prepare():
            pass
        return PresentationModel(model, config)

    def test_all_scanned_matches_and_context_are_presented_in_both_views(self):
        for combined in (False, True):
            with self.subTest(combined=combined):
                result = analyze_lines(
                    ("ERROR FATAL first", "context", "ERROR FATAL last"),
                    (SearchPattern("error", "ERROR", context=1),
                     SearchPattern("fatal", "FATAL", context=1)),
                    combined=combined, line_offset=20,
                )
                presentations = build_category_presentations(result)
                self.assertEqual(len(presentations), 1 if combined else 2)
                for presentation in presentations:
                    self.assertIs(presentation.excerpts, presentation.result.excerpts)
                    self.assertEqual([line.number for line in presentation.excerpts[0].lines], [21, 22, 23])
                    self.assertEqual(presentation.result.matched_line_count, 2)

    def test_zero_match_categories_remain_in_analysis_without_detail_sections(self):
        result = analyze_lines(("ERROR boom",),
                               (SearchPattern("error", "ERROR"), SearchPattern("fatal", "FATAL")))
        presentations = build_category_presentations(result)
        self.assertEqual([p.key for p in presentations], ["error"])
        self.assertEqual(presentations[0].heading("ERROR"), "ERROR - 1 matches")
        self.assertIn("fatal", result.categories)

    def test_summary_inline_groups_wrap_between_entries_and_preserve_long_labels(self):
        def text(entries):
            config = LogreaderConfig(custom_patterns=tuple(label for label, _ in entries))
            counts = {f"custom_{i}": count for i, (_, count) in enumerate(entries, 1)}
            analysis = AnalysisResult(0, {}, len(entries), category_occurrence_counts=counts)
            output = "\n".join(self.present(analysis, config).iter_texts())
            return output.partition("\n")[2].rstrip("\n").replace("\u00a0", " ")

        oversized = "Z" * 101
        self.assertEqual(
            text([
                ("ERROR:", 13), ("ERROR", 206), ("EXCEPTION", 4), ("HTTP 5xx", 12),
                (oversized, 3), ("FATAL", 4),
            ]),
            "ERROR: 13  ERROR 206  EXCEPTION 4  HTTP 5xx 12\n"
            f"{oversized} 3\nFATAL 4",
        )
        self.assertEqual(
            text([
                ("A" * 90, 1), ("END", 2), ("NEXT", 3),
            ]),
            f"{'A' * 90} 1  END 2\nNEXT 3",
        )
        self.assertEqual(
            text([("A" * 88, 1), ("END", 1234)]),
            f"{'A' * 88} 1\nEND 1,234",
        )
        self.assertEqual(
            text([("A" * 100, 0), ("FAILED", 0), (oversized, 0), ("FATAL", 0)]),
            f"{'A' * 100}\nFAILED\n{oversized}\nFATAL",
        )

    def test_summary_places_custom_and_regex_entries_after_presets(self):
        for combined in (False, True):
            config = LogreaderConfig(
                enabled_patterns=("error_colon",), custom_patterns=("needle",),
                regex_patterns=(r"code=\d+",), combined_view=combined,
            )
            for source, expected in (
                ("ERROR: needle code=42", "3 matches:\nERROR: 1  needle 1  code=\\d+ 1\n"),
                ("ordinary", "No matches found\nERROR:  needle  code=\\d+\n"),
            ):
                analysis = analyze_lines((source,), config.search_patterns(), combined=combined)
                analysis = replace(
                    analysis,
                    categories=dict(reversed(list(analysis.categories.items()))),
                    category_occurrence_counts=dict(reversed(list(analysis.category_occurrence_counts.items()))),
                )
                output = "\n".join(self.present(analysis, config).iter_texts()).replace("\u00a0", " ")
                self.assertTrue(output.startswith(expected), output)

    def test_summary_counts_use_thousands_separators_in_both_views(self):
        for combined in (False, True):
            with self.subTest(combined=combined):
                config = LogreaderConfig(context=0, combined_view=combined,
                                         enabled_patterns=("error_colon",), custom_patterns=("needle",))
                analysis = analyze_lines(("ERROR: needle",) * 6250, config.search_patterns(),
                                         combined=combined)
                presentation = self.present(analysis, config)
                self.assertEqual(presentation.line(0).text, "12,500 matches:")
                self.assertEqual(presentation.line(1).text.replace("\u00a0", " "), "ERROR: 6,250  needle 6,250")
