"""
Berlin address search via OpenStreetMap's Nominatim service.

The restaurant data covers Berlin only, so searches are bounded to the city.
Nominatim's usage policy (https://operations.osmfoundation.org/policies/nominatim/)
asks for at most one request per second, an identifying User-Agent and
caching of results; all three are handled here. Results are
© OpenStreetMap contributors (ODbL), which the frontend credits.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from dataclasses import dataclass

import requests

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "FoodMood-demo/1.0"
# Berlin's bounds (as in pipeline/medallion.py): lat 52.33–52.68, lng 13.08–13.77.
BERLIN_LAT = (52.33, 52.68)
BERLIN_LNG = (13.08, 13.77)
# Nominatim's viewbox order: left, top, right, bottom.
VIEWBOX = f"{BERLIN_LNG[0]},{BERLIN_LAT[1]},{BERLIN_LNG[1]},{BERLIN_LAT[0]}"


class NotFound(Exception):
    """No matching place in Berlin."""


class GeocoderUnavailable(Exception):
    """Nominatim could not be reached or answered with an error."""


@dataclass(frozen=True)
class Place:
    name: str
    lat: float
    lng: float


def _short_name(display_name: str) -> str:
    """'Alexanderplatz, Mitte, Berlin, 10178, Deutschland' → 'Alexanderplatz, Mitte, Berlin';
    '12, Kastanienallee, Gleimviertel, …' → 'Kastanienallee 12, Gleimviertel, …'."""
    parts = [part.strip() for part in display_name.split(",")]
    if len(parts) > 1 and parts[0].replace(" ", "").isalnum() and parts[0][:1].isdigit():
        parts = [f"{parts[1]} {parts[0]}", *parts[2:]]  # house number after the street
    return ", ".join(parts[:3])


class Geocoder:
    def __init__(self, session=requests, min_interval: float = 1.0, cache_size: int = 256,
                 clock=time.monotonic, sleep=time.sleep):
        self._session = session
        self._min_interval = min_interval
        self._cache_size = cache_size
        self._cache: OrderedDict[str, Place | None] = OrderedDict()
        self._clock, self._sleep = clock, sleep
        self._lock = threading.Lock()
        self._last_request = float("-inf")

    def search(self, query: str) -> Place:
        key = " ".join(query.lower().split())
        if not key:
            raise ValueError("empty query")
        with self._lock:
            if key not in self._cache:
                self._cache[key] = self._lookup(key)
                if len(self._cache) > self._cache_size:
                    self._cache.popitem(last=False)
            self._cache.move_to_end(key)
            place = self._cache[key]
        if place is None:
            raise NotFound(query)
        return place

    def _lookup(self, query: str) -> Place | None:
        wait = self._last_request + self._min_interval - self._clock()
        if wait > 0:
            self._sleep(wait)
        self._last_request = self._clock()
        try:
            response = self._session.get(
                NOMINATIM_URL,
                params={"q": query, "format": "jsonv2", "limit": 1, "countrycodes": "de",
                        "viewbox": VIEWBOX, "bounded": 1},
                headers={"User-Agent": USER_AGENT, "Accept-Language": "en,de"},
                timeout=10,
            )
        except requests.RequestException as exc:
            raise GeocoderUnavailable(str(exc)) from exc
        if response.status_code != 200:
            raise GeocoderUnavailable(f"HTTP {response.status_code}")
        results = response.json()
        if not results:
            return None
        lat, lng = float(results[0]["lat"]), float(results[0]["lon"])
        if not (BERLIN_LAT[0] <= lat <= BERLIN_LAT[1] and BERLIN_LNG[0] <= lng <= BERLIN_LNG[1]):
            return None
        return Place(_short_name(results[0].get("display_name", query)), lat, lng)


geocoder = Geocoder()
