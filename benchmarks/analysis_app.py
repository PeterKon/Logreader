"""Time a cold Analyze click and repeated clicks for one workload per process."""

import argparse
from contextlib import nullcontext
import gc
import json
import os
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests"), str(ROOT)]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QTimer, qVersion

from benchmarks.analysis import LINE_OFFSET, digest, workloads
from logreader.file_loader import LoadedLog
from logreader.filter_snapshot import FilterSnapshot, PatternSnapshot
from logreader.ui.qt_app import LogreaderWindow
from logreader.workers import analysis_worker
from qt_helpers import qt_application, retire_window, wait_for_load


def measure(window):
    page = window._document
    loop = QEventLoop()
    timeout = QTimer()
    timeout.setSingleShot(True)
    timeout.timeout.connect(loop.quit)
    times = {}

    def prepared():
        times["first_ms"] = (perf_counter() - start) * 1000

    def finished():
        times["total_ms"] = (perf_counter() - start) * 1000
        loop.quit()

    page.results_view.results_prepared.connect(prepared)
    page.analysis_finished.connect(finished)
    try:
        timeout.start(120_000)
        start = perf_counter()
        window._analyze_button.click()
        loop.exec()
        if "total_ms" not in times or "first_ms" not in times:
            raise RuntimeError("Analysis or rendering did not complete")
    finally:
        timeout.stop()
        page.analysis_finished.disconnect(finished)
        page.results_view.results_prepared.disconnect(prepared)
    times["analysis_ms"] = page.session.analysis_seconds * 1000
    times["render_ms"] = page.session.rendering_seconds * 1000
    return {key: round(value, 3) for key, value in times.items()}


def run(args):
    config, source = workloads(args.lines)[args.case]
    lines = tuple(source())
    app = qt_application()
    window = LogreaderWindow(show_performance=True)
    try:
        window.show()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "sample.log"
            path.touch()
            window.load_file(path)
            page = window._document
            wait_for_load(page)
            page.stage_loaded_log(path, LoadedLog(lines, "UTF-8", len(lines) + LINE_OFFSET))
            page.filter_panel.restore_snapshot(FilterSnapshot(
                enabled_patterns=config.enabled_patterns, context=config.context,
                combined_view=config.combined_view, max_lines_scanned=len(lines),
                regex_patterns=tuple(PatternSnapshot(text) for text in config.regex_patterns),
            ))
            row = json.loads(args.compare.read_text(encoding="utf-8"))["cases"][args.case] if args.compare else None
            expected = row["result_sha256"] if row else None
            samples = []
            for _ in range(1 + args.repeats):
                app.processEvents()
                gc.collect()
                samples.append(measure(window))
                # Inspect the captured request after the click so the first
                # measurement also includes Python's initial regex compilation.
                config = page.session.analysis_config
                inputs = digest((lines, config.search_patterns(), config.combined_view, LINE_OFFSET))
                if row and inputs != row["input_sha256"]:
                    raise ValueError("Inputs differ from the baseline")
                result = digest(page.session.analysis)
                if expected is not None and expected != result:
                    raise ValueError("Analysis differs from the baseline")
                expected = result
            return {
                "case": args.case, "lines": len(lines), "input_sha256": inputs, "python_only": args.python_only,
                "result_sha256": expected, "qt": qVersion(), "platform": app.platformName(),
                "cold": samples[0], "repeated": samples[1:],
                "median": {key: median(row[key] for row in samples[1:]) for key in samples[0]},
            }
    finally:
        retire_window(window)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, choices=workloads(1))
    parser.add_argument("--lines", type=int, default=10_000)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--python-only", action="store_true", help="Disable the worker prefilter for comparison")
    parser.add_argument("--compare", type=Path, help="Validate against an analysis.py report")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if min(args.lines, args.repeats) < 1:
        parser.error("Lines and repeats must be positive")
    if args.compare and args.output and args.compare.resolve() == args.output.resolve():
        parser.error("Use separate files for the baseline and output")
    with patch.object(analysis_worker, "_worker_prefilter", lambda *_: None) if args.python_only else nullcontext():
        report = run(args)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(args.case, "cold", report["cold"], "repeated median", report["median"])
