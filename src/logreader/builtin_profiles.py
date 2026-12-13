"""Read-only profiles bundled with Logreader."""

from .config import DATABASE_PATTERN_KEYS
from .filter_snapshot import FilterSnapshot, PatternSnapshot
from .network_matchers import HTTP_METHOD_PATTERN
from .profiles import Profile
from .regex_presets import UNIX_PATH_PATTERN, WINDOWS_PATH_PATTERN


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

# A standalone cause can be free text. In a prefixed message or after a .NET
# inner-exception arrow, require an exception type to avoid matching prose.
_EXCEPTION_CAUSE = (
    r"(?:^|(?<=[|\]]))\s*Caused by:\s+\S+"
    r"|(?:\bCaused by:|--->)\s+(?:[\w$+]+\.)*[\w$+]*(?:Exception|Error|Throwable)\b"
)

# Match level columns and structured fields without treating arbitrary mentions
# of FATAL or CRITICAL in a message as the severity of that entry.
_LEVEL_KEY = r"(?i:log\.level|level(?:name)?|lvl|severity(?:_?text)?)"
_SEVERE_LOG_LEVELS = (
    r"(?:^\s*|(?<=[\[<(|\]])\s*|(?<=\s-)\s+"
    r"|(?:(?<=:\d\d)|(?<=\d{3})|(?<=\dZ)|(?<=\bUTC))\s+"
    r"|(?<=:)\s*(?=(?:FATAL|CRITICAL):)"
    rf"""|(?:^|["']){_LEVEL_KEY}["']?\s*[:=]\s*["']?"""
    rf"""|(?<![\w.-])(?<!(?i:\blog)\s){_LEVEL_KEY}\s*=\s*["']?)"""
    r"""(?:FATAL|CRITICAL)(?:["']|(?=$|[\s:|\])>]))"""
    r"(?!\s+(?i:section|path|count|threshold)\b|(?:\s+errors?)?\s*[:=]\s*0\b)"
)

# Require the response status immediately after the request, never a byte count.
_FAVICON_404 = (
    r'(?:"|^\s*)(?:GET|HEAD)\s+/favicon\.ico(?:\?[^"\s]*)?\s+'
    r'HTTP/[0-9]+(?:\.[0-9]+)?"\s+404(?=\s|$)'
)

# In access logs the request precedes the quoted referrer and user agent.
# Also recognize explicit request targets in application logs.
_API_REQUEST = (
    rf'(?:^[^"]*"?\b{HTTP_METHOD_PATTERN}\s+'
    r"""|(?<![\w./?&-])(?:url|path|uri|route|request_uri)["']?\s*[:=]\s*["']?)"""
    r"""(?:https?://[^/\s"'?#]+)?/api(?=[/?\s"',]|$)"""
)

# Leave ERROR: and EXCEPTION: to the common patterns. Accept mixed case at
# the start of a line, in a bracketed level or in an explicit level field.
_FAILURE_LEVEL = r"(?:ERROR(?!:)|EXCEPTION(?!:)|ERR|FTL|FATAL|CRIT(?:ICAL)?|SEVERE|FAIL(?:ED)?)"
_FAILURE_LEVELS = (
    r"(?:(?:^|(?<=[\[<|])|(?<![\w.-])(?<!(?i:\blog)\s)(?<!(?i:\bminimum)\s)"
    rf"""["']?{_LEVEL_KEY}["']?\s*[:=]\s*["']?)(?i:{_FAILURE_LEVEL})"""
    rf"|(?<!\S)(?<!\b0\s)(?<!(?i:\bno)\s)(?<!(?i:\bnot)\s){_FAILURE_LEVEL})"
    r"""(?:["']|(?=$|[\s,:;|}\])>]))(?!\s*=|\s+(?i:count|rate|section)\b)"""
)

# Match an ID field and its value together. Reject placeholders as whole
# values so a legitimate UUID starting with zeroes still qualifies.
_ID_END = r"""(?=$|[\s,;|}\])"'])"""
_REQUEST_ID = (
    r"""(?<![\w./?&-])(?:x-)?(?:request|trace|correlation)[_. -]?id["']?\s*[:=]\s*(["']?)"""
    r"(?!(?:null|none|nil|undefined|unknown|missing|unset|unavailable|not[ _-](?:set|available)"
    rf"|n/?a|true|false|0+(?:[.-]0+)*|info|warn|debug|{_FAILURE_LEVEL})\1{_ID_END})"
    rf"[a-z0-9](?:[a-z0-9._:-]*[a-z0-9])?\1{_ID_END}"
)

# Highlight the duration only. The statement or execution marker distinguishes
# SQL from parse and bind timings, even when the SQL starts on the next line.
_SLOW_SQL = (
    r"(?<![\w.-])duration:\s*0*[1-9][0-9]{3,}(?:\.[0-9]+)?\s*ms"
    r"(?=\s+(?:statement|execute(?:\s+[^\s:]+)?):)"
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
    Profile(
        "Crashes / startup failures",
        FilterSnapshot(
            enabled_patterns=("configuration_startup", "crashes_hangs", "memory_resources"),
            custom_patterns=(
                PatternSnapshot("Traceback (most recent call last):", name="Python traceback", match_case=True),
            ),
            regex_patterns=(
                PatternSnapshot(_EXCEPTION_CAUSE, name="Exception cause", match_case=True),
                PatternSnapshot(_SEVERE_LOG_LEVELS, name="Severe log levels", match_case=True),
            ),
            context=5,
            combined_view=True,
        ),
    ),
    Profile(
        "HTTP errors",
        FilterSnapshot(
            enabled_patterns=("http_4xx", "http_5xx"),
            regex_patterns=(
                PatternSnapshot(_FAVICON_404, name="Favicon 404", exclude=True, match_case=True),
                PatternSnapshot(_API_REQUEST, name="Only /api requests", exclusive=True,
                                enabled=False, match_case=True),
            ),
            context=0,
            combined_view=True,
        ),
    ),
    Profile(
        "Failures with request IDs",
        FilterSnapshot(
            enabled_patterns=(
                "error_colon", "exception", "http_4xx", "http_5xx", "connection_failures",
                "reachability_timeouts", "access_credentials", "services_jobs",
            ),
            regex_patterns=(
                PatternSnapshot(_FAILURE_LEVELS, name="Failure levels", match_case=True),
                PatternSnapshot(_REQUEST_ID, name="Request, trace or correlation ID", exclusive=True),
            ),
            context=1,
            combined_view=True,
        ),
    ),
    Profile(
        "Database issues",
        FilterSnapshot(
            enabled_patterns=DATABASE_PATTERN_KEYS,
            regex_patterns=(
                PatternSnapshot(_SLOW_SQL, name="SQL taking 1 second or more"),
            ),
            context=2,
            combined_view=False,
        ),
    ),
    Profile(
        "File errors with paths",
        FilterSnapshot(
            enabled_patterns=("files_storage",),
            regex_patterns=(
                PatternSnapshot(WINDOWS_PATH_PATTERN, exclusive=True),
                PatternSnapshot(UNIX_PATH_PATTERN, exclusive=True),
            ),
            context=1,
            combined_view=True,
        ),
    ),
)
