"""The Baidu Maps provider.

Two channels:

- direct: the official WebService API, called with the AK that Baidu ships
  in its own page bundle. It needs no key of the user. The web route of
  map.baidu.com is the fallback when the official API fails.
- official: the documented WebService API. It uses the key in BAIDU_MAP_AK.

The direct channel cannot do a nearby search and it cannot do a route,
because the routing service is switched off on the shared AK.

The details of one place come from the data request that the page of Baidu
sends itself, so they work on both channels and need no key.

Baidu works in BD-09. The web route does not return a plain latitude and
longitude for a POI. It returns BD09MC, Baidu Mercator metres, so the
Mercator conversion is done here.

Every coordinate that leaves this module is GCJ-02 in (lng, lat) order.
"""

import base64
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import quote

from ..coords import CoordSystem, bd09_to_gcj02, gcj02_to_bd09
from ..http import is_rate_limited, safe_url
from ..hours import is_open_now
from ..mercator import mc_to_ll
from ..models import (
    Channel,
    Coord,
    GeoResult,
    Place,
    PlaceDetail,
    ProviderError,
    ProviderStatus,
    Route,
    missing_detail_fields,
)
from ..text import clean_text, dedupe, one_line, to_float, to_int
from .base import ALL_CHINA, Provider
from .direct_keys import BAIDU_FRONTEND_AK

# The base address of both channels. The direct channel uses a path such
# as place/v2/search and the web route uses the root.
BASE = "https://api.map.baidu.com/"

# The site the direct channel pretends to come from.
REFERER = "https://map.baidu.com/"

# The features of the direct channel. The nearby search needs a route that
# the web route does not have, and the routing service is switched off on
# the shared AK. The details come from the page of Baidu, so they need no
# key of the user.
DIRECT_FEATURES = frozenset({"search", "geocode", "reverse", "detail"})

# The features of the official channel.
OFFICIAL_FEATURES = frozenset({"search", "geocode", "reverse", "route", "detail"})

# The largest page size of the official search API.
MAX_PAGE_SIZE = 20

# The page of one place of Baidu. The uid of the place is enough to open it.
PLACE_PAGE = "https://map.baidu.com/poi/{0}"

# The words that name a facility of a place. The provider writes them in
# Chinese, so they are written as escapes here.
FACILITY_WORDS = (
    "\u5145\u7535",  # charging
    "\u505c\u8f66",  # parking
    "wifi",
    "\u6bcd\u5a74",  # room for a parent with a baby
    "\u65e0\u969c\u788d",  # barrier free
    "\u884c\u674e",  # luggage
    "\u7535\u68af",  # lift
    "\u536b\u751f\u95f4",  # toilet
)

# The separators between two phone numbers of the provider.
PHONE_SPLIT = re.compile(r"[,;\uff0c\uff1b]")

# The separators between two tags of the provider.
TAG_SPLIT = re.compile(r"[;\uff1b\u3001]")

# The separators between two names of one list of the provider.
LIST_SPLIT = re.compile(r"[,\uff0c]")


def _now_iso() -> str:
    """Return the current moment as an ISO 8601 stamp in UTC."""
    moment = datetime.now(timezone.utc).replace(microsecond=0)
    return moment.isoformat().replace("+00:00", "Z")


def _hours_text(value: Any) -> str:
    """Return the text of the opening hours. Return an empty text when it fails.

    The provider writes the opening hours as text. A value of another
    kind holds no hours.
    """
    if not isinstance(value, str):
        return ""
    return one_line(value)


# The shortest text that the provider encodes. A shorter value that
# happens to look like Base64 is kept as it is.
MIN_ENCODED_LENGTH = 8


def _decode_text(value: str) -> str:
    """Return the text, decoded when the provider sent it as Base64.

    The name of the user and the text of a review are sometimes Base64.
    A value that is not Base64 is kept as it is.
    """
    if len(value) < MIN_ENCODED_LENGTH:
        # A short value is more likely to be a text that looks like
        # Base64 than a text that the provider encoded.
        return value
    try:
        decoded = base64.b64decode(value, validate=True).decode("utf-8")
    except ValueError:
        # Both the error of Base64 and the error of the text are a
        # ValueError, so a value that is not Base64 ends up here.
        return value
    if not decoded or clean_text(decoded) != decoded:
        return value
    return decoded


