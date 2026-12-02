"""Tests for the markup formats of the answers.

The YAML and the XML formats hold the same facts as the JSON format. A
text that a provider wrote in prose is never taken apart, so a value that
holds a colon, a dash or a line break stays one value.

No test touches the network.
"""

import xml.etree.ElementTree as ET
from typing import Any, Dict, List

import pytest

from mapquery.render import render_result, render_xml, render_yaml

# A payload with the shape that the commands build.
PAYLOAD: Dict[str, Any] = {
    "command": "detail",
    "query": {"provider": "amap", "uid": "B000A8VWES"},
    "providers": {
        "amap": {
            "status": "ok",
            "channel": "direct",
            "elapsed_ms": 213,
            "cached": False,
        }
    },
    "results": [
        {
            "name": "海底捞火锅(王府井银泰in88店)",
            "business_hours": "周一,周三至周日 09:00-17:00；周二 全天关闭",
            "open_now": False,
            "rating": None,
            "rating_count": 12,
            "avg_cost": 140.4,
            "tags": ["a", "b"],
            "nested": {"x": 1.5, "y": True},
        }
    ],
}


# ----------------------------------------------------------------------
# YAML
# ----------------------------------------------------------------------


def test_the_yaml_holds_every_value() -> None:
    """The YAML holds the values of the payload."""
    text = render_yaml(PAYLOAD)

    assert 'command: "detail"' in text
    assert 'provider: "amap"' in text
    assert "elapsed_ms: 213" in text
    assert "cached: false" in text
    assert "rating_count: 12" in text
    assert "avg_cost: 140.4" in text


def test_the_yaml_keeps_a_prose_text_in_one_value() -> None:
    """The text of a provider is never taken apart."""
    text = render_yaml(PAYLOAD)

    assert 'business_hours: "周一,周三至周日 09:00-17:00；周二 全天关闭"' in text


def test_the_yaml_quotes_a_text_that_holds_a_colon() -> None:
    """A value that holds a colon stays one value."""
    payload = {"query": {"note": "a: b, c"}}

    text = render_yaml(payload)

    assert 'note: "a: b, c"' in text


def test_the_yaml_marks_a_value_that_is_missing() -> None:
    """A value that is null is written as null."""
    text = render_yaml(PAYLOAD)

    assert "rating: null" in text


def test_the_yaml_of_an_empty_payload_still_holds_something() -> None:
    """An empty payload gives one line."""
    assert render_yaml({}) == "{}"


def test_the_yaml_can_be_read_again() -> None:
    """The YAML is valid, so a parser reads the same values back."""
    yaml = pytest.importorskip("yaml")

    assert yaml.safe_load(render_yaml(PAYLOAD)) == PAYLOAD


def test_the_yaml_of_a_small_payload_is_the_same_every_time() -> None:
    """The shape of the YAML does not change under the feet.

    The test holds the text itself, so a change of the shape is seen
    without a parser of YAML.
    """
    payload = {
        "command": "search",
        "results": [{"name": "天安门", "lng": 116.403963, "open": False}],
        "query": {"city": "北京"},
    }

    expected = "\n".join(
        [
            'command: "search"',
            "results:",
            "  - name: \"天安门\"",
            "    lng: 116.403963",
            "    open: false",
            'query:',
            '  city: "北京"',
        ]
    )

    assert render_yaml(payload) == expected


# ----------------------------------------------------------------------
# XML
# ----------------------------------------------------------------------


def test_the_xml_holds_every_value() -> None:
    """The XML holds the values of the payload."""
    root = ET.fromstring(render_xml(PAYLOAD))

    assert root.tag == "mapquery"
    assert root.findtext("command") == "detail"
    assert root.findtext("query/provider") == "amap"
    assert root.findtext("providers/amap/elapsed_ms") == "213"
    assert root.findtext("providers/amap/cached") == "false"
    assert root.findtext("results/item/rating_count") == "12"


def test_the_xml_keeps_a_prose_text_in_one_value() -> None:
    """The text of a provider is never taken apart."""
    root = ET.fromstring(render_xml(PAYLOAD))

    assert root.findtext("results/item/business_hours") == (
        "周一,周三至周日 09:00-17:00；周二 全天关闭"
    )


def test_the_xml_marks_a_value_that_is_missing() -> None:
    """A value that is null is an empty element that says so."""
    root = ET.fromstring(render_xml(PAYLOAD))
    rating = root.find("results/item/rating")

    assert rating is not None
    assert rating.text is None
    assert rating.get("nil") == "true"


def test_the_xml_uses_the_name_of_a_list() -> None:
    """Every entry of a list is an item."""
    root = ET.fromstring(render_xml(PAYLOAD))
    tags = root.findall("results/item/tags/item")

    assert [tag.text for tag in tags] == ["a", "b"]


def test_the_xml_holds_a_name_that_xml_cannot_use() -> None:
    """A key that XML cannot use as a name still comes out."""
    root = ET.fromstring(render_xml({"a key with spaces": 1, "2": 2}))

    assert root.findtext("a_key_with_spaces") == "1"
    assert root.findtext("_2") == "2"


# ----------------------------------------------------------------------
# The chooser of the format
# ----------------------------------------------------------------------


def test_the_result_can_be_rendered_as_yaml() -> None:
    """The chooser of the format knows the YAML."""
    text = render_result([], [], PAYLOAD, "yaml")

    assert 'command: "detail"' in text


def test_the_result_can_be_rendered_as_xml() -> None:
    """The chooser of the format knows the XML."""
    text = render_result([], [], PAYLOAD, "xml")

    assert "<mapquery>" in text
