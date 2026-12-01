"""The Tencent Maps provider.

Two channels:

- direct: the front-end route of map.qq.com. It needs no key.
- official: the documented WebService API. It uses the key in TENCENT_MAP_KEY.

Both channels use the same address, https://apis.map.qq.com/ws/. The
official channel only uses the key of the user.

The details of one place come from the page of the place, which the
provider renders on the server. The page needs no key, so the details
work on both channels.

Tencent works in GCJ-02 and its order is lat,lng. Every coordinate that
leaves this module is GCJ-02 in (lng, lat) order.
"""

import html
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import quote

from ..coords import CoordSystem
from ..hours import is_open_now
from ..http import is_rate_limited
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
from .base import Provider
from .direct_keys import TENCENT_FRONTEND_KEY

# The base address of both channels.
BASE = "https://apis.map.qq.com/ws/"

# The site the direct channel pretends to come from.
REFERER = "https://map.qq.com/"

# The page of one place. The provider renders it on the server.
DETAIL_URL = "https://map.qq.com/m/detail/poi/poid={0}"

# The features of the direct channel.
DIRECT_FEATURES = frozenset(
    {"search", "geocode", "reverse", "route", "district", "detail"}
)

# The features of the official channel.
OFFICIAL_FEATURES = frozenset(
    {"search", "geocode", "reverse", "route", "district", "detail"}
)

# The route modes that work on both channels. The name of the cycling
# mode is the one of the provider, "bicycling".
MODES = frozenset({"driving", "walking", "bicycling", "transit"})


# ----------------------------------------------------------------------
# The page of a place
# ----------------------------------------------------------------------

# The pattern of an opening tag of one kind, such as the div of the title.
_OPENING_TAG = r"<{0}\b[^>]*>"

# The pattern of the bar of a rating. The page holds the width as a style.
_RATING_WIDTH = re.compile(r"avgRating\"[^>]*width:\s*(\d+(?:\.\d+)?)%")

# The pattern of a number in the text of the page, such as the cost.
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")

# The width of a full bar of the rating. The page shows five points as a
# full bar, so the width of the bar is divided by twenty.
_RATING_SCALE = 20.0

# The separators between two phone numbers.
_PHONE_SEPARATORS = "[,;\u3001\uff0c\uff1b]"

# The sign that joins the tags of the reviews.
_REVIEW_SIGN = "\uff1b"

# The labels that the page puts around the blocks of a place. They are
# written as escapes, so that the source code stays free of Chinese
# characters.
_LABEL_INTRO = "\u666f\u70b9\u4ecb\u7ecd"
_LABEL_HOURS = "\u5f00\u653e\u65f6\u95f4"

# The note that says that the text of the page was made by a machine.
_MACHINE_NOTE = re.compile(r"\[[^\]]*(?:AI|\u4eba\u5de5\u667a\u80fd)[^\]]*\]")

# The message of the provider when the page holds no place.
_NO_PLACE = "\u6682\u65e0\u8be6\u60c5\u6570\u636e"

# The block that the provider shows when the page holds no place.
_NO_PLACE_BLOCK = '<div class="none-result"'


def _classes_of(tag: str) -> List[str]:
    """Return the classes of one opening tag."""
    match = re.search(r'class="([^"]*)"', tag)
    if match is None:
        return []
    return match.group(1).split()


def _end_of_element(page: str, start: int, tag: str) -> int:
    """Return where the element that starts at that place ends."""
    depth = 1
    for match in re.finditer(r"<(/?)" + tag + r"\b", page[start:]):
        if match.group(1):
            depth -= 1
            if depth == 0:
                return start + match.start()
        else:
            depth += 1
    return len(page)


def _elements(page: str, class_name: str, tag: str = "div") -> List[str]:
    """Return the inside of every element of the page with that class.

    The end of an element is found by counting the tags of the same
    kind, so an element that holds other elements is read whole.
    """
    found: List[str] = []
    for match in re.finditer(_OPENING_TAG.format(tag), page):
        if class_name not in _classes_of(match.group(0)):
            continue
        start = match.end()
        found.append(page[start:_end_of_element(page, start, tag)])
    return found


def _element(page: str, class_name: str, tag: str = "div") -> Optional[str]:
    """Return the inside of the first element of the page with that class."""
    elements = _elements(page, class_name, tag)
    if not elements:
        return None
    return elements[0]


