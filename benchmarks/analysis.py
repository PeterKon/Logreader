"""Measure analysis on decoded lines and compare complete results with a saved run."""

import argparse
import ast
import gc
import json
import platform
import subprocess
import sys
from dataclasses import fields, is_dataclass
from functools import partial
from hashlib import sha256
from pathlib import Path
from random import Random
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
LINE_OFFSET = 1032


def application_lines(count, *, dense=False, unicode_percent=0):
    for i in range(count):
        message = ("ERROR: connection refused to backend, request failed"
                   if dense or i % 100 == 0 else "INFO processed request for inventory, response ready")
        region = "Tromsø" if (i * 37 + i // 100 * 17) % 100 < unicode_percent else "London"
        yield (f"2026-10-21 12:{i // 60 % 60:02}:{i % 60:02}.123Z {message} "
               f"worker=main trace={i:09} region={region}")


def mixed_lines(count):
    rng = Random(73)
    failures = ("connection refused", "login failed for user alice", "deadlock detected",
                "out of memory", "certificate has expired")
    statuses = (200,) * 18 + (404, 503)
    for i in range(count):
        timestamp = f"2026-10-12T12:{i // 60 % 60:02}:{i % 60:02}.{i * 37 % 1000:03}Z"
        site = "tromsø" if i % 10 == 0 else "london"
        ip = f"10.2.{i // 256 % 256}.{i % 256}"
        ms = i * 73 % 800
        status = rng.choice(statuses)
        kind = rng.randrange(100)
        if kind < 40:
            yield f"{timestamp} INFO worker {ip} region={site} request processed in {ms} ms id={i:09}"
        elif kind < 65:
            yield (f'{ip} - - [12/Oct/2026:12:00:{i % 60:02} +0100] "GET /{site}/users/{i:06} HTTP/1.1" '
                   f'{status} {i % 6000} "-" "App/1.0"')
        elif kind < 90:
            yield (f'{{"time":"{timestamp}","method":"POST","path":"/{site}/id","status":{status},'
                   f'"took_ms":{ms},"bytes":{i % 8000}}}')
        elif kind < 95:
            yield f"{timestamp} WARNING: {site} connection pool capacity at {90 + i % 11}%"
        else:
            yield f"{timestamp} ERROR: {site} {rng.choice(failures)}"


def numeric_lines(count):
    for i in range(count):
        status = 503 if i % 100 == 0 else 200
        yield (f'{{"time":"2026-12-12T06:12:11Z","method":"GET","path":"/v2/health","status":{status},'
               f'"ms":{400 + i % 200},"size":{510 + i % 80},"port":500,"id":{100000 + i}}}')


def short_lines(count, *, dense=False):
    records = (
        ("connection refused", "TLS handshake failed", "ERROR: failed", "503", "out of memory",
         "deadlock detected", "access denied", "timeout", "connection reset", "cannot open file")
        if dense else
        ("ok", "trace id=46235", "worker ready", "queued", "done", "info start", "tick",
         "GET / 200", "updated", "error: connection reset")
    )
    for i in range(count):
        yield records[i % len(records)]


def pattern_examples():
    from logreader.config import PATTERN_KEYS

    # Only whole literals in example lists. Avoid fragments of formatted strings.
    tests = ROOT / "tests"
    examples = set()
    for path in [*tests.glob("test_*_patterns.py"), tests / "test_config.py"]:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Tuple, ast.List)) and len(node.elts) >= 3:
                examples.update(item.value for item in node.elts
                                if isinstance(item, ast.Constant) and isinstance(item.value, str))
    examples.difference_update(PATTERN_KEYS)
    if not examples:
        raise ValueError("No pattern examples found")
    return sorted(examples)


