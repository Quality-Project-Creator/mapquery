"""Tests for the details of a place in Tencent Maps.

Every test reads the recorded page of the place. No test touches the
network.
"""

import os
from typing import Any, Optional

import pytest

from mapquery.config import Config
from mapquery.coords import CoordSystem
from mapquery.hours import is_open_now
from mapquery.http import HttpClient
from mapquery.models import Channel, ProviderError, ProviderStatus
from mapquery.providers import get_provider
from mapquery.providers.tencent import DIRECT_FEATURES, OFFICIAL_FEATURES

# The folder with the recorded replies.
FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")

# The uid of the place of the recorded page.
UID = "15103389097764433256"


def load_page(name: str = "tencent_detail.html") -> str:
    """Return the raw text of one fixture file."""
    with open(os.path.join(FIXTURES, name), "r", encoding="utf-8") as handle:
        return handle.read()


def make_provider(channel: Optional[Channel] = None) -> Any:
    """Return a provider that never calls the network."""
    config = Config()
    http = HttpClient(config)
    return get_provider("tencent", config, http, channel)


def detail_of(page: str, provider: Optional[Any] = None) -> Any:
    """Return the detail of the place of the recorded page."""
    if provider is None:
        provider = make_provider()
    return provider.parse_detail(page, UID)


# ----------------------------------------------------------------------
# The fields of the recorded page
# ----------------------------------------------------------------------


def test_the_page_gives_the_name_and_the_address() -> None:
    """The name and the address come from the page of the place."""
    detail = detail_of(load_page())

    assert detail.provider == "tencent"
    assert detail.uid == UID
    assert detail.name == "天安门"
    assert detail.address == "北京市东城区东华门街道西长安街"


def test_the_phone_of_the_page_is_read_once() -> None:
    """The phone number is in the text and in the link of the page."""
    detail = detail_of(load_page())

    assert detail.phone == ["010-65016000"]


def test_the_opening_hours_of_the_page_are_read() -> None:
    """The opening hours come from the page, and they say if it is open."""
    detail = detail_of(load_page())

    assert detail.business_hours == "05:00-20:15"
    # The page holds hours that can be read, so the place is open or
    # closed. Which one it is depends on the moment of the call.
    assert detail.open_now is not None
    assert detail.open_now == is_open_now("05:00-20:15")


def test_the_rating_of_the_page_comes_from_the_bar() -> None:
    """The rating is the width of the bar of the page."""
    detail = detail_of(load_page())

    # The bar of the page is 90 percent wide, and a full bar is five
    # points, so the rating is 4.5.
    assert detail.rating == 4.5


def test_a_page_without_a_cost_has_no_average_cost() -> None:
    """The page writes a negative cost when it has no cost for the place."""
    detail = detail_of(load_page())

    assert detail.avg_cost is None


def test_the_photos_of_the_page_are_read() -> None:
    """The photos are the images of the gallery of the page."""
    detail = detail_of(load_page())

    assert len(detail.images) == 104
    assert detail.images[0].startswith("https://multimedia.map.qq.com/")
    # Every photo is there once.
    assert len(set(detail.images)) == len(detail.images)


def test_the_review_summary_is_the_tags_of_the_page() -> None:
    """The summary of the reviews is the tags that the page puts above them."""
    detail = detail_of(load_page())

    assert detail.review_summary == "适合拍照打卡；夜晚夜骑不堵车"


def test_the_reviews_of_the_page_hold_the_user_the_time_and_the_text() -> None:
    """One review holds the user, the time and the text of it."""
    detail = detail_of(load_page())

    assert detail.review_samples
    first = detail.review_samples[0]
    assert first["user"] == "腾讯热心网友"
    assert first["time"] == "2026.10.04"
    assert first["text"].startswith("广场很开阔")

    # The page shows the reviews of the list and the reviews of the
    # gallery, so the same review must not be there twice.
    keys = [
        (sample["user"], sample["time"], sample["text"])
        for sample in detail.review_samples
    ]
    assert len(set(keys)) == len(keys)


def test_the_description_of_the_page_has_no_labels() -> None:
    """The description is the text of the page, without its labels."""
    detail = detail_of(load_page())

    assert detail.description
    assert detail.description.startswith("位于市中心")
    assert detail.description.endswith("天安门广场。")
    # The labels of the blocks of the page and the note about the machine
    # are not part of the description.
    assert "景点介绍" not in detail.description
    assert "开放时间" not in detail.description
    assert "AI" not in detail.description


