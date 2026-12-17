from collections.abc import Callable

_OCTET = r"(?:25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])"
_IPV4 = rf"{_OCTET}(?:\.{_OCTET}){{3}}"
_HEX = r"[0-9A-Fa-f]{1,4}"
_UUID = r"[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}"


def _ipv6_expression() -> str:
    forms = [rf"(?:{_HEX}:){{6}}{_IPV4}", rf"{_HEX}(?::{_HEX}){{7}}"]
    for left in range(8):
        prefix = rf"{_HEX}(?::{_HEX}){{{left - 1}}}" if left else ""
        remaining = 7 - left
        suffix = rf"(?:{_HEX}(?::{_HEX}){{0,{remaining - 1}}})?" if remaining else ""
        if not left:
            suffix = rf"{_HEX}(?::{_HEX}){{0,6}}"
        forms.append(prefix + "::" + suffix)
        if left <= 5:
            forms.append(prefix + rf"::(?:{_HEX}:){{0,{5 - left}}}{_IPV4}")
    # Bare :: needs address context to distinguish it from banner separators.
    forms.append(r'''(?:(?<=\[)::(?=\])|(?<=")::(?=")|(?<=')::(?=')|'''
                 r"(?<==)::|::(?=/[0-9]|%)|(?m:^::$))")
    address = "(?:" + "|".join(forms) + ")"
    zone = r"(?:%[\w~-]+(?:\.[\w~-]+)*)?"
    return rf"(?<![\w:.%|^]){address}{zone}(?![\w:%|$?*+]|\.(?:\w|[*+?]))"


_URL_CHAR = r"[^\s<>\"'`(){}\[\]]"
_URL_PARENS = rf"\((?:{_URL_CHAR}|\({_URL_CHAR}*\))*\)"
_URL_HOST = r"\[[A-Za-z0-9:.%_~-]+\]"
_URL_BODY = rf"(?:{_URL_CHAR}|{_URL_PARENS}|{_URL_HOST})"
_URL_END = rf"(?:[^\s<>\"'`(){{}}\[\].,;:!?]|{_URL_PARENS}|{_URL_HOST})"


# Match separators in the source text, including their JSON-escaped forms.
_SLASH = r"\\?/"


def _windows_path(component: str) -> str:
    backslash = r"\\{1,2}"
    separator = rf"(?:{backslash}|{_SLASH})"
    unc = r"(?:\\\\){1,2}"
    # A lone root backslash can also introduce a JSON control or Unicode escape.
    root = r"(?<!:)(?!\\(?-i:[bfnrt]\b|u[0-9a-fA-F]{4}))" + backslash
    segment = rf"(?:{component}|\.{{1,2}})"
    tail = rf"(?:\.{{1,2}}{separator})*{component}(?:{separator}{segment})*{separator}?"
    drive = rf"[A-Za-z]:{separator}(?:{tail})?"
    drive_relative = rf"[A-Za-z]:{component}(?:{separator}{component})*{separator}?"
    share = rf"{component}(?:{backslash}{component})+(?:{backslash})?"
    volume = rf"(?i:Volume)\{{{_UUID}\}}{backslash}(?:{tail})?"
    device = rf"{component}(?:{backslash}{component})*(?:{backslash})?"
    extended = rf"{unc}[?.]{backslash}(?:{drive}|{volume}|(?i:UNC){backslash}{share}|{device})"
    return rf"(?:{extended}|{unc}{share}|{drive}|{drive_relative}|(?:\.{{1,2}}{separator}|{root}){tail})"


def _unix_path(component: str) -> str:
    slashes = rf"(?:{_SLASH})+"
    prefix = rf"(?:{slashes}(?!\*)|\.{{1,2}}{_SLASH}|~[\w.-]*{_SLASH})"
    segment = rf"(?:{component}|\.{{1,2}})"
    return rf"{prefix}(?:\.{{1,2}}{slashes})*{component}(?:{slashes}{segment})*(?:{_SLASH})?"


def _path_expression(build_path: Callable[[str], str], quoted_character: str, start: str) -> str:
    forms = []
    for quote in ('"', "'"):
        character = quoted_character.format(quote=quote)
        path = build_path(rf"(?={character}*\w){character}+")
        # Try escaped quotes first so the closing \" stays outside the match.
        if quote == '"':
            forms.append(rf'(?<=\\"){path}(?=\\")')
        forms.append(rf"(?<={quote}){path}(?={quote})")
    # Unquoted log tokens need stricter characters than filesystem names.
    character = r"(?:[\w.@+~$!#&=-]|%[0-9A-Fa-f]{2})"
    component = rf"(?={character}*\w){character}+"
    ending = (r"(?:(?<!\.)|(?<=[/\\]\.)|(?<=[/\\]\.\.))"
              r'''(?=$|[\s"'<>()\[\]{},;:]|\.+(?:$|[\s"'<>()\[\]{},;:]))''')
    forms.append(start + build_path(component) + ending)
    return "(?:" + "|".join(forms) + ")"


WINDOWS_PATH_PATTERN = _path_expression(
    _windows_path, r'[^\\/:*?"<>|\x00-\x1f{quote}]', r"(?<![^\s=:(\[{,;])",
)
# A quoted Unix name may contain a backslash unless it starts an escaped separator.
UNIX_PATH_PATTERN = _path_expression(
    _unix_path, r"(?:[^\\/\x00-\x1f{quote}]|\\(?!/))", r"(?<![^\s=(\[{,;])",
)

REGEX_PRESETS = (
    ("Email addresses", r"[\w.!#$%&'*+/=?^`{|}~-]+@[\w-]+(?:\.[\w-]+)+"),
    ("IPv4 addresses", rf"(?<![\w.]){_IPV4}(?!\w|\.\w)"),
    ("IPv6 addresses", _ipv6_expression()),
    ("URLs", rf"(?<![\w@+.-])(?i:[a-z][a-z0-9+.-]*://|www\.){_URL_BODY}*{_URL_END}"),
    ("UUIDs", rf"(?<![\w-]){_UUID}(?![\w-])"),
    ("Windows paths", WINDOWS_PATH_PATTERN),
    ("Unix paths", UNIX_PATH_PATTERN),
    ("MAC addresses", r"(?<![\w.:-])(?i:(?:[0-9a-f]{2}:){5}[0-9a-f]{2}|"
                      r"(?:[0-9a-f]{2}-){5}[0-9a-f]{2}|(?:[0-9a-f]{4}\.){2}[0-9a-f]{4})"
                      r"(?![\w:-]|\.\w)"),
    ("ISO timestamps", r"(?<![\w.+-])[0-9]{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12][0-9]|3[01])"
                       r"[Tt ](?:[01][0-9]|2[0-3]):[0-5][0-9]:(?:[0-5][0-9]|60)"
                       r"(?:[.,][0-9]+)?(?:[Zz]|[+-](?:[01][0-9]|2[0-3])(?::?[0-5][0-9])?)?"
                       r"(?![\w:+-]|[.,][\w.,])"),
)

REGEX_PRESET_NAMES = {expression: name for name, expression in REGEX_PRESETS}
