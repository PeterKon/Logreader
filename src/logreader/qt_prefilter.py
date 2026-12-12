"""Optional ASCII candidate checks for the built-in advanced patterns."""

from hashlib import sha256
import re
from threading import Lock

from PySide6.QtCore import QRegularExpression

from .cancellation import AnalysisCancelled
from .config import PATTERN_PRESETS_BY_KEY
from .core import RegexCheck, RegexPrefilter, SearchPattern


# Pin the reviewed expressions. Edits to a built-in must fall back to Python
# until its flags, character classes, boundaries and lookarounds are rechecked.
_REVIEWED = {
    "http_4xx": "ab10ae86d6223a84632963c2730db4dabc3694024d23a08312bb192c4f585fd4",
    "http_5xx": "c35954af92ba37e96895fd7f55c00875f6365890cc623ca3daef77ebea89aa43",
    "connection_failures": "fdbafdc191fcfcf091b1d8f15e5a121808db2616fe8e6315a761f90d07afc7f9",
    "reachability_timeouts": "9e06e834a18ce1e7eef5fff4a012723bddf0024c99f8af9040388b70dc067a94",
    "tls_certificates": "369412783eb380c5cf0228ef308ed0aad90c150daa4d9b8e0d5a41259e344a30",
    "access_credentials": "5c712e25dac016262951c0542ea2aa92548527db494bc4186f77ad2b2f8815f8",
    "configuration_startup": "dfd80f51d238f2ff340d9d344da05f5975abc1528f6cd1555a4b4cdcd01d9c53",
    "data_parsing": "3efda4225faa02f7e14132f53755395006a5dc3bce53ff43bce5091ba362f389",
    "services_jobs": "2f47c9f45759e559f39206a0d8c89f065891122d5a47953387994cf87d2d8b53",
    "database_connections": "059d6674e52dc6d692788929f8c75c52a580e2bbdd1641e07fada4be455855cb",
    "database_queries": "6318ffda7698e550809abd04c88b23b9a3f4800250b113a899662a895c5d01ff",
    "database_transactions": "a5cff1185f61de45ba2762732d109244cb8486a5146f1991c12799747a94de65",
    "files_storage": "7bad38cd621583ac0f7d809511751dc3a9557a902cc5d86b8a2e74e2b8f84b67",
    "memory_resources": "4dad17cc8778beebe1573a1e32f80900e6745fc4318d315a6f646e5d8911b0e1",
    "crashes_hangs": "be418fef9ffa0b60ced86434fb832d8f8c0908e1cc714efbb87286f7ba2b1899",
}

# Only full, fixed groups share a first pass. Configuration/startup uses
# a different leading assertion, so it always runs independently.
_GROUPS = (
    ("connection_failures", "reachability_timeouts", "tls_certificates"),
    ("access_credentials", "data_parsing", "services_jobs"),
    ("database_connections", "database_queries", "database_transactions"),
    ("files_storage", "memory_resources", "crashes_hangs"),
)

# Bounded by the reviewed individual expressions and four complete groups.
# Never store a request, predicate, subject or match object here.
_compiled: dict[str, QRegularExpression] = {}
_compile_lock = Lock()

# A leading literal lets Python skip straight to the next 4 or 5. Leave
# both digit boundaries and all HTTP context checks to the original matcher.
_HTTP_CANDIDATES = {
    "http_4xx": re.compile(r"4[0-9]{2}"),
    "http_5xx": re.compile(r"5[0-9]{2}"),
}


def _expression_copy(needle: str) -> QRegularExpression | None:
    # QRegularExpression is reentrant and implicitly shared. Protect access
    # to the prototype, then match on an analysis-local copy without a lock.
    with _compile_lock:
        prototype = _compiled.get(needle)
        if prototype is None:
            prototype = QRegularExpression(needle)
            if not prototype.isValid():
                return None
            prototype.optimize()
            _compiled[needle] = prototype
        return QRegularExpression(prototype)


def _compatible(pattern: SearchPattern) -> bool:
    preset = PATTERN_PRESETS_BY_KEY.get(pattern.key)
    return (
        pattern.key in _REVIEWED and preset is not None and preset.is_regex
        and pattern.is_regex and pattern.case_sensitive
        and not (pattern.exclude or pattern.exclusive or pattern.excluded_substrings)
        and pattern.match_validator is preset.match_validator
        and pattern.needle == preset.needle
        and sha256(pattern.needle.encode("utf-8")).hexdigest() == _REVIEWED[pattern.key]
    )