class BaiduProvider(Provider):
    """Baidu Maps, in BD-09 and Baidu Mercator."""

    name = "baidu"
    display_name = "Baidu Maps"
    key_env_var = "BAIDU_MAP_AK"

    def channels(self) -> List[Channel]:
        """Return the channels this provider can use."""
        return [Channel.DIRECT, Channel.OFFICIAL]

    def features_for(self, channel: Channel) -> Set[str]:
        """Return the features this provider can do on one channel."""
        if channel == Channel.OFFICIAL:
            return set(OFFICIAL_FEATURES)
        return set(DIRECT_FEATURES)

    # ------------------------------------------------------------------
    # POI search
    # ------------------------------------------------------------------

    def search_places(
        self,
        keyword: str,
        city: Optional[str] = None,
        near: Optional[Coord] = None,
        radius: Optional[float] = None,
        limit: int = 10,
    ) -> List[Place]:
        """Search for places. Return a list of places in GCJ-02 order."""
        if self.active_channel() == Channel.OFFICIAL:
            return self._search_official(keyword, city, near, radius, limit)
        if near is not None:
            # The nearby search cannot be done on the direct channel. The
            # web route of Baidu has no route for it. The official channel
            # can do it, with the key of the user.
            raise self.not_supported("search with a near filter")
        return self._search_direct(keyword, city, limit)

    def _search_direct(self, keyword: str, city: Optional[str], limit: int) -> List[Place]:
        """Search with the official API and the AK of the front-end bundle.

        The web route of Baidu is the fallback. It is used when the
        official API does not answer with data.
        """
        try:
            return self._search_api(keyword, city, None, None, limit, self._ak())
        except ProviderError:
            return self._search_web(keyword, city, limit)

    def _search_web(self, keyword: str, city: Optional[str], limit: int) -> List[Place]:
        """Search with the web route of map.baidu.com."""
        params = {
            "qt": "s",
            "wd": keyword,
            "c": city or "1",
            "pn": "0",
            "rn": str(max(1, min(int(limit), 50))),
            "ie": "utf-8",
            "oue": "1",
            "from": "webmap",
        }
        body = self.http.get_json(
            BASE,
            params=params,
            referer=REFERER,
            provider=self.name,
        )
        return self.parse_search_places(body)

    def _search_official(
        self,
        keyword: str,
        city: Optional[str],
        near: Optional[Coord],
        radius: Optional[float],
        limit: int,
    ) -> List[Place]:
        """Search with the documented WebService API and the key of the user."""
        return self._search_api(keyword, city, near, radius, limit, self._ak())

    def _search_api(
        self,
        keyword: str,
        city: Optional[str],
        near: Optional[Coord],
        radius: Optional[float],
        limit: int,
        ak: str,
    ) -> List[Place]:
        """Search with the place/v2/search route of the WebService API.

        The city must be a region name, such as Beijing. When no city is
        given the whole country is searched. The page number starts at 0.
        """
        params: Dict[str, Any] = {
            "query": keyword,
            "region": city or ALL_CHINA,
            "scope": "2",
            "output": "json",
            "page_size": str(max(1, min(int(limit), MAX_PAGE_SIZE))),
            "page_num": "0",
            "ak": ak,
        }
        if near is not None:
            bd_lng, bd_lat = gcj02_to_bd09(near[0], near[1])
            params["location"] = "{0},{1}".format(bd_lat, bd_lng)
            params["radius"] = str(int(radius if radius else 1000))
        body = self.http.get_json(
            BASE + "place/v2/search",
            params=params,
            referer=REFERER,
            provider=self.name,
        )
        self._check_official(body)
        return self.parse_official_search(body)

    def parse_search_places(self, body: Any) -> List[Place]:
        """Turn a qt=s reply into a list of places."""
        self._check_rate_limit(body)
        if not isinstance(body, dict):
            return []
        content = body.get("content")
        if not isinstance(content, list):
            return []
        places: List[Place] = []
        for entry in content:
            if not isinstance(entry, dict):
                continue
            place = self._place_from_entry(entry)
            if place is not None:
                places.append(place)
        return places

    def _place_from_entry(self, entry: Dict[str, Any]) -> Optional[Place]:
        """Turn one POI record into a place. Return None when it has no position."""
        mercator = self._mercator_of(entry)
        if mercator is None:
            return None
        bd_lng, bd_lat = mc_to_ll(mercator[0], mercator[1])
        lng, lat = bd09_to_gcj02(bd_lng, bd_lat)

        name = self._text(entry.get("name"))
        address = self._text(entry.get("addr"))
        if not address:
            address = self._text(entry.get("area_name"))

        category = self._text(entry.get("std_tag")) or self._text(entry.get("di_tag"))

        return Place(
            name=name,
            address=address,
            lng=lng,
            lat=lat,
            provider=self.name,
            category=category or None,
            uid=self._text(entry.get("uid")) or None,
            raw=entry,
        )

    def _mercator_of(self, entry: Dict[str, Any]) -> Optional[Tuple[float, float]]:
        """Return the Baidu Mercator metres of one POI record.

        The best value comes first:

        1. ext.detail_info.navi_xy.diPoint
        2. ext.detail_info.point
        3. the top level x and y, which are the same value times 100
        """
        detail = self._dict(entry.get("ext")).get("detail_info")
        detail = self._dict(detail)

        navi = self._dict(detail.get("navi_xy"))
        di_point = self._dict(navi.get("diPoint"))
        if di_point.get("x") is not None and di_point.get("y") is not None:
            return (self._as_float(di_point.get("x")), self._as_float(di_point.get("y")))

        point = self._dict(detail.get("point"))
        if point.get("x") is not None and point.get("y") is not None:
            return (self._as_float(point.get("x")), self._as_float(point.get("y")))

        if entry.get("x") is not None and entry.get("y") is not None:
            return (
                self._as_float(entry.get("x")) / 100.0,
                self._as_float(entry.get("y")) / 100.0,
            )

        return None

    def parse_official_search(self, body: Any) -> List[Place]:
        """Turn a place/v2/search reply into a list of places.

        The reply holds the POI list under "results" and the number of
        hits under "total". The position of every POI is BD-09 in lat,lng
        order.
        """
        if not isinstance(body, dict):
            return []
        items = body.get("results")
        if not isinstance(items, list):
            items = self._dict(body.get("result")).get("items")
        if not isinstance(items, list):
            return []
        places: List[Place] = []
        for entry in items:
            if not isinstance(entry, dict):
                continue
            location = self._dict(entry.get("location"))
            if location.get("lng") is None or location.get("lat") is None:
                continue
            lng, lat = bd09_to_gcj02(
                self._as_float(location.get("lng")), self._as_float(location.get("lat"))
            )
            detail = self._dict(entry.get("detail_info"))
            places.append(
                Place(
                    name=self._text(entry.get("name")),
                    address=self._text(entry.get("address")),
                    lng=lng,
                    lat=lat,
                    provider=self.name,
                    category=self._text(detail.get("tag")) or None,
                    uid=self._text(entry.get("uid")) or None,
                    raw=entry,
                )
            )
        return places

    # ------------------------------------------------------------------
    # Geocode
    # ------------------------------------------------------------------

    def geocode(self, address: str, city: Optional[str] = None) -> GeoResult:
        """Turn an address into coordinates in GCJ-02."""
        if self.active_channel() == Channel.OFFICIAL:
            return self._geocode_api(address, city, self._ak())
        return self._geocode_direct(address, city)

    def _geocode_direct(self, address: str, city: Optional[str]) -> GeoResult:
        """Geocode with the official API and the AK of the front-end bundle.

        The web route of Baidu is the fallback. It is used when the
        official API does not answer with data.
        """
        try:
            return self._geocode_api(address, city, self._ak())
        except ProviderError:
            return self._geocode_web(address, city)

    def _geocode_web(self, address: str, city: Optional[str]) -> GeoResult:
        """Geocode with the web route of map.baidu.com."""
        params = {
            "qt": "gc",
            "wd": address,
            "c": city or "1",
            "ie": "utf-8",
            "oue": "1",
            "from": "webmap",
        }
        body = self.http.get_json(
            BASE,
            params=params,
            referer=REFERER,
            provider=self.name,
        )
        return self.parse_geocode(body)

    def _geocode_api(self, address: str, city: Optional[str], ak: str) -> GeoResult:
        """Geocode with the geocoding/v3 route of the WebService API."""
        params = {
            "address": address,
            "city": city or ALL_CHINA,
            "output": "json",
            "ak": ak,
        }
        body = self.http.get_json(
            BASE + "geocoding/v3/",
            params=params,
            referer=REFERER,
            provider=self.name,
        )
        self._check_official(body)
        return self.parse_official_geocode(body)

    def parse_geocode(self, body: Any) -> GeoResult:
        """Turn a qt=gc reply into a geo result."""
        self._check_rate_limit(body)
        if not isinstance(body, dict):
            raise ProviderError(
                "Baidu sent no data for the address", ProviderStatus.ERROR
            )
        content = self._dict(body.get("content"))
        coord = self._dict(content.get("coord"))
        if coord.get("x") is None or coord.get("y") is None:
            raise ProviderError(
                "Baidu found no place for the address", ProviderStatus.ERROR
            )
        bd_lng, bd_lat = mc_to_ll(self._as_float(coord.get("x")), self._as_float(coord.get("y")))
        lng, lat = bd09_to_gcj02(bd_lng, bd_lat)

        result = self._dict(body.get("result"))
        name = self._text(content.get("wd")) or self._text(result.get("wd"))

        return GeoResult(
            provider=self.name,
            address=name,
            lng=lng,
            lat=lat,
            level=self._text(content.get("catalog")) or None,
            raw=body,
        )

    def parse_official_geocode(self, body: Any) -> GeoResult:
        """Turn a geocoding/v3 reply into a geo result."""
        if not isinstance(body, dict):
            raise ProviderError("Baidu sent no data", ProviderStatus.ERROR)
        result = self._dict(body.get("result"))
        location = self._dict(result.get("location"))
        if location.get("lng") is None or location.get("lat") is None:
            raise ProviderError(
                "Baidu found no place for the address", ProviderStatus.ERROR
            )
        lng, lat = bd09_to_gcj02(
            self._as_float(location.get("lng")), self._as_float(location.get("lat"))
        )
        component = self._dict(result.get("addressComponent"))
        address = self._text(result.get("formatted_address"))
        if not address:
            address = self._text(component.get("city")) + self._text(component.get("district"))

        return GeoResult(
            provider=self.name,
            address=address,
            lng=lng,
            lat=lat,
            level=self._text(result.get("level")) or None,
            raw=body,
        )

    # ------------------------------------------------------------------
    # Reverse geocode
    # ------------------------------------------------------------------

    def reverse_geocode(self, lng: float, lat: float) -> GeoResult:
        """Turn GCJ-02 coordinates into an address."""
        if self.active_channel() == Channel.OFFICIAL:
            return self._reverse_api(lng, lat, self._ak())
        return self._reverse_direct(lng, lat)

    def _reverse_direct(self, lng: float, lat: float) -> GeoResult:
        """Reverse geocode with the official API and the front-end AK.

        The web route of Baidu is the fallback. It is used when the
        official API does not answer with data.
        """
        try:
            return self._reverse_api(lng, lat, self._ak())
        except ProviderError:
            return self._reverse_web(lng, lat)

    def _reverse_web(self, lng: float, lat: float) -> GeoResult:
        """Reverse geocode with the web route of map.baidu.com.

        The location of this route is in BD-09 and the order is lat,lng.
        """
        bd_lng, bd_lat = gcj02_to_bd09(lng, lat)
        params = {
            "qt": "rgc",
            "location": "{0},{1}".format(bd_lat, bd_lng),
            "c": "1",
            "ie": "utf-8",
            "oue": "1",
            "from": "webmap",
        }
        body = self.http.get_json(
            BASE,
            params=params,
            referer=REFERER,
            provider=self.name,
        )
        return self.parse_reverse(body)

    def _reverse_api(self, lng: float, lat: float, ak: str) -> GeoResult:
        """Reverse geocode with the reverse_geocoding/v3 route.

        The location of this route is in BD-09 and the order is lat,lng.
        """
        bd_lng, bd_lat = gcj02_to_bd09(lng, lat)
        params = {
            "location": "{0},{1}".format(bd_lat, bd_lng),
            "output": "json",
            "ak": ak,
        }
        body = self.http.get_json(
            BASE + "reverse_geocoding/v3/",
            params=params,
            referer=REFERER,
            provider=self.name,
        )
        self._check_official(body)
        return self.parse_official_reverse(body)

    def parse_reverse(self, body: Any) -> GeoResult:
        """Turn a qt=rgc reply into a geo result."""
        self._check_rate_limit(body)
        if not isinstance(body, dict):
            raise ProviderError("Baidu sent no data", ProviderStatus.ERROR)
        result = self._dict(body.get("result"))
        location = self._dict(result.get("location"))
        if location.get("lng") is None or location.get("lat") is None:
            raise ProviderError(
                "Baidu found no address for the point", ProviderStatus.ERROR
            )
        lng, lat = bd09_to_gcj02(
            self._as_float(location.get("lng")), self._as_float(location.get("lat"))
        )

        component = self._dict(result.get("addressComponent"))
        address = self._text(result.get("formatted_address"))
        if not address:
            address = self._text(result.get("sematic_description"))
        if not address:
            address = self._text(result.get("semantic_description"))
        if not address:
            parts = [
                self._text(component.get("province")),
                self._text(component.get("city")),
                self._text(component.get("district")),
            ]
            address = "".join([part for part in parts if part])

        return GeoResult(
            provider=self.name,
            address=address,
            lng=lng,
            lat=lat,
            raw=body,
        )

    def parse_official_reverse(self, body: Any) -> GeoResult:
        """Turn a reverse_geocoding/v3 reply into a geo result."""
        if not isinstance(body, dict):
            raise ProviderError("Baidu sent no data", ProviderStatus.ERROR)
        result = self._dict(body.get("result"))
        location = self._dict(result.get("location"))
        if location.get("lng") is None or location.get("lat") is None:
            raise ProviderError(
                "Baidu found no address for the point", ProviderStatus.ERROR
            )
        lng, lat = bd09_to_gcj02(
            self._as_float(location.get("lng")), self._as_float(location.get("lat"))
        )

        component = self._dict(result.get("addressComponent"))
        address = self._text(result.get("formatted_address"))
        if not address:
            parts = [
                self._text(component.get("province")),
                self._text(component.get("city")),
                self._text(component.get("district")),
                self._text(component.get("street")),
            ]
            address = "".join([part for part in parts if part])

        return GeoResult(
            provider=self.name,
            address=address,
            lng=lng,
            lat=lat,
            level=self._text(component.get("district")) or None,
            raw=body,
        )

    # ------------------------------------------------------------------
    # Place detail
    # ------------------------------------------------------------------

    def place_detail(self, uid: str) -> Dict[str, Any]:
        """Return the full detail of one place, found by its uid.

        Both channels use the place/v2/detail route. The direct channel
        uses the AK of the front-end bundle.
        """
        params = {
            "uid": uid,
            "scope": "2",
            "output": "json",
            "ak": self._ak(),
        }
        body = self.http.get_json(
            BASE + "place/v2/detail",
            params=params,
            referer=REFERER,
            provider=self.name,
        )
        self._check_official(body)
        return self._dict(body.get("result"))

    def detail(self, uid: str) -> PlaceDetail:
        """Return every field of one place, found by its uid.

        The details come from the data request that the page of Baidu
        sends itself. That request needs no key, so the details work on
        both channels.
        """
        params = {
            "qt": "inf",
            "ie": "utf-8",
            "oue": "1",
            "from": "webmap",
            "uid": uid,
        }
        body = self.http.get_json(
            BASE,
            params=params,
            referer=REFERER,
            provider=self.name,
        )
        return self.parse_detail(body, uid)

    def parse_detail(self, body: Any, uid: str) -> PlaceDetail:
        """Turn a qt=inf reply into the details of one place.

        A reply that holds no place is not found. A reply that holds a
        place but no fields to read means that the provider changed the
        structure of its answer.
        """
        self._check_rate_limit(body)
        uid_text = one_line(uid)
        content = self._dict(self._dict(body).get("content"))
        if not content:
            raise ProviderError(
                "Baidu found no place for the uid {0}".format(uid_text),
                ProviderStatus.NOT_FOUND,
            )
        info = self._dict(self._dict(content.get("ext")).get("detail_info"))
        if not info:
            raise ProviderError(
                "Baidu changed the structure of the answer of {0}".format(safe_url(BASE)),
                ProviderStatus.PARSE_ERROR,
            )

        samples = self._comments_of(info)
        hours = self._hours_of(content, info)
        aladdin = self._dict(info.get("mapsearchaladdin"))
        travel = self._dict(info.get("travel_info"))

        name = one_line(info.get("name")) or one_line(content.get("name"))
        address = one_line(info.get("poi_address")) or one_line(content.get("addr"))
        rating = to_float(info.get("overall_rating"))
        if rating is not None and rating <= 0:
            rating = None
        cost = to_float(info.get("price"))
        if cost is not None and cost <= 0:
            cost = None

        description = one_line(self._dict(aladdin.get("detail_guide")).get("introduction"))
        if not description:
            description = one_line(info.get("rec_reason"))

        raw_lng = None
        raw_lat = None
        lng = None
        lat = None
        coord_system = None
        point = self._point_of(content, info)
        if point is not None:
            raw_lng, raw_lat = mc_to_ll(point[0], point[1])
            lng, lat = bd09_to_gcj02(raw_lng, raw_lat)
            coord_system = CoordSystem.BD09

        detail = PlaceDetail(
            provider=self.name,
            name=name,
            uid=uid_text or None,
            address=address or None,
            phone=self._phones_of(info, content),
            lng=lng,
            lat=lat,
            coord_system=coord_system,
            raw_lng=raw_lng,
            raw_lat=raw_lat,
            category=one_line(content.get("std_tag")) or None,
            category_tags=self._category_tags_of(content, info),
            business_hours=hours or None,
            open_now=is_open_now(hours),
            rating=rating,
            rating_count=to_int(info.get("comment_num")),
            avg_cost=cost,
            images=self._images_of(info, samples),
            review_summary=self._summary_of(info, samples) or None,
            review_samples=samples,
            announcement=one_line(
                self._dict(travel.get("aoi_basic")).get("poi_notice")
            ) or None,
            facilities=self._facilities_of(info),
            nearby=self._nearby_of(info),
            transit=self._dict(aladdin.get("travel_guide")) or None,
            description=description or None,
            source_url=PLACE_PAGE.format(quote(uid_text, safe="")),
            fetched_at=_now_iso(),
            raw=self._dict(body),
        )
        detail.missing_fields = missing_detail_fields(detail)
        return detail

    def _phones_of(self, info: Dict[str, Any], content: Dict[str, Any]) -> List[str]:
        """Return the phone numbers of the place."""
        text = self._text(info.get("phone")) or self._text(content.get("tel"))
        return dedupe([one_line(part) for part in PHONE_SPLIT.split(text)])

    def _hours_of(self, content: Dict[str, Any], info: Dict[str, Any]) -> str:
        """Return the opening hours of the place.

        The hours are in the shop hours of the place. When they are not
        there, they are in the business time of the content and then in
        the gray line of the place.
        """
        text = _hours_text(info.get("shop_hours"))
        if text:
            return text
        data = self._list(self._dict(content.get("business_time")).get("data"))
        if data:
            common = self._dict(self._dict(data[0]).get("business_time_text")).get("common")
            text = _hours_text(common)
            if text:
                return text
        gray = self._dict(self._dict(info.get("vs_content")).get("gray_line"))
        realtime = self._dict(gray.get("realtime_computation"))
        business_time = self._dict(realtime.get("business_time"))
        data = self._list(business_time.get("data"))
        if data:
            return _hours_text(self._dict(data[0]).get("text"))
        return ""

    def _category_tags_of(self, content: Dict[str, Any], info: Dict[str, Any]) -> List[str]:
        """Return the tags that name the kind of the place.

        The tags of the content of the place name what kind of place it
        is. The attributes of the place name what it has, so they are
        facilities and not kinds.
        """
        tags: List[str] = []
        tags.extend(TAG_SPLIT.split(one_line(content.get("std_tag"))))
        tags.extend(LIST_SPLIT.split(one_line(info.get("tag"))))
        poi_tags = self._dict(info.get("poi_tags"))
        for value in self._list(poi_tags.get("content_tag")):
            tags.append(one_line(value))
        return dedupe(tags)

    def _facilities_of(self, info: Dict[str, Any]) -> List[str]:
        """Return the facilities of the place.

        A facility is an attribute of the place that names one, such as
        a parking or a charging point. The tags of the content of the
        place name the kind of the place, so they are not facilities.
        """
        poi_tags = self._dict(info.get("poi_tags"))
        facilities: List[str] = []
        for attr in self._list(poi_tags.get("attr_tag")):
            name = one_line(self._dict(attr).get("name"))
            lowered = name.lower()
            if any(word in lowered for word in FACILITY_WORDS):
                facilities.append(name)
        return dedupe(facilities)

    def _comments_of(self, info: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Return the reviews of the place."""
        samples: List[Dict[str, Any]] = []
        for entry in self._list(info.get("comments")):
            comment = self._dict(entry)
            photos: List[str] = []
            for photo in self._list(comment.get("comment_photo")):
                url = one_line(self._dict(photo).get("pic_url"))
                if url:
                    photos.append(url)
            samples.append(
                {
                    "user": one_line(_decode_text(self._text(comment.get("user_name")))),
                    "time": one_line(comment.get("date")),
                    "text": one_line(_decode_text(self._text(comment.get("content")))),
                    "rating": to_float(comment.get("overall_rating")),
                    "photos": photos,
                }
            )
        return samples

    def _images_of(self, info: Dict[str, Any], samples: List[Dict[str, Any]]) -> List[str]:
        """Return the photo addresses of the place."""
        images: List[str] = []
        for value in (info.get("image"), info.get("image11")):
            url = one_line(value)
            if url:
                images.append(url)
        for sample in samples:
            images.extend(sample["photos"])
        return dedupe(images)

    def _summary_of(self, info: Dict[str, Any], samples: List[Dict[str, Any]]) -> str:
        """Return the summary of the reviews of the place.

        When the provider holds no summary, the first three reviews that
        hold a text are used.
        """
        summary = one_line(info.get("rec_reason"))
        if summary:
            return summary
        texts = [sample["text"] for sample in samples if sample["text"]]
        return "\uff1b".join(texts[:3])

    def _nearby_of(self, info: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Return the places next to the place."""
        travel = self._dict(info.get("travel_info"))
        relation = self._dict(travel.get("navi_parking_relation"))
        nearby: List[Dict[str, Any]] = []
        for key in ("rec_parkings", "rec_pois"):
            for entry in self._list(relation.get(key)):
                item = self._dict(entry)
                name = one_line(item.get("name"))
                if not name:
                    continue
                nearby.append(
                    {
                        "name": name,
                        "distance": to_int(item.get("distance")),
                        "uid": one_line(item.get("uid")) or None,
                        "std_tag": one_line(item.get("std_tag")) or None,
                    }
                )
        return nearby

    def _point_of(
        self,
        content: Dict[str, Any],
        info: Dict[str, Any],
    ) -> Optional[Tuple[float, float]]:
        """Return the Baidu Mercator metres of the place.

        The best value comes first:

        1. content.point
        2. content.diPointX and content.diPointY
        3. detail_info.navi_xy.diPoint
        4. detail_info.point
        """
        point = self._dict(content.get("point"))
        x = to_float(point.get("x"))
        y = to_float(point.get("y"))
        if x is not None and y is not None:
            return (x, y)
        x = to_float(content.get("diPointX"))
        y = to_float(content.get("diPointY"))
        if x is not None and y is not None:
            # These two fields hold the Mercator metres times 100.
            return (x / 100.0, y / 100.0)
        navi = self._dict(info.get("navi_xy"))
        di_point = self._dict(navi.get("diPoint"))
        x = to_float(di_point.get("x"))
        y = to_float(di_point.get("y"))
        if x is not None and y is not None:
            return (x, y)
        point = self._dict(info.get("point"))
        x = to_float(point.get("x"))
        y = to_float(point.get("y"))
        if x is not None and y is not None:
            return (x, y)
        return None

    # ------------------------------------------------------------------
    # Route
    # ------------------------------------------------------------------

    def route(
        self,
        origin: Coord,
        destination: Coord,
        mode: str = "driving",
    ) -> Route:
        """Find a route between two GCJ-02 points."""
        if self.active_channel() == Channel.OFFICIAL:
            return self._route_official(origin, destination, mode)
        raise self.not_supported("route")

    def _route_official(
        self,
        origin: Coord,
        destination: Coord,
        mode: str,
    ) -> Route:
        """Find a route with the documented WebService API."""
        if mode != "driving":
            raise self.mode_error(mode)
        bd_origin = gcj02_to_bd09(origin[0], origin[1])
        bd_destination = gcj02_to_bd09(destination[0], destination[1])
        params = {
            "origin": "{0},{1}".format(bd_origin[1], bd_origin[0]),
            "destination": "{0},{1}".format(bd_destination[1], bd_destination[0]),
            "output": "json",
            "ak": self._ak(),
        }
        body = self.http.get_json(
            BASE + "direction/v2/driving",
            params=params,
            provider=self.name,
        )
        self._check_official(body)
        return self.parse_official_route(body, origin, destination, mode)

    def parse_official_route(
        self,
        body: Any,
        origin: Coord,
        destination: Coord,
        mode: str = "driving",
    ) -> Route:
        """Turn a direction/v2/driving reply into a route."""
        if not isinstance(body, dict):
            raise ProviderError("Baidu sent no data", ProviderStatus.ERROR)
        result = self._dict(body.get("result"))
        routes = result.get("routes")
        if not isinstance(routes, list) or not routes:
            raise ProviderError("Baidu found no route", ProviderStatus.ERROR)
        first = self._dict(routes[0])

        steps: List[Dict[str, Any]] = []
        raw_steps = first.get("steps")
        if isinstance(raw_steps, list):
            for raw_step in raw_steps:
                step = self._dict(raw_step)
                points: List[Coord] = []
                polyline = step.get("polyline")
                if isinstance(polyline, list):
                    for point in polyline:
                        point = self._dict(point)
                        values = point.get("polyline")
                        if isinstance(values, list) and len(values) >= 2:
                            lng, lat = bd09_to_gcj02(
                                self._as_float(values[0]), self._as_float(values[1])
                            )
                            points.append((lng, lat))
                steps.append(
                    {
                        "instruction": self._text(step.get("instruction")),
                        "road": self._text(step.get("road")),
                        "distance_m": self._as_float(step.get("distance")),
                        "duration_s": self._as_float(step.get("duration")),
                        "polyline": points,
                    }
                )

        return Route(
            provider=self.name,
            mode=mode,
            distance_m=self._as_float(first.get("distance")),
            duration_s=self._as_float(first.get("duration")),
            origin=origin,
            destination=destination,
            steps=steps,
            raw=body,
        )

    # ------------------------------------------------------------------
    # Small helpers
    # ------------------------------------------------------------------

    def _ak(self) -> str:
        """Return the AK to use.

        The official channel uses the key of the user. The direct channel
        uses the AK that Baidu ships in its own page bundle.
        """
        if self.active_channel() == Channel.OFFICIAL:
            return self.config.baidu_ak
        return BAIDU_FRONTEND_AK

    @staticmethod
    def _list(value: Any) -> List[Any]:
        """Return the value as a list. Return an empty list when it fails."""
        return value if isinstance(value, list) else []

    def _check_official(self, body: Any) -> None:
        """Raise an error when the official API did not answer with data."""
        self._check_rate_limit(body)
        if not isinstance(body, dict):
            raise ProviderError("Baidu sent no data", ProviderStatus.ERROR)
        status = body.get("status")
        if status is not None and int(status) != 0:
            # The message of the provider can be in Chinese. The interface
            # is English only, so the message stays in the raw reply.
            raise ProviderError(
                "Baidu answered with an error", ProviderStatus.ERROR, raw=body
            )

    def _check_rate_limit(self, body: Any) -> None:
        """Raise a rate limit error when the body says the rate is too high."""
        if is_rate_limited(body):
            raise ProviderError(
                "Baidu answered: the rate limit was hit",
                ProviderStatus.RATE_LIMITED,
            )