def _positions_of(page: str, class_name: str, tag: str = "div") -> List[int]:
    """Return where the text of every element with that class starts.

    A position is the place right after the opening tag of the element.
    """
    positions: List[int] = []
    for match in re.finditer(_OPENING_TAG.format(tag), page):
        if class_name in _classes_of(match.group(0)):
            positions.append(match.end())
    return positions


def _position_of(page: str, class_name: str, tag: str = "div") -> Optional[int]:
    """Return where the text of the first element with that class starts."""
    positions = _positions_of(page, class_name, tag)
    if not positions:
        return None
    return positions[0]


def _element_after(page: str, position: int, tag: str = "div") -> Optional[str]:
    """Return the inside of the first element that starts after that place."""
    match = re.search(_OPENING_TAG.format(tag), page[position:])
    if match is None:
        return None
    start = position + match.end()
    return page[start:_end_of_element(page, start, tag)]


def _text_of(fragment: str) -> str:
    """Return the text of a piece of HTML.

    The tags are dropped, the entities become their text and the white
    space becomes a single space.
    """
    return one_line(html.unescape(re.sub(r"<[^>]+>", "", fragment)))


def _element_text(page: str, class_name: str, tag: str = "div") -> Optional[str]:
    """Return the text of the first element of the page with that class."""
    inside = _element(page, class_name, tag)
    if inside is None:
        return None
    return _text_of(inside)


def _link_value(value: str) -> str:
    """Return the value of a link of the page.

    The only escaped separator of a link of the page is "&amp;". A full
    HTML unescape would turn "&centerX" into a wrong text, because
    "&cent" is an old HTML entity, so the separator is replaced by hand.
    """
    return one_line(value.replace("&amp;", "&"))


def _params_of(link: str) -> Dict[str, str]:
    """Return the parameters of a link of the page.

    A link of the page holds its parameters after the path, and there is
    no question mark in front of them.
    """
    query = link.partition("?")[2]
    if not query:
        query = link.partition("/m/nearby/search/")[2]
    params: Dict[str, str] = {}
    for part in query.split("&"):
        name, _, value = part.partition("=")
        if name:
            params[name] = value
    return params


def _phones_of(page: str) -> List[str]:
    """Return the phone numbers of the place.

    The page holds the number in a text and in a link that the phone
    dials. The same number is in both, so it is kept once.
    """
    numbers: List[str] = []
    text = _element_text(page, "poiDetailTelTxt", "span")
    if text:
        for part in re.split(_PHONE_SEPARATORS, text):
            part = part.strip()
            if part:
                numbers.append(part)
    for value in re.findall(r'href="tel:([^"]*)"', page):
        number = _link_value(value)
        if number:
            numbers.append(number)
    return dedupe(numbers)


def _images_of(page: str) -> List[str]:
    """Return the addresses of the photos of the place."""
    addresses: List[str] = []
    for match in re.finditer(r"<img\b[^>]*>", page):
        tag = match.group(0)
        if "poiDetailImgSwipeImg" not in _classes_of(tag):
            continue
        source = re.search(r'src="([^"]*)"', tag)
        if source is None:
            continue
        address = _link_value(source.group(1))
        if address:
            addresses.append(address)
    return dedupe(addresses)


def _hot_tags_of(page: str) -> List[str]:
    """Return the tags that the page puts above the reviews."""
    tags: List[str] = []
    for inside in _elements(page, "poiDetailHotTagsContent", "span"):
        text = _text_of(inside)
        if text:
            tags.append(text)
    return dedupe(tags)


def _rating_width_of(page: str) -> Optional[float]:
    """Return the width of the bar of the rating of the place."""
    inside = _element(page, "poiDetailRating")
    if inside is None:
        return None
    match = _RATING_WIDTH.search(inside)
    if match is None:
        return None
    return to_float(match.group(1))


def _avg_cost_of(page: str) -> Optional[float]:
    """Return the average cost of the place.

    The page writes the cost as a number of yuan. A negative number means
    that the provider has no cost for the place, so there is no cost.
    """
    text = _element_text(page, "poiDetailPrice", "span")
    if not text:
        return None
    match = _NUMBER.search(text)
    if match is None:
        return None
    value = to_float(match.group(0))
    if value is None or value < 0:
        return None
    return value


