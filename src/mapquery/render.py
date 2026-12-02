"""Rendering of the answers.

Every format is built from a list of rows and an ordered list of column
keys. One row is a dict and one column is one key of that dict. A command
fills the rows and the columns, and the functions here do the rest.

There are three formats:

- table: a text table for the terminal.
- json: the whole answer as one JSON object.
- csv: the rows as comma separated values.
"""

import csv
import io
import json
import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Sequence

from rich.console import Console
from rich.table import Table

from .config import PROVIDER_KEY_ENV
from .models import ProviderResult, ProviderStatus

# The width of the text table. It is wide enough for a Chinese address.
TABLE_WIDTH = 120

# The text that is shown when there is nothing to show.
NO_RESULTS = "No results."

# The text that is shown for an empty cell.
EMPTY_CELL = "-"


def _is_numeric(rows: List[Dict[str, Any]], column: str) -> bool:
    """Return True when every value of a column is a number."""
    seen = False
    for row in rows:
        value = row.get(column)
        if value is None or value == "":
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        seen = True
    return seen


def _cell(value: Any) -> str:
    """Return one value as text for the table."""
    if value is None:
        return EMPTY_CELL
    if isinstance(value, str):
        return value if value else EMPTY_CELL
    return str(value)


def render_table(
    rows: List[Dict[str, Any]],
    columns: Sequence[str],
    title: Optional[str] = None,
) -> str:
    """Return the rows as a text table.

    A column with only numbers in it is aligned to the right. A column
    with text in it is aligned to the left. An empty list of rows gives
    a short line that says that there are no results.
    """
    if not rows:
        return NO_RESULTS

    numeric = dict((column, _is_numeric(rows, column)) for column in columns)

    table = Table(title=title, header_style="bold", show_edge=False)
    for column in columns:
        justify = "right" if numeric[column] else "left"
        table.add_column(str(column), justify=justify, overflow="fold")

    for row in rows:
        table.add_row(*[_cell(row.get(column)) for column in columns])

    buffer = io.StringIO()
    console = Console(
        file=buffer,
        width=TABLE_WIDTH,
        no_color=True,
        highlight=False,
        soft_wrap=False,
    )
    console.print(table)
    return buffer.getvalue().rstrip("\n")


def render_json(payload: Any) -> str:
    """Return the payload as JSON text.

    The Chinese names stay readable, so ensure_ascii is off.
    """
    return json.dumps(payload, indent=2, ensure_ascii=False, default=str)


def render_csv(rows: List[Dict[str, Any]], columns: Sequence[str]) -> str:
    """Return the rows as comma separated values, with a header row."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(list(columns))
    for row in rows:
        writer.writerow([_cell(row.get(column)) for column in columns])
    return buffer.getvalue().rstrip("\n")


# The name of the root element of the XML output.
XML_ROOT = "mapquery"

# The characters that a name of a key may hold in YAML.
_YAML_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_.\-]*$")

# The characters that a name of a key may hold in XML.
_XML_NAME = re.compile(r"[^A-Za-z0-9_.\-]")

# The characters that have to be escaped in a text of YAML.
_YAML_ESCAPES = {
    "\\": "\\\\",
    '"': '\\"',
    "\n": "\\n",
    "\r": "\\r",
    "\t": "\\t",
}


def _yaml_text(text: str) -> str:
    """Return the text as one YAML value.

    Every text is quoted, so a value that holds a colon, a dash, a line
    break or a word of another script stays one value. The text of a
    provider is never taken apart.
    """
    out = []
    for char in text:
        escape = _YAML_ESCAPES.get(char)
        if escape is not None:
            out.append(escape)
        elif ord(char) < 0x20 or ord(char) == 0x7F:
            out.append("\\x{0:02x}".format(ord(char)))
        else:
            out.append(char)
    return '"' + "".join(out) + '"'


def _yaml_key(key: Any) -> str:
    """Return the name of a key as YAML holds it."""
    text = str(key)
    if _YAML_KEY.match(text):
        return text
    return _yaml_text(text)


def _yaml_value(value: Any) -> str:
    """Return a value as YAML holds it."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return _yaml_text(repr(value))
        return repr(value)
    if isinstance(value, str):
        return _yaml_text(value)
    if isinstance(value, dict):
        return "{}"
    if isinstance(value, (list, tuple)):
        return "[]"
    return _yaml_text(str(value))


def _yaml_block(value: Any, indent: int, lines: List[str]) -> None:
    """Write a value as the lines of YAML."""
    pad = "  " * indent

    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, (dict, list, tuple)) and len(item) > 0:
                lines.append("{0}{1}:".format(pad, _yaml_key(key)))
                _yaml_block(item, indent + 1, lines)
            else:
                lines.append(
                    "{0}{1}: {2}".format(pad, _yaml_key(key), _yaml_value(item))
                )
        return

    if isinstance(value, (list, tuple)):
        for item in value:
            if isinstance(item, dict) and len(item) > 0:
                entries = list(item.items())
                key, first = entries[0]
                if isinstance(first, (dict, list, tuple)) and len(first) > 0:
                    lines.append("{0}- {1}:".format(pad, _yaml_key(key)))
                    _yaml_block(first, indent + 2, lines)
                else:
                    lines.append(
                        "{0}- {1}: {2}".format(pad, _yaml_key(key), _yaml_value(first))
                    )
                if len(entries) > 1:
                    _yaml_block(dict(entries[1:]), indent + 1, lines)
            elif isinstance(item, (list, tuple)) and len(item) > 0:
                lines.append("{0}-".format(pad))
                _yaml_block(item, indent + 1, lines)
            else:
                lines.append("{0}- {1}".format(pad, _yaml_value(item)))
        return

    lines.append("{0}{1}".format(pad, _yaml_value(value)))


