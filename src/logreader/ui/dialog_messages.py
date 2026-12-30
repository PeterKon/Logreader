"""Short explanations shared by validation and recovery dialogs."""

import re

from ..appearance import AppearanceSettings
from ..config import ADVANCED_PATTERN_KEYS
from ..filter_snapshot import FilterSnapshot


def pattern_counts(filters: FilterSnapshot, *, short=False) -> str:
    advanced = sum(key in ADVANCED_PATTERN_KEYS for key in filters.enabled_patterns)
    common = len(filters.enabled_patterns) - advanced
    text = len(filters.custom_patterns)
    regex = len(filters.regex_patterns)
    parts = []
    for count, kind in ((common, "common"), (advanced, "advanced")):
        if count:
            suffix = "" if short else " pattern" if count == 1 else " patterns"
            parts.append(f"{count:,} {kind}{suffix}")
    if text:
        suffix = "" if short else " match" if text == 1 else " matches"
        parts.append(f"{text:,} text{suffix}")
    if regex:
        parts.append(f"{regex:,} regex" if regex == 1 else f"{regex:,} regexes")
    if not parts:
        return "No patterns"
    counts = ", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else parts[0]
    disabled = sum(not entry.enabled for entry in (*filters.custom_patterns, *filters.regex_patterns))
    return f"{counts} ({disabled:,} disabled)" if disabled else counts


def settings_rows(settings: FilterSnapshot | AppearanceSettings) -> tuple[tuple[str, str], ...]:
    if isinstance(settings, AppearanceSettings):
        return (("Font", settings.font_family),
                ("Zoom", f"{settings.font_size_points:g} pt"),
                ("Line wrapping", "On" if settings.line_wrapping else "Off"))
    context = f"{settings.context:,} line{'s' if settings.context != 1 else ''} before and after"
    return (
        ("Patterns", pattern_counts(settings, short=True)),
        ("Context", context if settings.context else "Off"),
        ("Max lines scanned", f"{settings.max_lines_scanned:,}"),
        ("Combined view", "On" if settings.combined_view else "Off"),
        ("Line spacing", "On" if settings.separate_entries else "Off"),
    )


def access_denied(error: Exception | str) -> bool:
    if isinstance(error, BaseException) and isinstance(error.__cause__, PermissionError):
        return True
    text = str(error).casefold()
    return isinstance(error, PermissionError) or any(
        phrase in text for phrase in ("access is denied", "access denied", "permission denied", "[winerror 5]", "[errno 13]")
    )


def with_reason(error: Exception | str, advice: str) -> str:
    return f"Access denied. {advice}" if access_denied(error) else advice


def session_advice(error: Exception, *, previous=False) -> str:
    reason = str(error.__cause__ or error)
    if reason.startswith("Unsupported session version"):
        return ("This session uses an unsupported format. Choose another session or open it "
                "with a compatible version of Logreader.")
    if reason == "Session contains duplicate tab paths":
        return "Two tabs point to the same file. Choose a session with a different file in each tab."
    if "session save time" in reason.lower():
        return "The saved time is invalid. Open your files again or choose a saved session from File."
    if access_denied(error) or isinstance(error.__cause__, OSError):
        return with_reason(error, "Check that the session file is available and you have permission to read it.")
    if previous:
        return "Open your files again or choose a saved session from File."
    return "Check that this is a complete Logreader session file or choose a different session."


def regex_advice(error: Exception | str) -> str:
    text = str(error)
    for problem, instruction in (
        ("missing ), unterminated subpattern", "Add a closing parenthesis for the group"),
        ("unterminated character set", "Add a closing bracket for the character set"),
        ("unbalanced parenthesis", "Check the closing parenthesis"),
        ("nothing to repeat", "Add a pattern before the repetition operator"),
    ):
        match = re.search(re.escape(problem) + r" at position (\d+)", text)
        if match:
            return f"{instruction} at position {match[1]}."
    if isinstance(error, (OverflowError, RecursionError)):
        return "Simplify the regular expression. It’s too large or deeply nested."
    return f"Invalid regex: {text}"