def _reviews_of(page: str) -> List[Dict[str, Any]]:
    """Return the reviews of the place.

    One review holds the user, the time and the text. The page shows the
    reviews of the list and the reviews of the gallery, and the same
    review can be in both, so a review that is already there is not
    added again.
    """
    samples: List[Dict[str, Any]] = []
    seen: List[str] = []
    for block in _elements(page, "poiDetailCommentsContent"):
        user = _element_text(block, "poiDetailCommentsUser")
        when = _element_text(block, "poiDetailCommentsTime")
        text = _element_text(block, "poiDetailAllLineTxt", "span")
        if not text:
            continue
        key = "|".join([user or "", when or "", text])
        if key in seen:
            continue
        seen.append(key)
        samples.append({"user": user or "", "time": when or "", "text": text})
    return samples


def _description_of(page: str) -> Optional[str]:
    """Return the description of the place.

    The description is the text that the page puts under the title of
    the introduction, up to the opening hours. The page adds the labels
    of its blocks and a note that says that the text was made by a
    machine, and those are dropped.
    """
    start = _position_of(page, "poiDetailIntroductionTitle")
    if start is None:
        return None

    ends: List[int] = []
    for position in _positions_of(page, "poiDetailIntroductionTitle")[1:]:
        ends.append(position)
    for class_name in ("poiDetailOpenTime", "poiDetailThirdPart"):
        end = _position_of(page, class_name)
        if end is not None:
            ends.append(end)
    ends = [end for end in ends if end > start]

    if ends:
        fragment = page[start:min(ends)]
    else:
        # Nothing of the page marks the end of the introduction. The
        # element that comes after the title holds it.
        fragment = _element_after(page, _end_of_element(page, start, "div")) or ""

    text = _text_of(fragment)
    text = text.replace(_LABEL_INTRO, " ").replace(_LABEL_HOURS, " ")
    text = _MACHINE_NOTE.sub(" ", text)
    text = one_line(text)
    return text or None


def _nearby_of(page: str) -> List[Dict[str, Any]]:
    """Return the places that the page holds next to the place.

    The link of a place next to it holds the point of the place in the
    parameters centerX and centerY. That point is GCJ-02, which is the
    system that the tool keeps.
    """
    nearby: List[Dict[str, Any]] = []
    for match in re.finditer(r'data-href="([^"]*)"', page):
        link = _link_value(match.group(1))
        if "/m/nearby/search/" not in link:
            continue
        params = _params_of(link)
        nearby.append(
            {
                "name": params.get("placename", ""),
                "city": params.get("city", ""),
                "lng": to_float(params.get("centerX")),
                "lat": to_float(params.get("centerY")),
                "url": link,
            }
        )
    return nearby


def _holds_no_place(page: str) -> bool:
    """Return True when the page holds no place.

    The provider shows a block of its own when it has no place for the
    uid that was asked for.
    """
    return _NO_PLACE_BLOCK in page or _NO_PLACE in page


def _point_of(nearby: List[Dict[str, Any]]) -> Optional[Tuple[float, float]]:
    """Return the point of the place, from the places next to it."""
    for item in nearby:
        lng = item.get("lng")
        lat = item.get("lat")
        if lng is not None and lat is not None:
            return (lng, lat)
    return None