def workloads(count):
    from logreader.config import (
        APPLICATION_PATTERN_KEYS,
        DEFAULT_ENABLED_PATTERNS,
        HTTP_STATUS_PATTERN_KEYS,
        NETWORK_PATTERN_KEYS,
        PATTERN_KEYS,
        PATTERN_PRESETS,
        LogreaderConfig,
    )

    literals = tuple(p.key for p in PATTERN_PRESETS if not p.is_regex)
    defaults = LogreaderConfig()
    all_patterns = LogreaderConfig(enabled_patterns=PATTERN_KEYS)
    grouped = LogreaderConfig(enabled_patterns=PATTERN_KEYS, combined_view=False)
    network = LogreaderConfig(enabled_patterns=DEFAULT_ENABLED_PATTERNS + NETWORK_PATTERN_KEYS)
    application = LogreaderConfig(enabled_patterns=DEFAULT_ENABLED_PATTERNS + APPLICATION_PATTERN_KEYS)
    http = LogreaderConfig(enabled_patterns=HTTP_STATUS_PATTERN_KEYS)
    custom = LogreaderConfig(regex_patterns=(r"\bpanic_id=\d+",))
    return {
        "defaults-sparse": (defaults, lambda: application_lines(count)),
        "defaults-dense": (defaults, lambda: application_lines(count, dense=True)),
        "literals-sparse": (LogreaderConfig(enabled_patterns=literals), lambda: application_lines(count)),
        "defaults-regex": (custom, lambda: application_lines(count)),
        "defaults-mixed": (defaults, lambda: mixed_lines(count)),
        "network-mixed": (network, lambda: mixed_lines(count)),
        "application-mixed": (application, lambda: mixed_lines(count)),
        "all-sparse": (all_patterns, lambda: application_lines(count)),
        "all-dense": (all_patterns, lambda: application_lines(count, dense=True)),
        "all-short": (all_patterns, lambda: short_lines(count)),
        "all-short-dense": (all_patterns, lambda: short_lines(count, dense=True)),
        "all-mixed": (all_patterns, lambda: mixed_lines(count)),
        "all-mixed-grouped": (grouped, lambda: mixed_lines(count)),
        "all-unicode-25": (all_patterns, lambda: application_lines(count, unicode_percent=25)),
        "all-unicode-100": (all_patterns, lambda: application_lines(count, unicode_percent=100)),
        "http-sparse": (http, lambda: application_lines(count)),
        "http-mixed": (http, lambda: mixed_lines(count)),
        "http-numeric": (http, lambda: numeric_lines(count)),
        "all-numeric": (all_patterns, lambda: numeric_lines(count)),
        "all-examples": (all_patterns, pattern_examples),
        "all-examples-grouped": (grouped, pattern_examples),
    }


def encode(value):
    if is_dataclass(value):
        return {field.name: getattr(value, field.name) for field in fields(value)}
    if isinstance(value, bytes):
        return value.hex()
    if callable(value):
        return f"{value.__module__}.{value.__qualname__}"
    raise TypeError(type(value))


def digest(value):
    # Preserve mapping order, excerpt boundaries and packed per-pattern spans.
    data = json.dumps(value, default=encode, separators=(",", ":"))
    return sha256(data.encode("utf-8")).hexdigest()


def measure_core(lines, patterns, combined, *, prefilter_factory=None):
    from logreader.cancellation import CancellationToken
    from logreader.core import analyze_lines

    token = CancellationToken()
    start = perf_counter()
    options = {}
    if prefilter_factory:
        options["regex_prefilter"] = prefilter_factory(patterns, lines=lines)
    result = analyze_lines(lines, patterns, combined=combined, line_offset=LINE_OFFSET,
                           cancellation=token, **options)
    return result, perf_counter() - start


def measure_worker(lines, patterns, combined):
    from logreader.workers.analysis_worker import AnalysisWorker

    # Use the worker's own timer and interactive cancellation, without queueing or rendering.
    worker = AnalysisWorker(1, lines, patterns, combined, line_offset=LINE_OFFSET)
    completed, errors = [], []
    worker.signals.completed.connect(lambda _, result, seconds: completed.append((result, seconds)))
    worker.signals.failed.connect(lambda _, error: errors.append(error))
    worker.run()
    if not completed:
        raise RuntimeError(errors[0] if errors else "Worker returned no result")
    return completed[0]


