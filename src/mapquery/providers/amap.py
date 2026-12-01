"""The Amap (Gaode) provider.

Two channels:

- direct: the front-end route of www.amap.com. It needs no key.
- official: the documented WebService API. It uses the key in AMAP_API_KEY.

Amap works in GCJ-02 and its order is lng,lat, which is the order that the
tool keeps. Every coordinate that leaves this module is GCJ-02 in
(lng, lat) order.

The search of the direct channel uses the data route of the page of the
provider, because the POI search of the data route answers with HTTP 403.
The details of a place always come from the page of the provider, so they
work with a key of the user and without one.
"""

import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import quote

from ..coords import CoordSystem
from ..hours import is_open_now
from ..http import is_rate_limited, safe_url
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
from ..text import dedupe, one_line, to_float
from .base import ALL_CHINA, Provider
from .direct_keys import AMAP_FRONTEND_KEY

# The base address of the direct channel.
DIRECT_BASE = "https://www.amap.com/_AMapService/v3/"

# The base address of the official channel.
OFFICIAL_BASE = "https://restapi.amap.com/v3/"

# The base address of the official v4 route. The cycling route of Amap is
# only there, the v3 route does not know it.
OFFICIAL_V4_BASE = "https://restapi.amap.com/v4/"

# The base address of the page of one place. The uid of the place is
# added to it.
DETAIL_BASE = "https://www.amap.com/ssr/place/"

# The data route of the page of the provider. It is the search that the
# page itself uses.
PAGE_SEARCH_URL = "https://www.amap.com/service/poiInfoPlan"

# The site the direct channel pretends to come from.
REFERER = "https://www.amap.com/"

# The area code of the whole country. The search of the page of Amap
# wants an area code, and this one searches everywhere.
COUNTRY_ADCODE = "100000"

# The name that the title of the page of a place ends with.
SITE_NAME = "\u9ad8\u5fb7\u5730\u56fe"

# The words that the description of the page of a place uses. They are
# written as escapes, so that the source code stays free of Chinese
# characters.
ADDRESS_WORD = "\u5730\u5740\uff1a"
PHONE_WORD = "\u7535\u8bdd\uff1a"
HOURS_WORD = "\u8425\u4e1a\u65f6\u95f4\uff1a"

# The sign that ends one part of the description of the page.
END_OF_SENTENCE = "\u3002"

# The separator between the parts of the title of the page.
TITLE_SEPARATOR = " - "

# The features of the direct channel. The POI search of the data route
# answers with HTTP 403, so the search of the page is used instead. The
# reverse geocode answers with a risk control body, so it cannot be done
# on this channel.
DIRECT_FEATURES = frozenset({"search", "geocode", "route", "detail"})

# The features of the official channel.
OFFICIAL_FEATURES = frozenset(
    {"search", "geocode", "reverse", "route", "district", "weather", "detail"}
)

# The route modes of the direct channel. Only driving was traced.
DIRECT_MODES = frozenset({"driving"})

# The route modes of the official channel. The name of the cycling mode is
# the one of the provider, "bicycling".
OFFICIAL_MODES = frozenset({"driving", "walking", "bicycling", "transit"})

# The largest page size of the search of the page of Amap.
MAX_PAGE_SIZE = 25

# The blocks of the page that hold the data of the place in the JSON-LD
# format of the web.
LD_JSON_BLOCK = re.compile(
    r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)

# The title of the page.
TITLE_TAG = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)

# The meta tags of the page. The pattern knows a tag with a quoted value,
# so that a sign in a value does not end the tag.
META_TAG = re.compile(r"<meta\b(?:[^>\"']|\"[^\"]*\"|'[^']*')*>", re.I)

# The attributes of a tag of the page.
ATTRIBUTE = re.compile(r"([\w:-]+)\s*=\s*[\"']([^\"']*)[\"']", re.I)

# The signs that separate two phone numbers. The fullwidth signs are
# written as escapes, so that the source code stays free of Chinese
# characters.
PHONE_SEPARATORS = re.compile(r"[;\uff1b,\uff0c]")