def render_yaml(payload: Any) -> str:
    """Return the payload as YAML text.

    The text of a provider is never taken apart. A value that holds a
    colon, a dash or a line break stays one value, because every text is
    quoted.
    """
    lines: List[str] = []
    if isinstance(payload, (dict, list, tuple)) and len(payload) > 0:
        _yaml_block(payload, 0, lines)
    else:
        lines.append(_yaml_value(payload))
    return "\n".join(lines)


def _xml_name(key: Any) -> str:
    """Return the name of a key as XML holds it."""
    name = _XML_NAME.sub("_", str(key)).strip()
    if not name:
        return "value"
    if not (name[0].isalpha() or name[0] == "_"):
        name = "_" + name
    return name


def _xml_value(element: Any, value: Any) -> None:
    """Write a value inside an element of XML."""
    if isinstance(value, dict):
        for key, item in value.items():
            _xml_value(ET.SubElement(element, _xml_name(key)), item)
        return
    if isinstance(value, (list, tuple)):
        for item in value:
            _xml_value(ET.SubElement(element, "item"), item)
        return
    if value is None:
        # XML has no null. The element stays empty and says so.
        element.set("nil", "true")
        return
    if isinstance(value, bool):
        element.text = "true" if value else "false"
        return
    if isinstance(value, float):
        element.text = repr(value)
        return
    element.text = str(value)


def render_xml(payload: Any) -> str:
    """Return the payload as XML text.

    The text of a provider is never taken apart. A value that has no
    value is an empty element with the attribute nil="true".
    """
    root = ET.Element(XML_ROOT)
    _xml_value(root, payload)
    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    text = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return text.decode("utf-8").rstrip("\n")


def render_result(
    rows: List[Dict[str, Any]],
    columns: Sequence[str],
    payload: Any,
    fmt: str,
) -> str:
    """Return the answer in one format.

    The format is "table", "json", "csv", "yaml" or "xml". The JSON,
    the YAML and the XML formats use the payload. The table and the CSV
    use the rows and the columns.
    """
    if fmt == "json":
        return render_json(payload)
    if fmt == "csv":
        return render_csv(rows, columns)
    if fmt == "yaml":
        return render_yaml(payload)
    if fmt == "xml":
        return render_xml(payload)

    title = None
    if isinstance(payload, dict):
        title = payload.get("title")
    return render_table(rows, columns, title)


def status_detail(result: ProviderResult) -> str:
    """Return the short reason of one provider answer."""
    status = result.status

    if status == ProviderStatus.OK:
        parts = [str(result.channel)]
        if result.cached:
            parts.append("cached")
        parts.append("{0} ms".format(result.elapsed_ms))
        return ", ".join(parts)
    if status == ProviderStatus.NOT_CONFIGURED:
        return "no {0}".format(PROVIDER_KEY_ENV.get(result.provider, "API key"))
    if status == ProviderStatus.NOT_SUPPORTED:
        return "the channel cannot do this"
    if status == ProviderStatus.RATE_LIMITED:
        return "the rate limit was hit"
    if status == ProviderStatus.TIMEOUT:
        return "the request timed out"
    return result.error or "the request failed"


def render_status_line(results: Dict[str, ProviderResult]) -> str:
    """Return one line that says what every provider did.

    The line looks like this:

        baidu: ok (direct, 142 ms) | amap: not_configured (no AMAP_API_KEY)

    A provider that is rate limited is not the same as a provider with no
    results, so the status is always spelled out. An answer that came from
    the cache says so.
    """
    parts: List[str] = []
    for name in results:
        result = results[name]
        parts.append("{0}: {1} ({2})".format(name, result.status, status_detail(result)))
    return " | ".join(parts)


def render_verbose_details(results: Dict[str, ProviderResult]) -> str:
    """Return the extra lines of the verbose mode.

    Every provider gets one line. It holds the channel, the time, the
    number of attempts, the place the answer came from and the quota
    headers of the answer, when there are any.
    """
    lines: List[str] = []
    for name in results:
        result = results[name]
        line = "{0}: channel {1}, {2} ms, {3} attempt(s)".format(
            name, result.channel, result.elapsed_ms, result.attempts
        )
        if result.cached:
            line += ", from the cache"
        elif result.attempts == 0:
            # No request was made, so nothing came from the network.
            line += ", no request was made"
        else:
            line += ", from the network"
        if result.quota:
            line += ", quota " + ", ".join(
                "{0}={1}".format(key, result.quota[key]) for key in sorted(result.quota)
            )
        lines.append(line)
    return "\n".join(lines)


def render_status_payload(results: Dict[str, ProviderResult]) -> Dict[str, Any]:
    """Return the provider answers as data, for the JSON output."""
    payload: Dict[str, Any] = {}
    for name in results:
        result = results[name]
        payload[name] = {
            "status": str(result.status),
            "channel": str(result.channel),
            "elapsed_ms": result.elapsed_ms,
            "attempts": result.attempts,
            "cached": result.cached,
            "quota": result.quota or {},
            "detail": status_detail(result),
            "error": result.error,
        }
    return payload