def measure(name, config, source, repeats, runner, baseline):
    lines = tuple(source())
    patterns = config.search_patterns()
    combined = config.combined_view
    inputs = digest((lines, patterns, combined, LINE_OFFSET))
    if baseline and baseline["input_sha256"] != inputs:
        raise ValueError(f"{name} inputs differ from the baseline")

    runner(lines[:100], patterns, combined)
    times = []
    expected = baseline["result_sha256"] if baseline else None
    for _ in range(repeats):
        gc.collect()
        result, seconds = runner(lines, patterns, combined)
        times.append(round(seconds * 1000, 3))
        actual = digest(result)
        if expected is not None and expected != actual:
            raise ValueError(f"{name} result differs, expected {expected}, got {actual}")
        expected = actual
        counts = result.category_match_counts
        del result
    row = {
        "lines": len(lines), "non_ascii_lines": sum(not line.isascii() for line in lines),
        "patterns": len(patterns), "context": config.context, "combined": combined,
        "input_sha256": inputs, "result_sha256": actual, "category_match_counts": counts,
        "times_ms": times, "median_ms": median(times),
    }
    if baseline:
        row["speedup"] = round(baseline["median_ms"] / row["median_ms"], 3)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lines", type=int, default=10_000, help="Lines per generated case")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--case", action="append", help="Run only the named case (repeatable)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--worker", action="store_true", help="Time AnalysisWorker.run synchronously")
    mode.add_argument("--qt-prefilter", action="store_true", help="Enable optional Qt regex prefiltering")
    parser.add_argument("--revision", help="Load the analysis package from this Git revision")
    parser.add_argument("--compare", type=Path, help="Check inputs and results against a saved JSON run")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if min(args.lines, args.repeats) < 1:
        parser.error("Lines and repeats must be positive")
    if args.compare and args.output and args.compare.resolve() == args.output.resolve():
        parser.error("Use separate files for the baseline and output")

    with TemporaryDirectory() as directory:
        revision = subprocess.check_output(
            ["git", "rev-parse", "--verify", "--end-of-options", f"{args.revision or 'HEAD'}^{{commit}}"],
            cwd=ROOT, text=True,
        ).strip()
        source = ROOT
        if args.revision:
            # Python can import directly from a zip, keeping the checkout and installed package intact.
            source = Path(directory) / "reference.zip"
            subprocess.run(["git", "archive", "--format=zip", "-o", source, revision, "src/logreader"],
                           cwd=ROOT, check=True)
        sys.path.insert(0, str(source / "src"))
        from logreader import core

        if not Path(core.__file__).is_relative_to(source / "src"):
            raise RuntimeError(f"Unexpected analysis engine location {core.__file__}")
        cases = workloads(args.lines)
        runner = measure_worker if args.worker else measure_core
        if args.qt_prefilter:
            from logreader.qt_prefilter import prepare_ascii_prefilter

            runner = partial(measure_core, prefilter_factory=prepare_ascii_prefilter)
        report = {
            "revision": revision, "working_tree": not args.revision,
            "python": sys.version, "platform": platform.platform(), "worker": args.worker,
            "repeats": args.repeats, "line_offset": LINE_OFFSET, "cases": {},
        }
        if not args.worker:
            report["qt_prefilter"] = args.qt_prefilter
        if args.worker or args.qt_prefilter:
            from PySide6 import __version__ as pyside_version
            from PySide6.QtCore import qVersion

            report.update(pyside=pyside_version, qt=qVersion())
        baseline = None
        if args.compare:
            baseline = json.loads(args.compare.read_text(encoding="utf-8"))
            if baseline["worker"] != args.worker:
                parser.error("Compare the same worker or core mode")
            report["compared_to"] = baseline["revision"]
        # A saved run may predate workloads or cover only a subset.
        for name in args.case or (baseline["cases"] if baseline else cases):
            if name not in cases:
                parser.error(f"Unknown case {name}. Choose from {', '.join(cases)}")
            if baseline and name not in baseline["cases"]:
                parser.error(f"No baseline for {name}")
            previous = baseline["cases"][name] if baseline else None
            row = measure(name, *cases[name], args.repeats, runner, previous)
            report["cases"][name] = row
            comparison = f"  {row['speedup']:.2f}x, results equal" if baseline else ""
            print(f"{name:24} {row['lines']:7} lines  {row['median_ms']:10.3f} ms{comparison}", flush=True)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