def test_the_places_next_to_the_place_are_read() -> None:
    """The places next to the place come from the links of the page."""
    detail = detail_of(load_page())

    assert len(detail.nearby) == 1
    first = detail.nearby[0]
    assert first["name"] == "天安门"
    assert first["city"] == "北京市"
    assert first["lng"] == 116.39747
    assert first["lat"] == 39.908823
    # The link of the page holds its separators as "&amp;".
    assert "centerX=116.39747" in first["url"]
    assert "&amp;" not in first["url"]


# ----------------------------------------------------------------------
# The coordinates
# ----------------------------------------------------------------------


def test_the_coordinates_of_the_place_are_gcj02() -> None:
    """The point of the place is GCJ-02, the system that the tool keeps."""
    detail = detail_of(load_page())

    assert detail.lng == 116.39747
    assert detail.lat == 39.908823
    assert detail.coord_system == CoordSystem.GCJ02
    # The numbers of the provider are kept as they are.
    assert detail.raw_lng == 116.39747
    assert detail.raw_lat == 39.908823


# ----------------------------------------------------------------------
# The fields that the page did not hold
# ----------------------------------------------------------------------


def test_the_fields_that_the_page_did_not_hold_are_named() -> None:
    """The missing fields name the fields that the page did not hold."""
    detail = detail_of(load_page())

    assert "rating_count" in detail.missing_fields
    assert "avg_cost" in detail.missing_fields
    assert "announcement" in detail.missing_fields
    assert "facilities" in detail.missing_fields
    assert "transit" in detail.missing_fields

    # The fields that the page did hold are not missing.
    for name in ("rating", "business_hours", "images", "review_summary", "nearby", "description"):
        assert name not in detail.missing_fields


def test_the_page_holds_no_category_and_no_announcement() -> None:
    """The page of Tencent holds no category and no announcement."""
    detail = detail_of(load_page())

    assert detail.category is None
    assert detail.category_tags == []
    assert detail.announcement is None
    assert detail.facilities == []
    assert detail.transit is None
    assert detail.rating_count is None


# ----------------------------------------------------------------------
# The failures
# ----------------------------------------------------------------------


def test_a_page_without_a_place_is_not_found() -> None:
    """A page that holds no place is not found."""
    provider = make_provider()

    with pytest.raises(ProviderError) as info:
        provider.parse_detail("<html><body></body></html>", UID)

    assert info.value.status == ProviderStatus.NOT_FOUND
    assert info.value.message == "Tencent found no place for the uid {0}".format(UID)


def test_the_page_of_an_unknown_uid_is_not_found() -> None:
    """The page of the provider for an unknown uid holds no place."""
    provider = make_provider()
    page = '<html><body><div class="none-result">'
    page += "<span class=\"poi-title\">\u6682\u65e0\u8be6\u60c5\u6570\u636e</span>"
    page += "</div></body></html>"

    with pytest.raises(ProviderError) as info:
        provider.parse_detail(page, "99999999999999999999")

    assert info.value.status == ProviderStatus.NOT_FOUND


def test_a_page_whose_structure_changed_is_a_parse_error() -> None:
    """A page that holds a place but not its name cannot be read."""
    provider = make_provider()
    page = load_page().replace("poiDetailTitle", "poiDetailName")

    with pytest.raises(ProviderError) as info:
        provider.parse_detail(page, UID)

    assert info.value.status == ProviderStatus.PARSE_ERROR
    assert "changed" in info.value.message


# ----------------------------------------------------------------------
# The features
# ----------------------------------------------------------------------


def test_the_details_work_on_both_channels() -> None:
    """The details come from the page, so they work with a key and without one."""
    assert "detail" in DIRECT_FEATURES
    assert "detail" in OFFICIAL_FEATURES

    direct = make_provider()
    official = make_provider(Channel.OFFICIAL)

    assert direct.supports("detail") is True
    assert official.supports("detail") is True


def test_the_address_of_the_page_is_the_page_of_the_place() -> None:
    """The address of the detail is the page that was read."""
    detail = detail_of(load_page())

    assert detail.source_url == "https://map.qq.com/m/detail/poi/poid={0}".format(UID)
    assert detail.fetched_at.endswith("Z")