def _group_check(keys: tuple[str, ...]) -> RegexCheck | None:
    # Every reviewed branch here begins with (?ix) and the same word
    # boundary. Check that boundary just once at each potential position.
    branches = []
    for key in keys:
        needle = PATTERN_PRESETS_BY_KEY[key].needle
        body = needle.removeprefix("(?ix)").lstrip()
        if not needle.startswith("(?ix)") or not body.startswith(r"\b"):
            return None
        branches.append(body[2:])
    expression = _expression_copy(r"(?ix)\b(?:" + "|".join(branches) + ")")
    if expression is None:
        return None

    # Shared by the three checks in this analysis only. A group hit still
    # needs individual checks, including for overlapping patterns.
    previous = None
    possible = True

    def may_match(line: str) -> bool:
        nonlocal previous, possible
        if line is not previous:
            match = expression.match(line)
            possible = not match.isValid() or match.hasMatch() or match.hasPartialMatch()
            previous = line
        return possible

    return may_match


def prepare_ascii_prefilter(
    patterns: tuple[SearchPattern, ...], *, lines: tuple[str, ...] | None = None,
) -> RegexPrefilter:
    """Build analysis-local checks, compiling each group on its first member."""
    selected = {p.key: p for p in patterns if p.is_regex and _compatible(p)}
    # Cold compilation costs more than scanning about 16 KiB of ASCII here.
    # Bound the estimate so large documents need no extra pass. Small scans
    # can still use the cheap HTTP checks and any warm individual expressions.
    if (lines is not None and len(lines) < 2048
            and sum(len(line) for line in lines if line.isascii()) < 16 * 1024):
        with _compile_lock:
            selected = {key: p for key, p in selected.items()
                        if key in _HTTP_CANDIDATES or p.needle in _compiled}
        groups = {}
    else:
        groups = {key: keys for keys in _GROUPS if all(k in selected for k in keys) for key in keys}
    checks = {}

    def prepare(pattern: SearchPattern) -> RegexCheck | None:
        if selected.get(pattern.key) is not pattern:
            return None
        try:
            keys = groups.get(pattern.key)
            if keys is not None and keys not in checks:
                checks[keys] = _group_check(keys)
            return _compile_check(pattern, checks.get(keys))
        except AnalysisCancelled:
            raise
        except Exception:  # Invalid or unavailable Qt expressions leave Python in charge.
            return None

    return prepare


def compile_ascii_prefilter(pattern: SearchPattern) -> RegexCheck | None:
    """Prepare an individual check without grouping."""
    return prepare_ascii_prefilter((pattern,))(pattern)


def _compile_check(pattern: SearchPattern, group: RegexCheck | None) -> RegexCheck | None:
    http = _HTTP_CANDIDATES.get(pattern.key)
    if http is not None:
        return lambda line: http.search(line) is not None

    # Group misses need no individual Qt compilation. The reviewed patterns
    # supply their own inline flags, including (?ix).
    needle = PATTERN_PRESETS_BY_KEY[pattern.key].needle
    python = re.compile(needle)
    expression = _expression_copy(needle) if group is None else None
    if group is None and expression is None:
        return None
    disabled = False

    def may_match(line: str) -> bool | re.Match[str]:
        nonlocal expression, disabled
        if disabled:
            return True
        try:
            if group is not None and not group(line):
                return False
            if expression is None:
                expression = _expression_copy(needle)
                if expression is None:
                    disabled = True
                    return True
            match = expression.match(line)
            if not match.isValid() or match.hasPartialMatch():
                return True
            if not match.hasMatch():
                return False
            # On printable ASCII a Qt start offset is also a Python index.
            # Python determines the span. Only skip finditer if Qt rules out
            # another occurrence after Python's non-overlapping match.
            single = python.match(line, match.capturedStart())
            if single is None:
                return True
            following = expression.match(line, single.end())
            if not following.isValid() or following.hasMatch() or following.hasPartialMatch():
                return True
            return single
        except AnalysisCancelled:
            raise
        except Exception:
            # Disable only this analysis's copy after a binding failure.
            disabled = True
            return True

    return may_match
