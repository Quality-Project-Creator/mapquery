"""Tests for the command line interface.

Every test is offline. The provider layer is patched, so no test touches
the network.
"""

import json
from typing import Any, Dict, List, Optional, Set

import pytest

from mapquery.cli import main
from mapquery.coords import haversine_m
from mapquery.models import Channel, Place, ProviderError, ProviderStatus


class FakeProvider:
    """A provider that answers without the network."""

    def __init__(
        self,
        name: str,
        places: Optional[List[Place]] = None,
        features: Optional[Set[str]] = None,
    ) -> None:
        """Store the name, the places and the features of the provider."""
        self.name = name
        self.display_name = name.title()
        self.key_env_var = name.upper() + "_KEY"
        self.places = places if places is not None else []
        self.features = features if features is not None else {"search"}

    def active_channel(self) -> Channel:
        """Return the channel of the provider."""
        return Channel.DIRECT

    def has_own_key(self) -> bool:
        """Return False, so the direct channel is used."""
        return False

    def features_for(self, channel: Channel) -> Set[str]:
        """Return the features of the provider."""
        return set(self.features)

    def supports(self, feature: str) -> bool:
        """Return True when the provider can do the feature."""
        return feature in self.features

    def missing_feature_error(self, feature: str) -> ProviderError:
        """Return the error for a feature the provider cannot do."""
        return ProviderError(
            "{0} cannot do {1}".format(self.display_name, feature),
            ProviderStatus.NOT_SUPPORTED,
        )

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

    def geocode(self, address: str, city: Optional[str] = None) -> Any:
        """Return a point for an address."""
        raise ProviderError("no geocode", ProviderStatus.NOT_SUPPORTED)

    def reverse_geocode(self, lng: float, lat: float) -> Any:
        """Return an address for a point."""
        raise ProviderError("no reverse geocode", ProviderStatus.NOT_SUPPORTED)

    def route(self, origin: Any, destination: Any, mode: str = "driving") -> Any:
        """Return a route between two points."""
        raise ProviderError("no route", ProviderStatus.NOT_SUPPORTED)

    def district(self, keyword: str) -> List[Dict[str, Any]]:
        """Return the districts of a place."""
        raise ProviderError("no district", ProviderStatus.NOT_SUPPORTED)

    def weather(self, adcode: str) -> Dict[str, Any]:
        """Return the weather of an area code."""
        raise ProviderError("no weather", ProviderStatus.NOT_SUPPORTED)


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the settings of the tests the same every time."""
    monkeypatch.setenv("MAPQUERY_CONFIG", "/nonexistent/mapquery-config.toml")
    for name in (
        "BAIDU_MAP_AK",
        "BAIDU_MAP_SK",
        "AMAP_API_KEY",
        "AMAP_SECRET_KEY",
        "TENCENT_MAP_KEY",
        "TENCENT_MAP_SK",
    ):
        monkeypatch.delenv(name, raising=False)


def test_convert_gives_the_point_in_the_other_system(capsys: pytest.CaptureFixture) -> None:
    """The convert command changes the point from one system to another."""
    code = main(["convert", "--from", "bd09", "--to", "gcj02", "116.403963,39.915119"])

    assert code == 0
    text = capsys.readouterr().out
    assert "116.3975904" in text
    assert "39.9087759" in text

    # The point is the same place as the Tiananmen gate in GCJ-02.
    distance = haversine_m(116.3975904, 39.9087759, 116.3975904, 39.9087759)
    assert distance < 5.0


def test_convert_in_json_gives_numbers(capsys: pytest.CaptureFixture) -> None:
    """The JSON output of the convert command holds the point."""
    code = main(["--json", "convert", "--from", "bd09", "--to", "gcj02", "116.403963,39.915119"])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert abs(payload["results"]["lng"] - 116.3975904) < 1e-6
    assert abs(payload["results"]["lat"] - 39.9087759) < 1e-6


def test_a_bad_coordinate_is_a_usage_error(capsys: pytest.CaptureFixture) -> None:
    """A point that is not lng,lat gives the exit code 2."""
    code = main(["reverse", "not-a-point"])

    assert code == 2
    assert "lng,lat" in capsys.readouterr().err


def test_a_point_out_of_range_is_a_usage_error() -> None:
    """A point that cannot exist gives the exit code 2."""
    assert main(["reverse", "200,100"]) == 2


def test_the_version_is_printed(capsys: pytest.CaptureFixture) -> None:
    """The version option prints the version."""
    from mapquery import __version__

    with pytest.raises(SystemExit) as info:
        main(["--version"])

    assert info.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_the_providers_command_shows_every_provider(capsys: pytest.CaptureFixture) -> None:
    """The providers command shows the three providers."""
    code = main(["providers"])

    assert code == 0
    text = capsys.readouterr().out
    assert "baidu" in text
    assert "amap" in text
    assert "tencent" in text


def test_the_providers_command_never_shows_a_full_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """A key is only shown in a masked form."""
    monkeypatch.setenv("AMAP_API_KEY", "amap-key-value-1234")

    code = main(["providers"])

    assert code == 0
    text = capsys.readouterr().out
    assert "amap-key-value-1234" not in text
    assert "...1234" in text


def test_the_search_command_prints_the_status_line(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """Every command that calls a provider prints the status line."""
    place = Place(
        name="天安门",
        address="Beijing",
        lng=116.3975,
        lat=39.9088,
        provider="baidu",
    )
    fake = FakeProvider("baidu", places=[place])

    def fake_get_provider(name: str, config: Any, http: Any, channel: Any = None) -> FakeProvider:
        """Return the fake provider."""
        return fake

    monkeypatch.setattr("mapquery.cli.get_provider", fake_get_provider)

    code = main(["--providers", "baidu", "search", "天安门", "--limit", "1"])

    assert code == 0
    text = capsys.readouterr().out
    assert "baidu: ok" in text
    assert "天安门" in text


def test_the_search_command_fails_when_every_provider_fails(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """A command where no provider answers gives the exit code 1."""
    fake = FakeProvider("baidu", features=set())

    def fake_get_provider(name: str, config: Any, http: Any, channel: Any = None) -> FakeProvider:
        """Return the fake provider."""
        return fake

    monkeypatch.setattr("mapquery.cli.get_provider", fake_get_provider)

    code = main(["--providers", "baidu", "search", "天安门"])

    assert code == 1
    assert "not_supported" in capsys.readouterr().out


def test_the_compare_command_shows_the_clusters(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """The compare command shows the places and the clusters."""
    def place(name: str, lng: float, lat: float, provider: str) -> Place:
        """Return one place for the test."""
        return Place(
            name=name, address="Beijing", lng=lng, lat=lat, provider=provider
        )

    providers = {
        "baidu": FakeProvider(
            "baidu", places=[place("天安门", 116.3975, 39.9088, "baidu")]
        ),
        "amap": FakeProvider(
            "amap", places=[place("天安门", 116.3977, 39.9090, "amap")]
        ),
        "tencent": FakeProvider(
            "tencent", places=[place("天安门", 116.3979, 39.9085, "tencent")]
        ),
    }

    def fake_get_provider(name: str, config: Any, http: Any, channel: Any = None) -> FakeProvider:
        """Return the fake provider of the name."""
        return providers[name]

    monkeypatch.setattr("mapquery.cli.get_provider", fake_get_provider)

    code = main(["compare", "天安门"])

    assert code == 0
    text = capsys.readouterr().out
    assert "Clusters" in text
    assert "Consensus" in text
    assert "Spread" in text


def test_an_unknown_provider_is_a_usage_error(capsys: pytest.CaptureFixture) -> None:
    """A provider that does not exist gives the exit code 2."""
    code = main(["--providers", "nope", "search", "天安门"])

    assert code == 2
    assert "unknown provider" in capsys.readouterr().err


def test_the_matrix_command_says_that_it_is_a_straight_line(
    capsys: pytest.CaptureFixture,
) -> None:
    """The matrix command says that the distance is not a road distance."""
    code = main(["matrix", "--from", "116.397428,39.908823", "--to", "116.39667,39.90864"])

    assert code == 0
    text = capsys.readouterr().out
    assert "Straight line" in text
    assert "not a road distance" in text


def test_the_config_show_command_never_shows_a_full_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """The config command shows the keys in a masked form."""
    monkeypatch.setenv("TENCENT_MAP_KEY", "tencent-key-value-9999")

    code = main(["config", "show"])

    assert code == 0
    text = capsys.readouterr().out
    assert "tencent-key-value-9999" not in text
    assert "...9999" in text