class TencentProvider(Provider):
    """Tencent Maps, in GCJ-02."""

    name = "tencent"
    display_name = "Tencent Maps"
    key_env_var = "TENCENT_MAP_KEY"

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
        return set(MODES)

    def key(self) -> str:
        """Return the key to use. The official channel uses the key of the user."""
        if self.active_channel() == Channel.OFFICIAL:
            return self.config.tencent_key
        return TENCENT_FRONTEND_KEY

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
        if near is not None:
            # The suggestion route has no near filter.
            raise self.not_supported("search with a near filter")

        params: Dict[str, Any] = {
            "keyword": keyword,
            "key": self.key(),
        }
        if city:
            params["region"] = city
        body = self.http.get_json(
            BASE + "place/v1/suggestion",
            params=params,
            referer=REFERER,
            provider=self.name,
        )
        places = self.parse_search(body)
        return places[: max(1, int(limit))]

    def parse_search(self, body: Any) -> List[Place]:
        """Turn a place/v1/suggestion reply into a list of places."""
        self._check_status(body)
        if not isinstance(body, dict):
            return []
        rows = body.get("data")
        if not isinstance(rows, list):
            return []
        places: List[Place] = []
        for entry in rows:
            if not isinstance(entry, dict):
                continue
            location = self._dict(entry.get("location"))
            if location.get("lng") is None or location.get("lat") is None:
                continue
            places.append(
                Place(
                    name=self._text(entry.get("title")),
                    address=self._text(entry.get("address")),
                    lng=self._as_float(location.get("lng")),
                    lat=self._as_float(location.get("lat")),
                    provider=self.name,
                    category=self._text(entry.get("category")) or None,
                    uid=self._text(entry.get("id")) or None,
                    raw=entry,
                )
            )
        return places

    # ------------------------------------------------------------------
    # Geocode
    # ------------------------------------------------------------------

    def geocode(self, address: str, city: Optional[str] = None) -> GeoResult:
        """Turn an address into coordinates in GCJ-02."""
        params: Dict[str, Any] = {
            "address": address,
            "key": self.key(),
        }
        if city:
            params["region"] = city
        body = self.http.get_json(
            BASE + "geocoder/v1/",
            params=params,
            referer=REFERER,
            provider=self.name,
        )
        return self.parse_geocode(body)

    def parse_geocode(self, body: Any) -> GeoResult:
        """Turn a geocoder/v1 reply into a geo result."""
        self._check_status(body)
        if not isinstance(body, dict):
            raise ProviderError("Tencent sent no data", ProviderStatus.ERROR)
        result = self._dict(body.get("result"))
        location = self._dict(result.get("location"))
        if location.get("lng") is None or location.get("lat") is None:
            raise ProviderError(
                "Tencent found no place for the address", ProviderStatus.ERROR
            )
        address = self._text(result.get("address")) or self._text(result.get("title"))
        return GeoResult(
            provider=self.name,
            address=address,
            lng=self._as_float(location.get("lng")),
            lat=self._as_float(location.get("lat")),
            level=self._text(result.get("level")) or None,
            raw=body,
        )

    # ------------------------------------------------------------------
    # Reverse geocode
    # ------------------------------------------------------------------

    def reverse_geocode(self, lng: float, lat: float) -> GeoResult:
        """Turn GCJ-02 coordinates into an address."""
        params = {
            "location": "{0},{1}".format(lat, lng),
            "get_poi": "1",
            "key": self.key(),
        }
        body = self.http.get_json(
            BASE + "geocoder/v1/",
            params=params,
            referer=REFERER,
            provider=self.name,
        )
        return self.parse_reverse(body)

    def parse_reverse(self, body: Any) -> GeoResult:
        """Turn a geocoder/v1 reply into a geo result."""
        self._check_status(body)
        if not isinstance(body, dict):
            raise ProviderError("Tencent sent no data", ProviderStatus.ERROR)
        result = self._dict(body.get("result"))
        location = self._dict(result.get("location"))
        if location.get("lng") is None or location.get("lat") is None:
            raise ProviderError(
                "Tencent found no address for the point", ProviderStatus.ERROR
            )

        address = self._text(result.get("address"))
        if not address:
            formatted = self._dict(result.get("formatted_addresses"))
            address = self._text(formatted.get("recommend"))

        return GeoResult(
            provider=self.name,
            address=address,
            lng=self._as_float(location.get("lng")),
            lat=self._as_float(location.get("lat")),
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
        if mode not in self.modes_for(self.active_channel()):
            raise self.mode_error(mode)
        params = {
            "from": "{0},{1}".format(origin[1], origin[0]),
            "to": "{0},{1}".format(destination[1], destination[0]),
            "key": self.key(),
        }
        body = self.http.get_json(
            BASE + "direction/v1/" + mode,
            params=params,
            referer=REFERER,
            provider=self.name,
        )
        return self.parse_route(body, origin, destination, mode)

    def parse_route(
        self,
        body: Any,
        origin: Coord,
        destination: Coord,
        mode: str = "driving",
    ) -> Route:
        """Turn a direction/v1 reply into a route."""
        self._check_status(body)
        if not isinstance(body, dict):
            raise ProviderError("Tencent sent no data", ProviderStatus.ERROR)
        result = self._dict(body.get("result"))
        routes = result.get("routes")
        if not isinstance(routes, list) or not routes:
            raise ProviderError("Tencent found no route", ProviderStatus.ERROR)
        first = self._dict(routes[0])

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
                        self._parse_polyline(step.get("polyline"), lat_first=True),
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
    # District
    # ------------------------------------------------------------------

    def district(self, keyword: str) -> List[Dict[str, Any]]:
        """Return the administrative districts of a keyword."""
        params = {
            "keyword": keyword,
            "key": self.key(),
        }
        body = self.http.get_json(
            BASE + "district/v1/search",
            params=params,
            referer=REFERER,
            provider=self.name,
        )
        self._check_status(body)
        result = self._dict(body.get("result"))
        districts = result.get("district")
        if not isinstance(districts, list):
            return []
        return [item for item in districts if isinstance(item, dict)]

    # ------------------------------------------------------------------
    # Place detail
    # ------------------------------------------------------------------

    def detail(self, uid: str) -> PlaceDetail:
        """Return all the fields of one place, found by its uid.

        The details come from the page of the place, which the provider
        renders on the server. The page needs no key, so the details work
        on both channels.
        """
        url = self._detail_url(uid)
        response = self.http.request_text(
            url,
            referer=REFERER,
            provider=self.name,
            headers={"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*"},
        )
        return self.parse_detail(response.text, uid)

    def parse_detail(self, page: str, uid: str) -> PlaceDetail:
        """Turn the page of a place into a place detail.

        The page holds the name, the address, the phone number, the
        opening hours, the rating, the average cost, the photos, the
        reviews, the places next to it and the description. It holds no
        number of reviews, no category, no announcement, no facilities
        and no transit information.
        """
        name = _element_text(page, "poiDetailTitle")
        nearby = _nearby_of(page)

        if _holds_no_place(page) or (not name and not nearby):
            raise ProviderError(
                "Tencent found no place for the uid {0}".format(one_line(uid)),
                ProviderStatus.NOT_FOUND,
            )
        if not name:
            raise ProviderError(
                "Tencent changed the page of the place, the fields cannot be read",
                ProviderStatus.PARSE_ERROR,
            )

        address = _element_text(page, "poiDetailAddrTxt", "span")
        phone = _phones_of(page)
        business_hours = _element_text(page, "poiDetailOpenTime")
        width = _rating_width_of(page)
        rating = round(width / _RATING_SCALE, 2) if width is not None else None
        avg_cost = _avg_cost_of(page)
        images = _images_of(page)
        hot_tags = _hot_tags_of(page)
        reviews = _reviews_of(page)
        description = _description_of(page)
        point = _point_of(nearby)

        if not any(
            [
                address,
                phone,
                business_hours,
                images,
                reviews,
                description,
                point,
            ]
        ) and rating is None:
            raise ProviderError(
                "Tencent changed the page of the place, the fields cannot be read",
                ProviderStatus.PARSE_ERROR,
            )

        if hot_tags:
            review_summary = _REVIEW_SIGN.join(hot_tags)
        else:
            texts = [sample["text"] for sample in reviews[:3] if sample["text"]]
            review_summary = _REVIEW_SIGN.join(texts) if texts else None

        detail = PlaceDetail(
            provider=self.name,
            name=name,
            uid=uid,
            address=address or None,
            phone=phone,
            lng=point[0] if point else None,
            lat=point[1] if point else None,
            coord_system=CoordSystem.GCJ02 if point else None,
            raw_lng=point[0] if point else None,
            raw_lat=point[1] if point else None,
            business_hours=business_hours or None,
            open_now=is_open_now(business_hours),
            rating=rating,
            avg_cost=avg_cost,
            images=images,
            review_summary=review_summary,
            review_samples=reviews,
            nearby=nearby,
            description=description,
            source_url=self._detail_url(uid),
            fetched_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            raw={
                "hot_tags": hot_tags,
                "rating_width": width,
            },
        )
        detail.missing_fields = missing_detail_fields(detail)
        return detail

    # ------------------------------------------------------------------
    # Small helpers
    # ------------------------------------------------------------------

    def _detail_url(self, uid: str) -> str:
        """Return the address of the page of one place."""
        return DETAIL_URL.format(quote(str(uid), safe=""))

    def _check_status(self, body: Any) -> None:
        """Raise an error when Tencent did not answer with data.

        Tencent uses status 0 for a good answer. Status 120 is a rate limit
        and is reported with the rate limit status.
        """
        if is_rate_limited(body):
            raise ProviderError(
                "Tencent answered: the rate limit was hit",
                ProviderStatus.RATE_LIMITED,
            )
        if not isinstance(body, dict):
            raise ProviderError("Tencent sent no data", ProviderStatus.ERROR)
        status = body.get("status")
        if status is None:
            return
        try:
            value = int(status)
        except (TypeError, ValueError):
            return
        if value != 0:
            # The message of the provider is in Chinese. The interface is
            # English only, so the message stays in the raw reply.
            raise ProviderError(
                "Tencent answered with an error", ProviderStatus.ERROR, raw=body
            )
