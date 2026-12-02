"""Tests for the filter on the types of the places.

Every test is offline. The provider layer is patched, so no test touches the
network.
"""

import json
from typing import Any, Dict, List, Optional, Set

import pytest

from mapquery.cli import main
from mapquery.filters import filter_places, matches_type, normalise, parse_types
from mapquery.models import Channel, Place, ProviderError, ProviderStatus


def make_place(
    name: str = "a place",
    category: str = "",
    provider: str = "tencent",
) -> Place:
    """Return one place with the wanted name and category."""
    return Place(
        name=name,
        address="an address",
        lng=116.3975,
        lat=39.9088,
        provider=provider,
        category=category or None,
    )


# ----------------------------------------------------------------------
# The words of the filter
# ----------------------------------------------------------------------


def test_the_type_words_are_read_from_a_list() -> None:
    """The words are separated by commas or by semicolons."""
    assert parse_types("景点,博物馆") == ["景点", "博物馆"]
    assert parse_types("景点; 博物馆") == ["景点", "博物馆"]


def test_an_empty_word_in_the_type_list_is_a_mistake() -> None:
    """An empty entry is refused."""
    with pytest.raises(ValueError):
        parse_types("景点,,博物馆")


def test_the_text_of_a_word_is_normalised() -> None:
    """The spaces and the letters of a word do not matter."""
    assert normalise("  Hot   Pot ") == "hot pot"


# ----------------------------------------------------------------------
# The places that the filter keeps
# ----------------------------------------------------------------------


def test_the_category_of_a_place_decides_its_type() -> None:
    """A place of a wanted type is kept."""
    museum = make_place("故宫博物院", "科教文化服务:博物馆")
    park = make_place("天安门", "风景名胜")

    assert matches_type(museum, ["博物馆"]) is True
    assert matches_type(park, ["博物馆"]) is False

    kept, dropped, without = filter_places([museum, park], ["博物馆"])

    assert [place.name for place in kept] == ["故宫博物院"]
    assert dropped == 1
    assert without == 0


def test_the_name_of_a_place_is_matched_too() -> None:
    """The word is also looked for in the name of the place."""
    place = make_place("北京动物园", "风景名胜")

    assert matches_type(place, ["动物园"]) is True


def test_a_place_without_a_category_and_without_a_name_is_dropped() -> None:
    """There is nothing to match such a place on, so it is dropped."""
    empty = Place(
        name="",
        address="",
        lng=116.3975,
        lat=39.9088,
        provider="baidu",
    )

    kept, dropped, without = filter_places([empty], ["景点"])

    assert kept == []
    assert dropped == 1
    assert without == 1


def test_the_filter_without_words_keeps_every_place() -> None:
    """A run without a filter keeps every place."""
    places = [make_place("a"), make_place("b")]

    kept, dropped, without = filter_places(places, [])

    assert kept == places
    assert dropped == 0
    assert without == 0


# ----------------------------------------------------------------------
# The command
# ----------------------------------------------------------------------


