"""Tests for the details of a place of Baidu.

Every test reads the recorded reply of the route of Baidu. No test touches
the network.
"""

import json
import os
from typing import Any, Dict, List, Optional

import pytest

from mapquery.config import Config
from mapquery.coords import CoordSystem, bd09_to_gcj02
from mapquery.hours import is_open_now
from mapquery.http import HttpClient
from mapquery.mercator import mc_to_ll
from mapquery.models import Channel, PlaceDetail, ProviderError, ProviderStatus
from mapquery.providers.baidu import BaiduProvider

# The folder with the recorded replies.
FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")

# The uid of the place of the recorded reply.
UID = "a0e36ae1cb7d825785420e66"


def load_fixture(name: str) -> Any:
    """Return the parsed content of one fixture file."""
    with open(os.path.join(FIXTURES, name), "r", encoding="utf-8") as handle:
        return json.load(handle)


def make_provider(channel: Optional[Channel] = None) -> BaiduProvider:
    """Return a Baidu provider that never calls the network."""
    config = Config()
    return BaiduProvider(config, HttpClient(config), channel)


class RecordedHttp(HttpClient):
    """An http client that answers with a recorded reply."""

    def __init__(self, body: Any) -> None:
        """Store the reply. The real client is never used."""
        super().__init__(Config())
        self.body = body
        self.calls: List[Dict[str, Any]] = []

    def get_json(
        self,
        url: str,
        params: Optional[Dict[str, Any]] = None,
        referer: Optional[str] = None,
        timeout: Optional[float] = None,
        provider: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Any:
        """Return the recorded reply and remember the call."""
        self.calls.append(
            {
                "url": url,
                "params": params,
                "referer": referer,
                "provider": provider,
            }
        )
        return self.body


def parse_recorded() -> PlaceDetail:
    """Return the details of the recorded place."""
    provider = make_provider()
    return provider.parse_detail(load_fixture("baidu_detail.json"), UID)


# ----------------------------------------------------------------------
# The fields of the place
# ----------------------------------------------------------------------


def test_the_recorded_reply_gives_the_fields_of_the_place() -> None:
    """The recorded reply gives the name, the address, the phone and the rest."""
    detail = parse_recorded()

    assert detail.provider == "baidu"
    assert detail.uid == UID
    assert detail.name == "海底捞火锅(北京合生汇店)"
    assert detail.address == "西大望路合生汇B2"
    assert detail.phone == ["(010)85550662", "(010)85550663"]
    assert detail.category == "美食;中餐厅"
    # The tags name the kind of the place. The attributes name what the
    # place has, so they are facilities and not kinds.
    assert detail.category_tags == [
        "美食",
        "中餐厅",
        "四川火锅",
        "B2层",
        "放心消费承诺",
    ]


def test_the_rating_and_the_cost_of_the_place_are_read() -> None:
    """The rating, the number of reviews and the average cost are read."""
    detail = parse_recorded()

    assert detail.rating == 5.0
    assert detail.rating_count == 12
    assert detail.avg_cost == 140.4


def test_the_opening_hours_of_the_place_are_read() -> None:
    """The opening hours are read and the open state follows them."""
    detail = parse_recorded()

    assert detail.business_hours == "10:00-07:00"
    # The open state depends on the moment of the run, so it is compared
    # with the hours that the reply holds.
    assert detail.open_now == is_open_now(detail.business_hours)
    assert detail.open_now is not None


def test_the_opening_hours_can_come_from_the_business_time() -> None:
    """The business time of the reply holds the hours when the shop has none."""
    body = load_fixture("baidu_detail.json")
    detail_info = body["content"]["ext"]["detail_info"]
    detail_info.pop("shop_hours")

    provider = make_provider()
    detail = provider.parse_detail(body, UID)

    assert detail.business_hours == "10:00-07:00"


def test_the_phone_numbers_are_split_and_kept_once() -> None:
    """A phone field with several numbers gives a list of numbers."""
    body = load_fixture("baidu_detail.json")
    body["content"]["ext"]["detail_info"]["phone"] = "010-1234;010-5678,010-1234"

    provider = make_provider()
    detail = provider.parse_detail(body, UID)

    assert detail.phone == ["010-1234", "010-5678"]


def test_the_photos_of_the_place_are_read() -> None:
    """The photos of the place and the photos of its reviews are read."""
    detail = parse_recorded()

    assert len(detail.images) == 4
    assert detail.images[0].startswith("https://poi-pic.cdn.bcebos.com/")
    assert detail.images[1].startswith("https://poi-pic-gz.cdn.bcebos.com/")
    # The last two photos are the photos of the review.
    assert detail.images[2].startswith("https://lbsugc.cdn.bcebos.com/")


def test_the_reviews_of_the_place_are_read() -> None:
    """The name of the user and the text of a review are Base64."""
    detail = parse_recorded()

    assert len(detail.review_samples) == 1
    sample = detail.review_samples[0]
    assert sample["user"] == "你涵妹吖"
    assert sample["text"].startswith("来北京旅游")
    assert sample["rating"] == 5.0
    assert sample["time"] == "2026-02-20 23:06:39"
    assert len(sample["photos"]) == 2


def test_the_summary_of_the_reviews_falls_back_to_the_reviews() -> None:
    """A reply without a summary uses the first reviews that hold a text."""
    detail = parse_recorded()

    assert detail.review_summary == detail.review_samples[0]["text"]


def test_the_facilities_of_the_place_are_read() -> None:
    """Only the attributes that name a facility are facilities."""
    detail = parse_recorded()

    # The name of the attribute holds the word of charging.
    assert detail.facilities == ["有充电站"]
    # A tag of the place names the kind of the place, not a facility.
    assert "放心消费承诺" not in detail.facilities


def test_the_places_next_to_the_place_are_read() -> None:
    """The parking places next to the place are read."""
    detail = parse_recorded()

    assert len(detail.nearby) == 5
    first = detail.nearby[0]
    assert first["name"] == "合生汇-地下停车场"
    assert first["distance"] == 5
    assert first["uid"] == "76b9b558edcf1a5d8a36ee42"
    assert first["std_tag"] == "交通设施;停车场"


def test_the_page_of_the_place_is_kept() -> None:
    """The page of the place and the moment of the call are kept."""
    detail = parse_recorded()

    assert detail.source_url == "https://map.baidu.com/poi/{0}".format(UID)
    assert detail.fetched_at.endswith("Z")
    assert "T" in detail.fetched_at
    # The raw reply of the provider is kept.
    assert detail.raw["content"]["uid"] == UID


# ----------------------------------------------------------------------
# The coordinates
# ----------------------------------------------------------------------


def test_the_coordinates_of_the_place_are_gcj02() -> None:
    """The position of the place is given in GCJ-02 and in BD-09."""
    detail = parse_recorded()

    # The reply holds the Mercator metres of the place.
    bd_lng, bd_lat = mc_to_ll(1296761460 / 100.0, 482375472 / 100.0)
    expected = bd09_to_gcj02(bd_lng, bd_lat)

    assert abs(detail.lng - expected[0]) < 1e-9
    assert abs(detail.lat - expected[1]) < 1e-9
    assert detail.coord_system == CoordSystem.BD09
    assert abs(detail.raw_lng - bd_lng) < 1e-9
    assert abs(detail.raw_lat - bd_lat) < 1e-9

    # The place is in Beijing.
    assert 116.0 < detail.lng < 117.0
    assert 39.0 < detail.lat < 40.0


def test_the_position_can_come_from_the_navigation_point() -> None:
    """The navigation point holds the position when the reply has no other."""
    body = load_fixture("baidu_detail.json")
    content = body["content"]
    content.pop("diPointX")
    content.pop("diPointY")

    provider = make_provider()
    detail = provider.parse_detail(body, UID)

    bd_lng, bd_lat = mc_to_ll(12967615.0, 4823754.5)
    expected = bd09_to_gcj02(bd_lng, bd_lat)

    assert abs(detail.lng - expected[0]) < 1e-9
    assert abs(detail.lat - expected[1]) < 1e-9


def test_a_place_without_a_point_has_no_coordinates() -> None:
    """A reply without a point leaves the coordinates empty."""
    body = load_fixture("baidu_detail.json")
    content = body["content"]
    content.pop("diPointX")
    content.pop("diPointY")
    content["ext"]["detail_info"].pop("navi_xy")
    content["ext"]["detail_info"].pop("point")

    provider = make_provider()
    detail = provider.parse_detail(body, UID)

    assert detail.lng is None
    assert detail.lat is None
    assert detail.raw_lng is None
    assert detail.raw_lat is None
    assert detail.coord_system is None


def test_a_point_that_cannot_be_read_leaves_the_coordinates_empty() -> None:
    """A point that is not a number never becomes a position."""
    body = load_fixture("baidu_detail.json")
    content = body["content"]
    content["diPointX"] = "not a number"
    content["diPointY"] = "not a number"
    content["ext"]["detail_info"].pop("navi_xy")
    content["ext"]["detail_info"].pop("point")

    provider = make_provider()
    detail = provider.parse_detail(body, UID)

    assert detail.lng is None
    assert detail.lat is None
    assert detail.coord_system is None


def test_a_reply_with_wrong_types_does_not_crash() -> None:
    """A reply whose fields have another type is still read."""
    body = {
        "content": {
            "ext": {
                "detail_info": {
                    "name": 42,
                    "phone": 123,
                    "overall_rating": "not a number",
                    "comment_num": "not a number",
                    "price": None,
                    "poi_tags": 5,
                    "travel_info": "not an object",
                    "mapsearchaladdin": [],
                    "comments": "not a list",
                }
            }
        }
    }

    provider = make_provider()
    detail = provider.parse_detail(body, UID)

    assert detail.rating is None
    assert detail.rating_count is None
    assert detail.avg_cost is None
    assert detail.business_hours is None
    assert detail.open_now is None
    assert detail.review_samples == []
    assert detail.nearby == []
    assert detail.transit is None
    assert detail.lng is None


# ----------------------------------------------------------------------
# The fields that the page did not hold
# ----------------------------------------------------------------------


def test_the_fields_that_the_page_did_not_hold_are_named() -> None:
    """The reply holds no announcement, no transit and no description."""
    detail = parse_recorded()

    assert detail.missing_fields == ["announcement", "transit", "description"]


def test_the_fields_that_the_page_held_are_not_named() -> None:
    """A field that the reply holds a value for is not named."""
    detail = parse_recorded()

    for name in ("rating", "rating_count", "avg_cost", "business_hours", "images"):
        assert name not in detail.missing_fields


# ----------------------------------------------------------------------
# The answers that hold no place
# ----------------------------------------------------------------------


def test_the_answer_that_holds_no_place_is_not_found() -> None:
    """A reply without a place says that the place was not found."""
    provider = make_provider()
    body = {"result": {"error": -1}, "content": None}

    with pytest.raises(ProviderError) as info:
        provider.parse_detail(body, UID)

    assert info.value.status == ProviderStatus.NOT_FOUND
    assert "no place" in info.value.message
    # The message is in English and names the uid of the place.
    assert UID in info.value.message


def test_the_answer_that_is_not_a_reply_is_not_found() -> None:
    """A reply that is not an object holds no place."""
    provider = make_provider()

    with pytest.raises(ProviderError) as info:
        provider.parse_detail([], UID)

    assert info.value.status == ProviderStatus.NOT_FOUND


def test_the_answer_whose_structure_changed_is_a_parse_error() -> None:
    """A reply with a place but without the fields is a parse error."""
    provider = make_provider()
    body = {"content": {"uid": UID, "ext": {}}}

    with pytest.raises(ProviderError) as info:
        provider.parse_detail(body, UID)

    assert info.value.status == ProviderStatus.PARSE_ERROR
    assert "structure" in info.value.message
    # The message never holds a key.
    assert "ak=" not in info.value.message


# ----------------------------------------------------------------------
# The route
# ----------------------------------------------------------------------


def test_the_details_come_from_the_request_of_the_page_of_baidu() -> None:
    """The details are read from the data request of the page of Baidu."""
    http = RecordedHttp(load_fixture("baidu_detail.json"))
    provider = BaiduProvider(Config(), http)

    detail = provider.detail(UID)

    assert len(http.calls) == 1
    call = http.calls[0]
    assert call["url"] == "https://api.map.baidu.com/"
    assert call["params"]["qt"] == "inf"
    assert call["params"]["ie"] == "utf-8"
    assert call["params"]["oue"] == "1"
    assert call["params"]["from"] == "webmap"
    assert call["params"]["uid"] == UID
    assert call["referer"] == "https://map.baidu.com/"
    assert call["provider"] == "baidu"

    assert detail.name == "海底捞火锅(北京合生汇店)"


def test_the_details_are_a_feature_of_both_channels() -> None:
    """The details come from the page, so they work with a key and without one."""
    assert make_provider(Channel.DIRECT).supports("detail") is True
    assert make_provider(Channel.OFFICIAL).supports("detail") is True