# The HTML entities of the pages, and the characters they stand for.
HTML_ENTITIES = (
    ("&amp;", "&"),
    ("&lt;", "<"),
    ("&gt;", ">"),
    ("&quot;", '"'),
    ("&#39;", "'"),
)


def _unescape(text: str) -> str:
    """Return the text without the basic HTML entities.

    Only the basic entities are replaced. A full unescape would turn a text
    such as "&centerX" into a wrong text, because "&cent" is an old HTML
    entity.
    """
    for entity, char in HTML_ENTITIES:
        text = text.replace(entity, char)
    return text


def _now_stamp() -> str:
    """Return the current moment as an ISO 8601 stamp in UTC."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class AmapProvider(Provider):
    """Amap (Gaode), in GCJ-02."""

    name = "amap"
    display_name = "Amap (Gaode)"
    key_env_var = "AMAP_API_KEY"

    # The features that the direct channel cannot do. They all work on
    # the official channel, so they need the key of the user.
    key_features = frozenset({"reverse", "district", "weather"})

    def channels(self) -> List[Channel]:
        """Return the channels this provider can use."""
        return [Channel.DIRECT, Channel.OFFICIAL]

    def features_for(self, channel: Channel) -> Set[str]:
        """Return the features this provider can do on one channel."""
        if channel == Channel.OFFICIAL:
            return set(OFFICIAL_FEATURES)
        return set(DIRECT_FEATURES)

    def modes_for(self, channel: Channel) -> Set[str]:
        """Return the route modes this provider can do on one channel."""
        if channel == Channel.OFFICIAL:
            return set(OFFICIAL_MODES)
        return set(DIRECT_MODES)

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
            # The data route of the page of Amap cannot search near a
            # point. The official channel can do it, with the key of the
            # user.
            raise self.not_supported("search with a near filter")
        return self._search_page(keyword, city, limit)

    def _search_official(
        self,
        keyword: str,
        city: Optional[str],
        near: Optional[Coord],
        radius: Optional[float],
        limit: int,
    ) -> List[Place]:
        """Search with the documented WebService API and the key of the user."""
        params: Dict[str, Any] = {
            "keywords": keyword,
            "city": city or ALL_CHINA,
            "offset": str(max(1, min(int(limit), 25))),
            "page": "1",
            "key": self.config.amap_key,
            "output": "json",
        }
        if near is not None:
            params = {
                "location": "{0},{1}".format(near[0], near[1]),
                "keywords": keyword,
                "radius": str(int(radius if radius else 1000)),
                "offset": str(max(1, min(int(limit), 25))),
                "page": "1",
                "key": self.config.amap_key,
                "output": "json",
            }
            path = "place/around"
        else:
            path = "place/text"

        body = self.http.get_json(
            OFFICIAL_BASE + path,
            params=params,
            provider=self.name,
        )
        return self.parse_search(body)

    def _search_page(self, keyword: str, city: Optional[str], limit: int) -> List[Place]:
        """Search with the data route of the page of the provider.

        The data route of the provider answers with HTTP 403, so the search
        of the direct channel uses the data route of the page of the
        provider. It needs no key of the user.
        """
        adcode = self._adcode_of(city)
        body = self._page_search(keyword, adcode, limit)
        places = self.parse_page_search(body)
        if places or city or adcode != COUNTRY_ADCODE:
            return places

        # The route of the page cannot search the whole country. It
        # answers with the area code of the city that the request came
        # from, so the search is tried again with that code. The retry is
        # only for a search without a city: a city that the provider does
        # not know must not answer with the places of another city.
        found = self._adcode_of_reply(body)
        if not found or found == adcode:
            return places
        body = self._page_search(keyword, found, limit)
        return self.parse_page_search(body)

    def _page_search(self, keyword: str, adcode: str, limit: int) -> Any:
        """Call the data route of the page of the provider."""
        params: Dict[str, Any] = {
            "keywords": keyword,
            "city": adcode,
            "dir": "0",
            "pagesize": str(max(1, min(int(limit), MAX_PAGE_SIZE))),
            "pagenum": "1",
            "addr_poi_merge": "false",
        }
        return self.http.get_json(
            PAGE_SEARCH_URL,
            params=params,
            referer=REFERER,
            provider=self.name,
        )

    def _adcode_of_reply(self, body: Any) -> str:
        """Return the area code that the provider used for the request."""
        if not isinstance(body, dict):
            return ""
        data = self._dict(body.get("data"))
        return one_line(data.get("adcode"))

    def parse_search(self, body: Any) -> List[Place]:
        """Turn a place/text or place/around reply into a list of places."""
        self._check_status(body)
        if not isinstance(body, dict):
            return []
        pois = body.get("pois")
        if not isinstance(pois, list):
            return []
        places: List[Place] = []
        for entry in pois:
            if not isinstance(entry, dict):
                continue
            location = self._split_location(entry.get("location"))
            if location is None:
                continue
            places.append(
                Place(
                    name=self._text(entry.get("name")),
                    address=self._text(entry.get("address")),
                    lng=location[0],
                    lat=location[1],
                    provider=self.name,
                    category=self._text(entry.get("type")) or None,
                    uid=self._text(entry.get("id")) or None,
                    raw=entry,
                )
            )
        return places

    def parse_page_search(self, body: Any) -> List[Place]:
        """Turn a reply of the search of the page into a list of places.

        A place of the search of the page has no name of a category. It
        has the code of the type of the place, such as 050121, and that
        code is the category of the place.
        """
        if not isinstance(body, dict):
            return []
        data = self._dict(body.get("data"))
        rows = data.get("poi_list")
        if not isinstance(rows, list):
            return []
        places: List[Place] = []
        for entry in rows:
            if not isinstance(entry, dict):
                continue
            location = self._dict(entry.get("location"))
            lng = to_float(location.get("lng"))
            lat = to_float(location.get("lat"))
            if lng is None or lat is None:
                continue
            places.append(
                Place(
                    name=one_line(entry.get("name")),
                    address=one_line(entry.get("address")),
                    lng=lng,
                    lat=lat,
                    provider=self.name,
                    category=one_line(entry.get("typecode")) or None,
                    uid=one_line(entry.get("id")) or None,
                    raw=entry,
                )
            )
        return places

    def _adcode_of(self, city: Optional[str]) -> str:
        """Return the area code of a city.

        The search of the page of Amap wants an area code, such as 110000
        for Beijing, and not the name of the city. A number is used as it
        is. A name is asked of the provider. The code of the whole country
        is used when there is no city and when the provider does not know
        the name.
        """
        name = one_line(city)
        if not name:
            return COUNTRY_ADCODE
        if name.isdigit():
            return name
        return self._ask_adcode(name) or COUNTRY_ADCODE

    def _ask_adcode(self, city: str) -> str:
        """Ask the district route of the direct channel for the code of a city."""
        params = self._direct_params(
            {
                "keywords": city,
                "subdistrict": "1",
                "extensions": "all",
            }
        )
        body = self.http.get_json(
            DIRECT_BASE + "config/district",
            params=params,
            referer=REFERER,
            provider=self.name,
            headers={"Origin": REFERER},
        )
        return self.parse_adcode(body)

    def parse_adcode(self, body: Any) -> str:
        """Return the area code of the first district of a reply."""
        if not isinstance(body, dict):
            return ""
        districts = body.get("districts")
        if not isinstance(districts, list):
            district = body.get("district")
            districts = [district] if isinstance(district, dict) else []
        for entry in districts:
            if not isinstance(entry, dict):
                continue
            code = one_line(entry.get("adcode"))
            if code:
                return code
        return ""

    # ------------------------------------------------------------------
    # Geocode
    # ------------------------------------------------------------------

    def geocode(self, address: str, city: Optional[str] = None) -> GeoResult:
        """Turn an address into coordinates in GCJ-02."""
        if self.active_channel() == Channel.OFFICIAL:
            params = {
                "address": address,
                "city": city or ALL_CHINA,
                "key": self.config.amap_key,
                "output": "json",
            }
            body = self.http.get_json(
                OFFICIAL_BASE + "geocode/geo",
                params=params,
                provider=self.name,
            )
            return self.parse_geocode(body)

        params = self._direct_params({"address": address, "city": city or ALL_CHINA})
        body = self.http.get_json(
            DIRECT_BASE + "geocode/geo",
            params=params,
            referer=REFERER,
            provider=self.name,
            headers={"Origin": REFERER},
        )
        return self.parse_geocode(body)

    def parse_geocode(self, body: Any) -> GeoResult:
        """Turn a geocode/geo reply into a geo result."""
        self._check_status(body)
        if not isinstance(body, dict):
            raise ProviderError("Amap sent no data", ProviderStatus.ERROR)
        geocodes = body.get("geocodes")
        if not isinstance(geocodes, list) or not geocodes:
            raise ProviderError(
                "Amap found no place for the address", ProviderStatus.ERROR
            )
        first = self._dict(geocodes[0])
        location = self._split_location(first.get("location"))
        if location is None:
            raise ProviderError(
                "Amap found no place for the address", ProviderStatus.ERROR
            )
        return GeoResult(
            provider=self.name,
            address=self._text(first.get("formatted_address")),
            lng=location[0],
            lat=location[1],
            level=self._text(first.get("level")) or None,
            raw=body,
        )

    # ------------------------------------------------------------------
    # Reverse geocode
    # ------------------------------------------------------------------

    def reverse_geocode(self, lng: float, lat: float) -> GeoResult:
        """Turn GCJ-02 coordinates into an address."""
        if self.active_channel() != Channel.OFFICIAL:
            raise self.not_supported("reverse")
        params = {
            "location": "{0},{1}".format(lng, lat),
            "key": self.config.amap_key,
            "output": "json",
        }
        body = self.http.get_json(
            OFFICIAL_BASE + "geocode/regeo",
            params=params,
            provider=self.name,
        )
        return self.parse_reverse(body)

    def parse_reverse(self, body: Any) -> GeoResult:
        """Turn a geocode/regeo reply into a geo result."""
        self._check_status(body)
        if not isinstance(body, dict):
            raise ProviderError("Amap sent no data", ProviderStatus.ERROR)
        regeocode = self._dict(body.get("regeocode"))
        location = self._split_location(regeocode.get("location"))
        if location is None:
            raise ProviderError(
                "Amap found no address for the point", ProviderStatus.ERROR
            )
        return GeoResult(
            provider=self.name,
            address=self._text(regeocode.get("formatted_address")),
            lng=location[0],
            lat=location[1],
            raw=body,
        )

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
        channel = self.active_channel()
        if mode not in self.modes_for(channel):
            raise self.mode_error(mode)

        if channel == Channel.OFFICIAL:
            params = {
                "origin": "{0},{1}".format(origin[0], origin[1]),
                "destination": "{0},{1}".format(destination[0], destination[1]),
                "key": self.config.amap_key,
                "output": "json",
            }
            body = self.http.get_json(
                self._official_route_url(mode),
                params=params,
                provider=self.name,
            )
            return self.parse_route(body, origin, destination, mode)

        params = self._direct_params(
            {
                "origin": "{0},{1}".format(origin[0], origin[1]),
                "destination": "{0},{1}".format(destination[0], destination[1]),
            }
        )
        body = self.http.get_json(
            DIRECT_BASE + "direction/driving",
            params=params,
            referer=REFERER,
            provider=self.name,
            headers={"Origin": REFERER},
        )
        return self.parse_route(body, origin, destination, mode)

    def parse_route(
        self,
        body: Any,
        origin: Coord,
        destination: Coord,
        mode: str = "driving",
    ) -> Route:
        """Turn a route reply into a route.

        The v3 route holds its paths under route.paths. The v4 route,
        which is the one that knows the cycling mode, holds them under
        data.paths. Both shapes are read here, and both give the same
        steps.
        """
        self._check_status(body)
        if not isinstance(body, dict):
            raise ProviderError("Amap sent no data", ProviderStatus.ERROR)
        paths = self._route_paths(body)
        if not paths:
            raise ProviderError("Amap found no route", ProviderStatus.ERROR)
        first = self._dict(paths[0])

        steps: List[Dict[str, Any]] = []
        raw_steps = first.get("steps")
        if isinstance(raw_steps, list):
            for raw_step in raw_steps:
                step = self._dict(raw_step)
                steps.append(
                    self._make_step(
                        step.get("instruction"),
                        step.get("road"),
                        step.get("distance"),
                        step.get("duration"),
                        self._parse_polyline(step.get("polyline")),
                        step.get("action"),
                    )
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
    # District and weather
    # ------------------------------------------------------------------

    def district(self, keyword: str) -> List[Dict[str, Any]]:
        """Return the administrative districts of a keyword."""
        if self.active_channel() != Channel.OFFICIAL:
            raise self.not_supported("district")
        params = {
            "keywords": keyword,
            "subdistrict": "1",
            "key": self.config.amap_key,
            "output": "json",
        }
        body = self.http.get_json(
            OFFICIAL_BASE + "config/district",
            params=params,
            provider=self.name,
        )
        self._check_status(body)
        districts = body.get("districts")
        if not isinstance(districts, list):
            return []
        return [item for item in districts if isinstance(item, dict)]

    def weather(self, adcode: str) -> Dict[str, Any]:
        """Return the weather of an area code."""
        if self.active_channel() != Channel.OFFICIAL:
            raise self.not_supported("weather")
        params = {
            "city": adcode,
            "extensions": "all",
            "key": self.config.amap_key,
            "output": "json",
        }
        body = self.http.get_json(
            OFFICIAL_BASE + "weather/weatherInfo",
            params=params,
            provider=self.name,
        )
        self._check_status(body)
        return body

    # ------------------------------------------------------------------
    # Place detail
    # ------------------------------------------------------------------

    def detail(self, uid: str) -> PlaceDetail:
        """Return all the fields of one place, found by its uid.

        The details always come from the page of the provider, so they
        work with a key of the user and without one.
        """
        url = DETAIL_BASE + quote(str(uid), safe="")
        response = self.http.request_text(
            url,
            referer=REFERER,
            provider=self.name,
            headers={"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"},
        )
        return self.parse_detail(response.text, uid, response.url)

    def parse_detail(self, html: str, uid: str, source_url: str = "") -> PlaceDetail:
        """Turn the page of a place into a place detail.

        The page holds the fields of the place in a JSON-LD block, in its
        title and in its description. It holds no rating, no reviews, no
        facilities and no places next to it, so those fields are named in
        the missing fields of the place.
        """
        title = self._title_of(html)
        business = self._local_business(html)
        url = source_url or (DETAIL_BASE + quote(str(uid), safe=""))
        if not business:
            if self._title_names_place(title):
                # The page holds a place, but its structure changed and
                # the fields of the place cannot be read.
                raise self._parse_error(url)
            raise ProviderError(
                "Amap found no place for the uid {0}".format(one_line(uid)),
                ProviderStatus.NOT_FOUND,
            )
        name = one_line(business.get("name"))
        if not name:
            raise self._parse_error(url)

        description = self._meta_description(html)
        address = self._address_of(business) or self._field_of(description, ADDRESS_WORD)
        phone = self._phones_of(business) or self._split_phones(
            self._field_of(description, PHONE_WORD)
        )
        hours = self._field_of(description, HOURS_WORD)
        lng, lat = self._point_of(business)
        category = self._category_of(title)

        detail = PlaceDetail(
            provider=self.name,
            name=name,
            uid=uid or None,
            address=address or None,
            phone=phone,
            lng=lng,
            lat=lat,
            coord_system=CoordSystem.GCJ02 if lng is not None else None,
            raw_lng=lng,
            raw_lat=lat,
            category=category or None,
            category_tags=[category] if category else [],
            business_hours=hours or None,
            open_now=is_open_now(hours),
            images=self._images_of(business),
            description=description or None,
            source_url=url,
            fetched_at=_now_stamp(),
            raw={
                "title": title,
                "meta_description": description,
                "local_business": business,
            },
        )
        detail.missing_fields = missing_detail_fields(detail)
        return detail

    def _parse_error(self, url: str) -> ProviderError:
        """Return the error for a page of a place that cannot be read."""
        return ProviderError(
            "the page of the place changed and its fields could not be read: {0}".format(
                safe_url(url)
            ),
            ProviderStatus.PARSE_ERROR,
        )

    def _local_business(self, html: str) -> Dict[str, Any]:
        """Return the object of the place of the page.

        The page holds the object in a JSON-LD block. The block holds the
        object directly or as a node of a graph. Return an empty dict when
        the page holds no object of the place.
        """
        for item in self._json_ld_objects(html):
            if self._has_type(item, "LocalBusiness"):
                return item
        return {}

    def _json_ld_objects(self, html: str) -> List[Dict[str, Any]]:
        """Return the objects of the JSON-LD blocks of the page."""
        objects: List[Dict[str, Any]] = []
        for block in LD_JSON_BLOCK.findall(html):
            try:
                payload = json.loads(block.strip())
            except ValueError:
                continue
            items = payload if isinstance(payload, list) else [payload]
            for item in items:
                if not isinstance(item, dict):
                    continue
                objects.append(item)
                graph = item.get("@graph")
                if isinstance(graph, list):
                    objects.extend(node for node in graph if isinstance(node, dict))
        return objects

    @staticmethod
    def _has_type(item: Dict[str, Any], name: str) -> bool:
        """Return True when the object has the wanted type."""
        value = item.get("@type")
        if isinstance(value, str):
            return value == name
        if isinstance(value, list):
            return name in value
        return False

    def _address_of(self, business: Dict[str, Any]) -> str:
        """Return the address of the place.

        The object of the place holds the street and the city of the
        address. The city comes in front of the street, when the street
        does not hold it already.
        """
        value = business.get("address")
        if isinstance(value, str):
            return one_line(value)
        address = self._dict(value)
        street = one_line(address.get("streetAddress"))
        locality = one_line(address.get("addressLocality"))
        if street and locality and locality not in street:
            street = locality + street
        return street

    def _phones_of(self, business: Dict[str, Any]) -> List[str]:
        """Return the phone numbers of the place."""
        return self._split_phones(business.get("telephone"))

    def _split_phones(self, value: Any) -> List[str]:
        """Return the phone numbers of a value. Every number is kept once."""
        if isinstance(value, list):
            parts = [one_line(item) for item in value]
        else:
            parts = [one_line(part) for part in PHONE_SEPARATORS.split(one_line(value))]
        return dedupe(parts)

    def _images_of(self, business: Dict[str, Any]) -> List[str]:
        """Return the addresses of the photos of the place.

        The object of the place holds the photo as a text, as an object
        with a url, or as a list of both.
        """
        value = business.get("image")
        urls: List[str] = []
        if isinstance(value, str):
            urls.append(value)
        elif isinstance(value, dict):
            url = value.get("url")
            if isinstance(url, str):
                urls.append(url)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, str):
                    urls.append(item)
                elif isinstance(item, dict):
                    url = item.get("url")
                    if isinstance(url, str):
                        urls.append(url)
        return dedupe(urls)

    def _point_of(self, business: Dict[str, Any]) -> Tuple[Optional[float], Optional[float]]:
        """Return the point of the place, in GCJ-02.

        The object of the place holds the point as a longitude and a
        latitude. They are GCJ-02 already, so the tool needs no change.
        """
        geo = self._dict(business.get("geo"))
        return (to_float(geo.get("longitude")), to_float(geo.get("latitude")))

    def _title_of(self, html: str) -> str:
        """Return the title of the page."""
        match = TITLE_TAG.search(html)
        if match is None:
            return ""
        return one_line(_unescape(match.group(1)))

    def _title_parts(self, title: str) -> List[str]:
        """Return the parts of the title of the page."""
        return [part.strip() for part in title.split(TITLE_SEPARATOR) if part.strip()]

    def _category_of(self, title: str) -> str:
        """Return the category of the place, from the title of the page.

        The title of the page of a place is "name - city - category - site".
        The category is the part in front of the last one.
        """
        parts = self._title_parts(title)
        if len(parts) < 2:
            return ""
        return parts[-2]

    def _title_names_place(self, title: str) -> bool:
        """Return True when the title of the page names a place."""
        parts = self._title_parts(title)
        if len(parts) < 2:
            return False
        return parts[-1] == SITE_NAME

    def _meta_description(self, html: str) -> str:
        """Return the description of the page.

        The meta tag with the name description comes first. The tag with
        the property og:description is the fallback.
        """
        fallback = ""
        for tag in META_TAG.findall(html):
            content = self._attribute(tag, "content")
            if not content:
                continue
            if self._attribute(tag, "name").lower() == "description":
                return one_line(_unescape(content))
            if self._attribute(tag, "property").lower() == "og:description":
                fallback = fallback or one_line(_unescape(content))
        return fallback

    def _field_of(self, description: str, word: str) -> str:
        """Return the value that follows a word in the description of the page."""
        index = description.find(word)
        if index < 0:
            return ""
        value = description[index + len(word):]
        end = value.find(END_OF_SENTENCE)
        if end >= 0:
            value = value[:end]
        return one_line(value)

    @staticmethod
    def _attribute(tag: str, name: str) -> str:
        """Return the value of one attribute of a tag of the page."""
        for match in ATTRIBUTE.finditer(tag):
            if match.group(1).lower() == name.lower():
                return match.group(2)
        return ""

    # ------------------------------------------------------------------
    # Small helpers
    # ------------------------------------------------------------------

    def _direct_params(self, extra: Dict[str, Any]) -> Dict[str, Any]:
        """Return the query string of the direct channel."""
        params: Dict[str, Any] = {
            "key": AMAP_FRONTEND_KEY,
            "platform": "JS",
            "s": "rsv3",
            "logversion": "2.0",
            "sdkversion": "2.0",
            "cetype": "unify",
        }
        params.update(extra)
        return params

    @staticmethod
    def _official_route_path(mode: str) -> str:
        """Return the path of one route mode of the official channel."""
        paths = {
            "driving": "direction/driving",
            "walking": "direction/walking",
            "bicycling": "direction/bicycling",
            "transit": "direction/transit/integrated",
        }
        return paths.get(mode, "direction/driving")

    @classmethod
    def _official_route_url(cls, mode: str) -> str:
        """Return the address of one route mode of the official channel.

        The cycling route of Amap is on the v4 route only. The v3 route
        does not know it.
        """
        if mode == "bicycling":
            return OFFICIAL_V4_BASE + cls._official_route_path(mode)
        return OFFICIAL_BASE + cls._official_route_path(mode)

    @staticmethod
    def _route_paths(body: Dict[str, Any]) -> List[Any]:
        """Return the paths of a route reply.

        The v3 route holds them under route.paths. The v4 route holds
        them under data.paths. The v4 route is the one that knows the
        cycling mode, so both places are read here.
        """
        for holder in ("route", "data"):
            section = body.get(holder)
            if not isinstance(section, dict):
                continue
            paths = section.get("paths")
            if isinstance(paths, list):
                return paths
        return []

    def _check_status(self, body: Any) -> None:
        """Raise an error when Amap did not answer with data.

        The v3 API of Amap uses status "1" for a good answer and status
        "0" for a failed one. The v4 API uses errcode 0 for a good answer
        and a non zero errcode for a failed one. A rate limit is reported
        with the rate limit status.
        """
        if is_rate_limited(body):
            raise ProviderError(
                "Amap answered: the rate limit was hit",
                ProviderStatus.RATE_LIMITED,
            )
        if not isinstance(body, dict):
            raise ProviderError("Amap sent no data", ProviderStatus.ERROR)

        errcode = body.get("errcode")
        if errcode is not None:
            # This is the v4 shape. A non zero errcode is a failure.
            if self._as_float(errcode, -1.0) != 0.0:
                # The message of the provider can be in Chinese. The
                # interface is English only, so the message stays in the
                # raw reply.
                raise ProviderError(
                    "Amap answered with an error", ProviderStatus.ERROR, raw=body
                )
            return

        status = self._text(body.get("status"))
        if status and status != "1":
            # The message of the provider can be in Chinese. The interface
            # is English only, so the message stays in the raw reply.
            raise ProviderError(
                "Amap answered with an error", ProviderStatus.ERROR, raw=body
            )

    def _split_location(self, value: Any) -> Optional[Coord]:
        """Return a "lng,lat" string as a pair of floats.

        Return None when the text cannot be read.
        """
        if not isinstance(value, str) or "," not in value:
            return None
        parts = value.split(",")
        if len(parts) < 2:
            return None
        try:
            return (float(parts[0]), float(parts[1]))
        except ValueError:
            return None
