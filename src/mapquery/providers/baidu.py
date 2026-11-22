"""The Baidu Maps provider.

Two channels:

- direct: the front-end route of map.baidu.com. It needs no key.
- official: the documented WebService API. It uses the key in BAIDU_MAP_AK.

Baidu works in BD-09. The web API does not return a plain latitude and
longitude for a POI. It returns BD09MC, Baidu Mercator metres, so the
Mercator conversion is done here.

Every coordinate that leaves this module is GCJ-02 in (lng, lat) order.
"""

from typing import Any, Dict, List, Optional, Set, Tuple

from ..coords import bd09_to_gcj02, gcj02_to_bd09
from ..http import is_rate_limited
from ..mercator import mc_to_ll
from ..models import Channel, Coord, GeoResult, Place, ProviderError, ProviderStatus, Route
from .base import ALL_CHINA, Provider

# The base address of both channels. The direct channel uses the root and
# the official channel uses a path such as place/v2/search.
BASE = "https://api.map.baidu.com/"

# The site the direct channel pretends to come from.
REFERER = "https://map.baidu.com/"

# The features of the direct channel. The driving route is not one of them,
# because the qt=nav route answers with result.error = -2.
DIRECT_FEATURES = frozenset({"search", "geocode", "reverse"})

# The features of the official channel.
OFFICIAL_FEATURES = frozenset({"search", "geocode", "reverse", "route"})


class BaiduProvider(Provider):
    """Baidu Maps, in BD-09 and Baidu Mercator."""

    name = "baidu"
    display_name = "Baidu Maps"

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
            # The near filter needs the qt=nb route. It answers without a
            # POI list, so the filter cannot be done on the direct channel.
            raise self.not_supported("search with a near filter")
        return self._search_direct(keyword, city, limit)

    def _search_direct(self, keyword: str, city: Optional[str], limit: int) -> List[Place]:
        """Search with the front-end route."""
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
        """Search with the documented WebService API."""
        params: Dict[str, Any] = {
            "query": keyword,
            "region": city or ALL_CHINA,
            "scope": "2",
            "output": "json",
            "page_size": str(max(1, min(int(limit), 20))),
            "page_num": "1",
            "ak": self.config.baidu_ak,
        }
        if near is not None:
            bd_lng, bd_lat = gcj02_to_bd09(near[0], near[1])
            params["location"] = "{0},{1}".format(bd_lat, bd_lng)
            params["radius"] = str(int(radius if radius else 1000))
        body = self.http.get_json(
            BASE + "place/v2/search",
            params=params,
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
        """Turn a place/v2/search reply into a list of places."""
        if not isinstance(body, dict):
            return []
        result = self._dict(body.get("result"))
        items = result.get("items")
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
            return self._geocode_official(address, city)
        return self._geocode_direct(address, city)

    def _geocode_direct(self, address: str, city: Optional[str]) -> GeoResult:
        """Geocode with the front-end route."""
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

    def _geocode_official(self, address: str, city: Optional[str]) -> GeoResult:
        """Geocode with the documented WebService API."""
        params = {
            "address": address,
            "city": city or ALL_CHINA,
            "output": "json",
            "ak": self.config.baidu_ak,
        }
        body = self.http.get_json(
            BASE + "geocoding/v3/",
            params=params,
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
            return self._reverse_official(lng, lat)
        return self._reverse_direct(lng, lat)

    def _reverse_direct(self, lng: float, lat: float) -> GeoResult:
        """Reverse geocode with the front-end route.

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

    def _reverse_official(self, lng: float, lat: float) -> GeoResult:
        """Reverse geocode with the documented WebService API."""
        bd_lng, bd_lat = gcj02_to_bd09(lng, lat)
        params = {
            "location": "{0},{1}".format(bd_lat, bd_lng),
            "output": "json",
            "ak": self.config.baidu_ak,
        }
        body = self.http.get_json(
            BASE + "reverse_geocoding/v3/",
            params=params,
            provider=self.name,
        )
        self._check_official(body)
        return self.parse_official_geocode(body)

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
            raise self.not_supported("route by " + mode)
        bd_origin = gcj02_to_bd09(origin[0], origin[1])
        bd_destination = gcj02_to_bd09(destination[0], destination[1])
        params = {
            "origin": "{0},{1}".format(bd_origin[1], bd_origin[0]),
            "destination": "{0},{1}".format(bd_destination[1], bd_destination[0]),
            "output": "json",
            "ak": self.config.baidu_ak,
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

    def _check_official(self, body: Any) -> None:
        """Raise an error when the official API did not answer with data."""
        self._check_rate_limit(body)
        if not isinstance(body, dict):
            raise ProviderError("Baidu sent no data", ProviderStatus.ERROR)
        status = body.get("status")
        if status is not None and int(status) != 0:
            message = self._text(body.get("message")) or "the request failed"
            raise ProviderError("Baidu answered: " + message, ProviderStatus.ERROR)

    def _check_rate_limit(self, body: Any) -> None:
        """Raise a rate limit error when the body says the rate is too high."""
        if is_rate_limited(body):
            raise ProviderError(
                "Baidu answered: the rate limit was hit",
                ProviderStatus.RATE_LIMITED,
            )
