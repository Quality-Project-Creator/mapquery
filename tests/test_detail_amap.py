"""Tests for the details of a place of Amap.

Every test reads a recorded fixture. No test touches the network.
"""

import json
import os
from typing import Any, Optional

import pytest

from mapquery.config import Config
from mapquery.coords import CoordSystem
from mapquery.http import HttpClient
from mapquery.models import Channel, ProviderError, ProviderStatus
from mapquery.providers import get_provider

# The folder with the recorded replies.
FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")

# The uid of the place of the recorded page.
UID = "B000A8VWES"

# The address of the recorded page.
PAGE_URL = "https://www.amap.com/ssr/place/B000A8VWES"

# A title of a page that names a place. The name of the site of Amap is
# written as an escape, so that the source code stays free of Chinese
# characters.
PLACE_TITLE = "A place - Beijing hotpot - \u9ad8\u5fb7\u5730\u56fe"


def load_fixture(name: str) -> Any:
    """Return the parsed content of one fixture file."""
    with open(os.path.join(FIXTURES, name), "r", encoding="utf-8") as handle:
        return json.load(handle)


def load_fixture_text(name: str) -> str:
    """Return the raw text of one fixture file."""
    with open(os.path.join(FIXTURES, name), "r", encoding="utf-8") as handle:
        return handle.read()


def make_provider(
    name: str,
    channel: Optional[Channel] = None,
    **keys: str,
) -> Any:
    """Return a provider that never calls the network."""
    config = Config(**keys)
    http = HttpClient(config)
    return get_provider(name, config, http, channel)


def read_detail(provider: Any) -> Any:
    """Return the detail of the place of the recorded page."""
    html = load_fixture_text("amap_detail.html")
    return provider.parse_detail(html, UID, PAGE_URL)


# ----------------------------------------------------------------------
# The details of one place
# ----------------------------------------------------------------------


def test_the_page_holds_the_fields_of_the_place() -> None:
    """The recorded page holds the name, the address, the phone and the hours."""
    provider = make_provider("amap")
    detail = read_detail(provider)

    assert detail.provider == "amap"
    assert detail.uid == UID
    assert detail.name == "海底捞火锅(王府井银泰in88店)"

    # The address of the page holds the city and the street of the place.
    assert detail.address == "北京市王府井大街银泰in88三层北侧311号"

    # The phone of the place can hold more than one number.
    assert detail.phone == ["010-59785688", "0551-65242679"]

    assert detail.business_hours == "周一至周日 10:00-04:00"
    assert detail.open_now is True

    # The category is the part of the title in front of the name of the site.
    assert detail.category == "北京市火锅"

    # The address of the page is kept, and so is the moment of the answer.
    assert detail.source_url == PAGE_URL
    assert detail.fetched_at.endswith("Z")
    assert len(detail.fetched_at) == 20


def test_the_page_holds_the_photo_of_the_place() -> None:
    """The photo of the place is the address of the image of the page."""
    provider = make_provider("amap")
    detail = read_detail(provider)

    assert detail.images == [
        "https://store.is.autonavi.com/showpic/"
        "bcb84a02dd0ebb388d01c309af554414?operate=original"
    ]


def test_the_point_of_the_place_is_gcj02() -> None:
    """The point of the page is GCJ-02, so the tool needs no change."""
    provider = make_provider("amap")
    detail = read_detail(provider)

    assert detail.coord_system == CoordSystem.GCJ02
    assert detail.lng == 116.411809
    assert detail.lat == 39.91598

    # The numbers of the provider are kept as they are.
    assert detail.raw_lng == detail.lng
    assert detail.raw_lat == detail.lat


def test_the_fields_the_page_did_not_hold_are_named() -> None:
    """The page of Amap holds no rating, no reviews and no facilities."""
    provider = make_provider("amap")
    detail = read_detail(provider)

    assert detail.rating is None
    assert detail.rating_count is None
    assert detail.avg_cost is None
    assert detail.review_summary is None
    assert detail.review_samples == []
    assert detail.announcement is None
    assert detail.facilities == []
    assert detail.nearby == []
    assert detail.transit is None

    assert detail.missing_fields == [
        "rating",
        "rating_count",
        "avg_cost",
        "review_summary",
        "announcement",
        "facilities",
        "nearby",
        "transit",
    ]

    # The fields that the page does hold are not named.
    assert "business_hours" not in detail.missing_fields
    assert "images" not in detail.missing_fields


def test_the_object_of_the_place_can_sit_in_a_graph() -> None:
    """The object of the place can be a node of the graph of the page."""
    html = (
        '<script type="application/ld+json">'
        '{"@context":"https://schema.org","@graph":['
        '{"@type":"WebSite","name":"A site"},'
        '{"@type":"LocalBusiness","name":"A place",'
        '"geo":{"longitude":"1.5","latitude":"2.5"}}'
        "]}</script>"
    )
    provider = make_provider("amap")
    detail = provider.parse_detail(html, UID)

    assert detail.name == "A place"
    assert detail.lng == 1.5
    assert detail.lat == 2.5

    # The address of the page is built when it is not given.
    assert detail.source_url == PAGE_URL


