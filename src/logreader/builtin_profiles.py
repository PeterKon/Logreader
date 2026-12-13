"""Read-only profiles bundled with Logreader."""

from .filter_snapshot import FilterSnapshot, PatternSnapshot
from .profiles import Profile


_RETRY_TOTAL = r"(?:\s+of\s+|\s*/\s*)[1-9][0-9]*"
_SUCCESS = (
    r"[:,-]?\s+(?:(?:later|finally|eventually|has|was)\s+)?"
    r"(?:succeeded|success(?:ful)?|completed\s+successfully)"
)

# Bare numbers could be limits or delays. Require a total, an attempt marker or time units.
_RETRY_PROGRESS = (
    r"\bretry(?:ing)?\b(?:\s+request\b)?(?:\.{3}|[,:])?\s*(?:"
    rf"[\[(]?(?:(?:attempt:?\s+)?#?[1-9][0-9]*{_RETRY_TOTAL}"
    r"|(?:attempt:?\s+#?|#)[1-9][0-9]*)\b(?!\.[0-9]|\s*(?:/|of\b))"
    rf"(?![)\]]?{_SUCCESS}\b)[)\]]?"
    r"|(?:in|after)\s+[0-9]+(?:\.[0-9]+)?\s*(?:ms|milliseconds?|s|sec(?:ond)?s?|m|min(?:ute)?s?)"
    r"\b)"
)

# Guard the individual phrase so a later recovery on the same line still matches.
_SUCCESSFUL_RETRY = (
    r"\b(?<!\bno\s)(?<!\bnot\s)(?<!\b0\s)(?<!\bif\s)(?<!\bif\sthe\s)(?:"
    rf"retry(?:ing)?(?:\s+[\[(]?(?:attempt:?\s+)?#?[1-9][0-9]*(?:{_RETRY_TOTAL})?[)\]]?)?{_SUCCESS}"
    r"|(?:succeeded|successful(?:ly)?)\s+(?:on|after)\s+(?:(?:a|1)\s+retry|[1-9][0-9]*\s+retries|retry)"
    r"|successfully\s+retried|(?<!\bnot\sa\s)(?<!\bwithout\sa\s)successful\s+retry"
    r""")\b(?!\s+(?:count|rate|ratio|metrics?)\b|["']?\s*[:=?]\s*["']?(?:false|0|no)\b)"""
)

BUILTIN_PROFILES = (
    Profile(
        "Service failures / recovery",
        FilterSnapshot(
            enabled_patterns=("connection_failures", "reachability_timeouts", "tls_certificates", "services_jobs"),
            custom_patterns=(PatternSnapshot("connection restored"),),
            regex_patterns=(
                PatternSnapshot(_RETRY_PROGRESS, name="Retry progress"),
                PatternSnapshot(_SUCCESSFUL_RETRY, name="Successful retry"),
            ),
            context=5,
            combined_view=True,
        ),
    ),
)
