"""
HTTP client for the FoodMood API, used by the Streamlit app.

Handles the hosted demo's cold starts: the free API host sleeps when idle and
takes up to about a minute to wake, so requests get a long timeout and one
retry before giving up with BackendUnavailable.
"""

from collections.abc import Callable

import requests

TIMEOUT_S = 90
RETRIES = 1


class BackendUnavailable(Exception):
    """The API could not be reached or answered with an error."""


class LocationNotFound(Exception):
    """The address search found no place in Berlin."""


def recommend(api_url: str, payload: dict, *, timeout: float = TIMEOUT_S,
              retries: int = RETRIES, on_retry: Callable[[int], None] | None = None,
              session=requests) -> dict:
    """POST /recommend and return the decoded JSON response."""
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        if attempt and on_retry:
            on_retry(attempt)
        try:
            response = session.post(f"{api_url}/recommend", json=payload, timeout=timeout)
        except requests.RequestException as exc:  # connection refused, timeout, …
            last_error = exc
            continue
        if response.status_code >= 500:  # e.g. 502/503 while the host is waking up
            last_error = BackendUnavailable(f"HTTP {response.status_code}")
            continue
        response.raise_for_status()  # 4xx: a bug in the request, don't retry
        return response.json()
    raise BackendUnavailable(str(last_error)) from last_error


def geocode(api_url: str, query: str, *, timeout: float = TIMEOUT_S, session=requests) -> dict:
    """GET /geocode: {"name", "lat", "lng"} for an address or place in Berlin."""
    try:
        response = session.get(f"{api_url}/geocode", params={"q": query}, timeout=timeout)
    except requests.RequestException as exc:
        raise BackendUnavailable(str(exc)) from exc
    if response.status_code in (404, 422):  # nothing in Berlin, or a too-short query
        raise LocationNotFound(query)
    if response.status_code >= 500:
        raise BackendUnavailable(f"HTTP {response.status_code}")
    response.raise_for_status()
    return response.json()


def restaurant(api_url: str, restaurant_link: str, *, timeout: float = TIMEOUT_S,
               retries: int = RETRIES, session=requests) -> dict:
    """GET /restaurants/{id}: details and synthetic reviews of one restaurant."""
    last_error: Exception | None = None
    for _ in range(retries + 1):
        try:
            response = session.get(f"{api_url}/restaurants/{restaurant_link}", params=None,
                                   timeout=timeout)
        except requests.RequestException as exc:
            last_error = exc
            continue
        if response.status_code >= 500:
            last_error = BackendUnavailable(f"HTTP {response.status_code}")
            continue
        response.raise_for_status()
        return response.json()
    raise BackendUnavailable(str(last_error)) from last_error
