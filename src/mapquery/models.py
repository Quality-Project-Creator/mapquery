"""The common data model.

Every provider answer is turned into one of these small classes, so that
the results can be compared.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from .coords import CoordSystem

# A longitude and latitude pair. Longitude comes first.
Coord = Tuple[float, float]


class ProviderStatus(str, Enum):
    """The result of one provider call."""

    OK = "ok"
    RATE_LIMITED = "rate_limited"
    NOT_CONFIGURED = "not_configured"
    NOT_SUPPORTED = "not_supported"
    ERROR = "error"
    TIMEOUT = "timeout"
    BLOCKED = "blocked"
    NOT_FOUND = "not_found"
    PARSE_ERROR = "parse_error"

    def __str__(self) -> str:
        """Return the plain text name, such as "rate_limited"."""
        return self.value


class Channel(str, Enum):
    """The way a provider was called."""

    DIRECT = "direct"
    OFFICIAL = "official"

    def __str__(self) -> str:
        """Return the plain text name, such as "direct"."""
        return self.value


@dataclass
class Place:
    """One point of interest."""

    name: str
    address: str
    lng: float
    lat: float
    provider: str
    category: Optional[str] = None
    distance_m: Optional[float] = None
    uid: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass
class PlaceDetail:
    """One place with all the fields that the page of the provider holds.

    The page of a provider holds more than the data route does. It holds
    the phone number, the opening hours, the rating, the photos, the
    reviews, the facilities and the places next to it.

    The coordinates follow the rule of the tool: lng and lat are GCJ-02,
    in lng,lat order. The coordinates as the provider wrote them are kept
    in raw_lng and raw_lat, and coord_system names the system of them.
    """

    provider: str
    name: str
    uid: Optional[str] = None
    address: Optional[str] = None
    phone: List[str] = field(default_factory=list)
    lng: Optional[float] = None
    lat: Optional[float] = None
    coord_system: Optional[CoordSystem] = None
    raw_lng: Optional[float] = None
    raw_lat: Optional[float] = None
    category: Optional[str] = None
    category_tags: List[str] = field(default_factory=list)
    business_hours: Optional[str] = None
    open_now: Optional[bool] = None
    rating: Optional[float] = None
    rating_count: Optional[int] = None
    avg_cost: Optional[float] = None
    images: List[str] = field(default_factory=list)
    review_summary: Optional[str] = None
    review_samples: List[Dict[str, Any]] = field(default_factory=list)
    announcement: Optional[str] = None
    facilities: List[str] = field(default_factory=list)
    nearby: List[Dict[str, Any]] = field(default_factory=list)
    transit: Optional[Dict[str, Any]] = None
    description: Optional[str] = None
    missing_fields: List[str] = field(default_factory=list)
    source_url: Optional[str] = None
    fetched_at: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict)


# The fields that the page of a provider can hold. A field that the page
# does not hold is named in the missing fields of the place, so the user
# knows what the provider did not say.
DETAIL_FIELDS = (
    "address",
    "phone",
    "category",
    "rating",
    "rating_count",
    "avg_cost",
    "business_hours",
    "images",
    "review_summary",
    "announcement",
    "facilities",
    "nearby",
    "transit",
    "description",
)


def missing_detail_fields(detail: PlaceDetail) -> List[str]:
    """Return the fields of the list that the page did not hold.

    An empty value means that the page did not hold the field. A rating
    of zero is no rating, so it counts as missing too.
    """
    return [name for name in DETAIL_FIELDS if not getattr(detail, name, None)]


@dataclass
class Route:
    """One route between two places."""

    provider: str
    mode: str
    distance_m: float
    duration_s: float
    origin: Coord
    destination: Coord
    steps: List[Dict[str, Any]] = field(default_factory=list)
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass
class GeoResult:
    """One address and its coordinates."""

    provider: str
    address: str
    lng: float
    lat: float
    confidence: Optional[float] = None
    level: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ProviderResult:
    """The answer of one provider call.

    The status says what happened. The data holds the parsed answer.
    """

    provider: str
    status: ProviderStatus = ProviderStatus.OK
    channel: Channel = Channel.DIRECT
    data: Any = None
    error: Optional[str] = None
    elapsed_ms: int = 0
    attempts: int = 0
    quota: Optional[Dict[str, Any]] = None
    cached: bool = False

    @property
    def is_ok(self) -> bool:
        """Return True when the provider answered with data."""
        return self.status == ProviderStatus.OK


class ProviderError(Exception):
    """An error that a provider raised.

    The status says how the call failed, so the engine can map it. The
    message is always in English. The raw reply of the provider, which can
    hold a message in another language, is kept in the raw field.
    """

    def __init__(
        self,
        message: str,
        status: ProviderStatus = ProviderStatus.ERROR,
        raw: Any = None,
    ) -> None:
        """Store the message, the status and the raw reply of the provider."""
        super().__init__(message)
        self.message = message
        self.status = status
        self.raw = raw
