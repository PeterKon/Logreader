import re
import unittest
from dataclasses import replace
from unittest.mock import patch

from benchmarks.analysis import pattern_examples
from logreader import core
from logreader.cancellation import AnalysisCancelled, CancellationToken
from logreader.config import (
    ADVANCED_PATTERN_KEYS,
    PATTERN_KEYS,
    PATTERN_PRESETS_BY_KEY,
    LogreaderConfig,
)
from logreader.regex_presets import REGEX_PRESETS

try:
    from PySide6.QtCore import QRegularExpression
except ModuleNotFoundError:
    QRegularExpression = None
else:
    from logreader.qt_prefilter import compile_ascii_prefilter, prepare_ascii_prefilter
    from logreader.workers.analysis_worker import AnalysisWorker


@unittest.skipIf(QRegularExpression is None, "PySide6 is not installed")
@patch.dict("logreader.qt_prefilter._compiled", clear=True)
class QtPrefilterTests(unittest.TestCase):
    connection, = LogreaderConfig(enabled_patterns=("connection_failures",)).search_patterns()

    def assert_same_analysis(self, lines, patterns):
        for combined in (False, True):
            with self.subTest(combined=combined):
                options = dict(combined=combined, line_offset=1032, cancellation=CancellationToken())
                expected = core.analyze_lines(lines, patterns, **options)
                actual = core.analyze_lines(lines, patterns, regex_prefilter=prepare_ascii_prefilter(patterns), **options)
                self.assertEqual(actual, expected)
                self.assertEqual(tuple(actual.categories), tuple(expected.categories))

    def test_every_advanced_pattern_keeps_raw_candidates_before_validation(self):
        lines = pattern_examples()
        printable = [line for line in lines if line.isascii() and line.isprintable()]
        patterns = LogreaderConfig(enabled_patterns=ADVANCED_PATTERN_KEYS).search_patterns()
        prepare = prepare_ascii_prefilter(patterns)
        for pattern in patterns:
            with self.subTest(key=pattern.key):
                may_match = prepare(pattern)
                self.assertIsNotNone(may_match)
                self.assertFalse(may_match("ordinary log entry"))
                expression = re.compile(pattern.needle)
                positives = [line for line in printable if expression.search(line)]
                self.assertTrue(positives)
                for line in positives:
                    candidate = may_match(line)
                    self.assertTrue(candidate, line)
                    if isinstance(candidate, re.Match):
                        self.assertEqual([candidate.span()], [m.span() for m in expression.finditer(line)], line)
        self.assert_same_analysis(lines, LogreaderConfig(enabled_patterns=PATTERN_KEYS).search_patterns())

    def test_only_definite_misses_skip_the_python_matcher(self):
        lines = ("ordinary", "no connection refused", "CONNECTION refused; connection reset")
        with patch.object(core, "_find_line_matches", wraps=core._find_line_matches) as find:
            result = core.analyze_lines(lines, (self.connection,), regex_prefilter=compile_ascii_prefilter)
        self.assertEqual([call.args[0] for call in find.call_args_list], list(lines[1:]))
        self.assertEqual(list(result.iter_pattern_matches("connection_failures")),
                         [(3, 0, 18), (3, 20, 36)])

    def test_group_rejects_once_and_preserves_individual_and_repeated_matches(self):
        patterns = LogreaderConfig(enabled_patterns=(
            "connection_failures", "reachability_timeouts", "tls_certificates",
        )).search_patterns()
        with patch.dict("logreader.qt_prefilter._compiled", clear=True), patch(
            "logreader.qt_prefilter.QRegularExpression"
        ) as factory:
            group = factory.return_value
            group.match.return_value.hasMatch.return_value = False
            group.match.return_value.hasPartialMatch.return_value = False
            self.assert_same_analysis(("ordinary",), patterns)
            self.assertEqual(group.match.call_count, 2)  # One per view.

        lines = (
            "connection refused; request timed out; TLS handshake failed",
            "no connection refused; connection reset", "ordinary", "TLS handshake failed",
        )
        self.assert_same_analysis(lines, patterns)

    def test_uncertain_second_match_rescans_the_whole_line(self):
        line = "connection refused; connection reset"
        first = QRegularExpression(self.connection.needle).match(line)
        with patch("logreader.qt_prefilter.QRegularExpression") as factory:
            failure = RuntimeError("second lookup failed")
            factory.return_value.match.side_effect = [first, failure, first, failure]
            self.assert_same_analysis((line,), (self.connection,))

    def test_small_scan_uses_only_warm_qt_expressions(self):
        patterns = (self.connection,)
        lines = ("connection refused", "ordinary")
        with patch("logreader.qt_prefilter.QRegularExpression", wraps=QRegularExpression) as factory:
            cold = prepare_ascii_prefilter(patterns, lines=lines)
            self.assertIsNone(cold(self.connection))
            factory.assert_not_called()
            self.assertIsNotNone(compile_ascii_prefilter(self.connection))
            warm = prepare_ascii_prefilter(patterns, lines=lines)
            check = warm(self.connection)
            self.assertFalse(check(lines[1]))
            self.assertTrue(check(lines[0]))

    def test_mixed_patterns_exclusions_and_exclusive_context(self):
        config = LogreaderConfig(
            enabled_patterns=("error", "error_colon", "connection_failures", "http_5xx"),
            custom_patterns=("keep", "ignore"), custom_pattern_exclusive=(True, False),
            custom_pattern_exclude=(False, True), regex_patterns=(r"id=\d+", REGEX_PRESETS[0][1]),
        )
        self.assert_same_analysis((
            "keep id=123", "ERROR: connection reset", "keep no connection reset; HTTP 503",
            "keep ignore HTTP 502", "keep ERROR: connection refused; id=3 user@example.com",
            "keep 😀 connection refused", "keep connection\x1frefused", "keep error HTTP 503",
        ), config.search_patterns())

    def test_controls_and_non_ascii_always_reach_python(self):
        lines = tuple("ordinary" + chr(code) for code in (*range(32), 127)) + (
            "😀 connection refused", "connection\u00a0reset", "connectİon refused",
            "connection\treset", "connection\x1crefused", "connection\x1drefused",
            "connection\x1erefused", "connection\x1frefused", "\0connection reset",
        )
        with patch("logreader.qt_prefilter.QRegularExpression") as factory:
            self.assert_same_analysis(lines, (self.connection,))
            factory.return_value.match.assert_not_called()

    def test_unrecognised_patterns_and_changed_options_stay_on_python(self):
        config = LogreaderConfig(
            enabled_patterns=("error",), regex_patterns=(self.connection.needle, REGEX_PRESETS[0][1]),
            regex_pattern_match_case=(True, True),
        )
        for pattern in config.search_patterns():
            self.assertIsNone(compile_ascii_prefilter(pattern))
        for change in (
            dict(key="http_4xx"), dict(needle=r"(?u)\w+"), dict(case_sensitive=False),
            dict(match_validator=None), dict(excluded_substrings=("ignore",)),
            dict(exclude=True), dict(exclusive=True), dict(is_regex=False),
        ):
            with self.subTest(change=change):
                self.assertIsNone(compile_ascii_prefilter(replace(self.connection, **change)))

        preset = PATTERN_PRESETS_BY_KEY[self.connection.key]
        changed = replace(preset, needle=r"(?i)connection")
        with patch.dict(PATTERN_PRESETS_BY_KEY, {preset.key: changed}):
            self.assertIsNone(compile_ascii_prefilter(replace(self.connection, needle=changed.needle)))

    def test_compile_and_match_failures_keep_python_matches(self):
        lines = ("connection refused",)
        with patch("logreader.qt_prefilter.QRegularExpression") as factory:
            expression = factory.return_value
            expression.isValid.return_value = False
            self.assert_same_analysis(lines, (self.connection,))
            expression.isValid.return_value = True
            expression.optimize.side_effect = RuntimeError("optimisation failed")
            self.assert_same_analysis(lines, (self.connection,))
            expression.optimize.assert_called_with()
            expression.match.assert_not_called()
            expression.optimize.side_effect = None
            expression.match.side_effect = RuntimeError("match failed")
            self.assert_same_analysis(lines, (self.connection,))
            expression.match.side_effect = None
            match = expression.match.return_value
            match.isValid.return_value = False
            match.hasMatch.return_value = match.hasPartialMatch.return_value = False
            self.assert_same_analysis(lines, (self.connection,))
            match.isValid.return_value = True
            match.hasPartialMatch.return_value = True
            self.assert_same_analysis(lines, (self.connection,))

    def test_cancellation_during_prefilter_setup_stops_before_next_pattern(self):
        token = CancellationToken()
        compiled = []

        def compile_one(pattern):
            compiled.append(pattern.key)
            token.cancel()
            return compile_ascii_prefilter(pattern)

        patterns = LogreaderConfig(enabled_patterns=ADVANCED_PATTERN_KEYS).search_patterns()
        with self.assertRaises(AnalysisCancelled):
            core.analyze_lines(("ordinary",), patterns, regex_prefilter=compile_one, cancellation=token)
        self.assertEqual(compiled, [patterns[0].key])

    def test_worker_handles_unavailable_acceleration_and_cancellation_during_setup(self):
        lines = ("connection refused", "ordinary")
        patterns = (self.connection,)
        for error in (ImportError("unavailable"), AnalysisCancelled()):
            with self.subTest(error=type(error)), patch(
                "logreader.qt_prefilter.prepare_ascii_prefilter", side_effect=error
            ):
                worker = AnalysisWorker(7, lines, patterns)
                completed, failures, finished = [], [], []
                worker.signals.completed.connect(lambda _, result, seconds: completed.append(result))
                worker.signals.failed.connect(lambda _, message: failures.append(message))
                worker.signals.finished.connect(finished.append)
                worker.run()
                expected = [] if isinstance(error, AnalysisCancelled) else [core.analyze_lines(lines, patterns)]
                self.assertEqual(completed, expected)
                self.assertEqual(failures, [])
                self.assertEqual(finished, [7])
                self.assertEqual((worker.lines, worker.patterns), ((), ()))
