"""Small helpers for the text that comes from the providers.

The text of a provider can hold anything. A control character can move
the cursor of the terminal. A line can look like a formula of a
spreadsheet. A tag can be left open. The helpers here make that text
safe to show and safe to write.
"""

import re
from typing import Any, Iterable, List, Optional

# The control characters that must never reach the terminal. It is the C0
# block without the tab, the line feed and the carriage return, plus DEL
# and the C1 block.
CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")

# The characters that make a spreadsheet read a cell as a formula.
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")

# The white space of one line.
_SPACES = re.compile(r"\s+")


def clean_text(value: Any) -> str:
    """Return the text without the control characters.

    The tab and the line feed are kept, because a text can have more
    than one line. Everything else that is a control character is
    dropped, because it has no meaning in the text of a place.
    """
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    return CONTROL_CHARS.sub("", value)


def one_line(value: Any) -> str:
    """Return the text on one line, without the control characters.

    The white space of the text becomes a single space, so a field of a
    table never breaks the table apart.
    """
    return _SPACES.sub(" ", clean_text(value)).strip()


def csv_safe(value: Any) -> str:
    """Return the text so that a spreadsheet cannot read it as a formula.

    A cell that starts with a character that a spreadsheet reads as the
    start of a formula gets a quote in front of it. The quote is a part
    of the cell, so the text itself is not changed.
    """
    text = clean_text(value)
    if text.startswith(FORMULA_PREFIXES):
        return "'" + text
    return text


def clean_value(value: Any) -> Any:
    """Return the value without the control characters of its texts.

    A text, a list and a dict are cleaned. Every other value is kept as
    it is.
    """
    if isinstance(value, str):
        return clean_text(value)
    if isinstance(value, dict):
        return {key: clean_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean_value(item) for item in value]
    return value


def dedupe(values: Iterable[Any]) -> List[Any]:
    """Return the values without the ones that are already there."""
    result: List[Any] = []
    for value in values:
        if value is None:
            continue
        if isinstance(value, str):
            value = value.strip()
            if not value:
                continue
        if value not in result:
            result.append(value)
    return result


def to_float(value: Any) -> Optional[float]:
    """Return the value as a float. Return None when it cannot be read."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def to_int(value: Any) -> Optional[int]:
    """Return the value as a whole number. Return None when it cannot be read."""
    number = to_float(value)
    if number is None:
        return None
    return int(number)