def test_the_address_and_the_hours_can_come_from_the_description() -> None:
    """The description of the page holds the address, the phone and the hours."""
    html = (
        '<script type="application/ld+json">'
        '{"@type":"LocalBusiness","name":"A place"}'
        "</script>"
        '<meta name="description" content="A place。'
        "地址：Some street 1。电话：010-1;010-2。营业时间：09:00-21:00\"/>"
    )
    provider = make_provider("amap")
    detail = provider.parse_detail(html, UID)

    assert detail.address == "Some street 1"
    assert detail.phone == ["010-1", "010-2"]
    assert detail.business_hours == "09:00-21:00"
    assert detail.open_now is not None


def test_the_phone_numbers_are_split_and_kept_once() -> None:
    """A number that is written twice is kept once."""
    provider = make_provider("amap")

    assert provider._split_phones("010-1,010-1;020-2") == ["010-1", "020-2"]
    assert provider._split_phones("") == []


def test_the_photos_are_read_from_every_shape() -> None:
    """The photo of the place can be a text, an object or a list of both."""
    provider = make_provider("amap")

    assert provider._images_of({"image": "a.jpg"}) == ["a.jpg"]
    assert provider._images_of({"image": {"url": "b.jpg"}}) == ["b.jpg"]
    assert provider._images_of({"image": ["a.jpg", {"url": "b.jpg"}]}) == ["a.jpg", "b.jpg"]


# ----------------------------------------------------------------------
# The failures
# ----------------------------------------------------------------------


def test_a_page_without_a_place_is_not_found() -> None:
    """A page that holds no place gives the status not found."""
    provider = make_provider("amap")
    html = "<html><head><title>Amap</title></head><body></body></html>"

    with pytest.raises(ProviderError) as info:
        provider.parse_detail(html, UID, PAGE_URL)

    assert info.value.status == ProviderStatus.NOT_FOUND
    assert "B000A8VWES" in info.value.message


def test_a_page_that_changed_is_a_parse_error() -> None:
    """A page that names a place but holds no field of it is a parse error."""
    provider = make_provider("amap")
    html = "<html><head><title>{0}</title></head><body></body></html>".format(PLACE_TITLE)

    with pytest.raises(ProviderError) as info:
        provider.parse_detail(html, UID, PAGE_URL)

    assert info.value.status == ProviderStatus.PARSE_ERROR
    assert info.value.message.startswith("the page of the place")


def test_a_place_without_a_name_is_a_parse_error() -> None:
    """An object of the place without a name means that the page changed."""
    html = (
        '<script type="application/ld+json">'
        '{"@type":"LocalBusiness","telephone":"010-1"}'
        "</script>"
    )
    provider = make_provider("amap")

    with pytest.raises(ProviderError) as info:
        provider.parse_detail(html, UID, PAGE_URL)

    assert info.value.status == ProviderStatus.PARSE_ERROR


# ----------------------------------------------------------------------
# The search of the page
# ----------------------------------------------------------------------


def test_the_search_of_the_page_gives_the_places() -> None:
    """The recorded reply of the search of the page gives the places."""
    body = load_fixture("amap_page_search.json")
    provider = make_provider("amap")
    places = provider.parse_page_search(body)

    assert len(places) == 5

    first = places[0]
    assert first.provider == "amap"
    assert first.name == "聚宝源(牛街创始店)"
    assert first.address == "北京城区牛街5-2号(牛街地铁站D2口步行390米)"

    # The id of a place is the uid that the page of the place wants.
    assert first.uid == "B000A67FB7"

    # The page has no name of a category, only the code of the type.
    assert first.category == "050121"

    # The point of the reply is GCJ-02.
    assert first.lng == pytest.approx(116.363329, abs=1e-6)
    assert first.lat == pytest.approx(39.886721, abs=1e-6)


def test_the_search_of_the_page_cannot_use_a_near_filter() -> None:
    """The data route of the page cannot search near a point."""
    provider = make_provider("amap")

    with pytest.raises(ProviderError) as info:
        provider.search_places("火锅", near=(116.363329, 39.886721))

    assert info.value.status == ProviderStatus.NOT_SUPPORTED


def test_the_area_code_of_a_city_is_read_from_the_reply() -> None:
    """The first district of the reply holds the area code of the city."""
    provider = make_provider("amap")
    body = {"status": "1", "districts": [{"name": "北京市", "adcode": "110000"}]}

    assert provider.parse_adcode(body) == "110000"


def test_a_city_that_is_a_number_is_used_as_it_is() -> None:
    """A city that is an area code is used as it is."""
    provider = make_provider("amap")

    assert provider._adcode_of("110000") == "110000"

    # Without a city the search runs over the whole country.
    assert provider._adcode_of(None) == "100000"
    assert provider._adcode_of("") == "100000"


# ----------------------------------------------------------------------
# The features
# ----------------------------------------------------------------------


def test_the_direct_channel_can_search_and_read_the_details() -> None:
    """The search and the details of Amap need no key of the user."""
    provider = make_provider("amap")

    assert provider.supports("search") is True
    assert provider.supports("detail") is True
    assert provider.supports("geocode") is True
    assert provider.supports("reverse") is False

    # The search no longer needs the key of the user.
    assert "search" not in provider.key_features

    official = make_provider("amap", channel=Channel.OFFICIAL, amap_key="test-key")
    assert official.supports("search") is True
    assert official.supports("detail") is True
