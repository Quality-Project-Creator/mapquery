"""The base class of every provider.

Later stages add one file per provider. Each file fills in the methods
below and keeps the same result shape.
"""

from typing import List, Optional

from ..models import Channel, Coord, ProviderResult


class Provider:
    """The interface that every provider follows."""

    # The short name, such as "baidu".
    name: str = ""

    # The name to show to the user, such as "Baidu Maps".
    display_name: str = ""

    def channels(self) -> List[Channel]:
        """Return the channels this provider can use."""
        return [Channel.DIRECT]

    def search_places(self, query: str, city: Optional[str] = None) -> ProviderResult:
        """Search for places. The later stages implement this."""
        raise NotImplementedError

    def geocode(self, address: str, city: Optional[str] = None) -> ProviderResult:
        """Turn an address into coordinates. The later stages implement this."""
        raise NotImplementedError

    def reverse_geocode(self, lng: float, lat: float) -> ProviderResult:
        """Turn coordinates into an address. The later stages implement this."""
        raise NotImplementedError

    def route(self, origin: Coord, destination: Coord, mode: str = "driving") -> ProviderResult:
        """Find a route between two points. The later stages implement this."""
        raise NotImplementedError