class FakeProvider:
    """A provider that answers with places, without the network."""

    def __init__(self, name: str, places: List[Place]) -> None:
        """Store the name and the places of the provider."""
        self.name = name
        self.display_name = name.title()
        self.key_env_var = name.upper() + "_KEY"
        self.places = places

    def active_channel(self) -> Channel:
        """Return the channel of the provider."""
        return Channel.DIRECT

    def has_own_key(self) -> bool:
        """Return False, so the direct channel is used."""
        return False

    def features_for(self, channel: Channel) -> Set[str]:
        """Return the features of the provider."""
        return {"search"}

    def supports(self, feature: str) -> bool:
        """Return True when the provider can do the feature."""
        return feature == "search"

    def missing_feature_error(self, feature: str) -> ProviderError:
        """Return the error for a feature the provider cannot do."""
        return ProviderError("cannot do it", ProviderStatus.NOT_SUPPORTED)

    def search_places(
        self,
        keyword: str,
        city: Optional[str] = None,
        near: Optional[Any] = None,
        radius: Optional[float] = None,
        limit: int = 10,
    ) -> List[Place]:
        """Return the places of the provider."""
        return self.places[:limit]


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the settings of the tests the same every time."""
    monkeypatch.setenv("MAPQUERY_CONFIG", "/nonexistent/mapquery-config.toml")
    for name in ("BAIDU_MAP_AK", "AMAP_API_KEY", "TENCENT_MAP_KEY"):
        monkeypatch.delenv(name, raising=False)


def _patch_provider(monkeypatch: pytest.MonkeyPatch, provider: FakeProvider) -> None:
    """Make the command use the fake provider."""

    def fake_get_provider(name: str, *args: Any, **kwargs: Any) -> FakeProvider:
        return provider

    monkeypatch.setattr("mapquery.cli.get_provider", fake_get_provider)


def test_the_search_keeps_only_the_places_of_the_wanted_types(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """The filter drops the places that are of another type."""
    provider = FakeProvider(
        "tencent",
        [
            make_place("故宫博物院", "科教文化服务:博物馆"),
            make_place("天安门", "风景名胜"),
        ],
    )
    _patch_provider(monkeypatch, provider)

    code = main(["search", "故宫", "--types", "博物馆"])

    assert code == 0
    text = capsys.readouterr().out
    assert "故宫博物院" in text
    assert "天安门" not in text


def test_the_search_says_what_the_filter_did(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """The command says how many places matched and how many were dropped."""
    provider = FakeProvider(
        "tencent",
        [
            make_place("故宫博物院", "科教文化服务:博物馆"),
            make_place("天安门", "风景名胜"),
        ],
    )
    _patch_provider(monkeypatch, provider)

    main(["search", "故宫", "--types", "博物馆"])

    text = capsys.readouterr().out
    assert "Types: 博物馆" in text
    assert "1 of 2 places match, 1 dropped" in text


def test_the_search_without_a_match_gives_the_exit_code_one(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """No place of the wanted type gives the exit code 1."""
    provider = FakeProvider("tencent", [make_place("天安门", "风景名胜")])
    _patch_provider(monkeypatch, provider)

    code = main(["search", "天安门", "--types", "博物馆"])

    assert code == 1
    assert "0 of 1 places match" in capsys.readouterr().out


def test_an_empty_type_list_is_a_usage_error(capsys: pytest.CaptureFixture) -> None:
    """An empty entry in the list stops the command."""
    code = main(["search", "天安门", "--types", "景点,,博物馆"])

    assert code == 2
    assert "empty entry" in capsys.readouterr().err


def test_the_json_output_holds_the_work_of_the_filter(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """The JSON output says what the filter did."""
    provider = FakeProvider(
        "tencent",
        [
            make_place("故宫博物院", "科教文化服务:博物馆"),
            make_place("天安门", "风景名胜"),
        ],
    )
    _patch_provider(monkeypatch, provider)

    main(["--json", "search", "故宫", "--types", "博物馆"])

    payload = json.loads(capsys.readouterr().out)
    assert payload["query"]["types"] == ["博物馆"]
    assert payload["type_filter"]["words"] == ["博物馆"]
    assert payload["type_filter"]["providers"]["tencent"]["matched"] == 1
    assert payload["type_filter"]["providers"]["tencent"]["dropped"] == 1


def test_the_compare_keeps_only_the_places_of_the_wanted_types(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """The filter works on the compare command too."""
    provider = FakeProvider(
        "tencent",
        [
            make_place("故宫博物院", "科教文化服务:博物馆"),
            make_place("天安门", "风景名胜"),
        ],
    )
    _patch_provider(monkeypatch, provider)

    code = main(["compare", "故宫", "--types", "博物馆"])

    assert code == 0
    text = capsys.readouterr().out
    assert "故宫博物院" in text
    assert "天安门" not in text
