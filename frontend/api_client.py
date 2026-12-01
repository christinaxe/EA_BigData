"""
HTTP client for the FoodMood API, used by the Streamlit app.

Handles the hosted demo's cold starts: the free API host sleeps when idle and
takes up to about a minute to wake. While it does, requests can time out, fail
to connect or be answered at once with 429, 502, 503 or 504. Those are retried
with growing pauses until a time budget is used up, then BackendUnavailable is
raised. Every failed attempt is logged, so the cause shows in the host's logs.
"""

import logging
import time
from collections.abc import Callable

import requests

TIMEOUT_S = 90            # one attempt
WAKE_BUDGET_S = 150       # all attempts together
GEOCODE_BUDGET_S = 60     # shorter: the address search itself may be what's down
PAUSES_S = (2, 4, 8, 10)  # between attempts; the last one repeats
MAX_RETRY_AFTER_S = 15
WAKING_STATUSES = {429, 502, 503, 504}

logger = logging.getLogger(__name__)


class BackendUnavailable(Exception):
    """The API could not be reached or answered with a server error."""


class LocationNotFound(Exception):
    """The address search found no place in Berlin."""


def _retry_after(response) -> int | None:
    """The Retry-After header in seconds (capped), if the response has a usable one."""
    value = str(getattr(response, "headers", {}).get("Retry-After", ""))
    return min(int(value), MAX_RETRY_AFTER_S) if value.isdigit() else None


def _request(send: Callable, url: str, *, budget: float = WAKE_BUDGET_S,
             timeout: float = TIMEOUT_S, on_retry: Callable[[int], None] | None = None,
             sleep: Callable[[float], None] = time.sleep,
             clock: Callable[[], float] = time.monotonic, **kwargs):
    """send(url, ...) until the API is awake. Returns the first response that isn't a
    "still waking" one; client errors (4xx) are returned for the caller to handle."""
    started = clock()
    attempt = 0
    while True:
        remaining = budget - (clock() - started)
        cause, retry_after = None, None
        try:
            response = send(url, timeout=min(timeout, max(remaining, 1)), **kwargs)
        except requests.RequestException as exc:  # connection refused, timeout, …
            cause, problem = exc, f"{type(exc).__name__}: {exc}"
        else:
            if response.status_code not in WAKING_STATUSES:
                if response.status_code >= 500:  # a real server error, not a cold start
                    logger.warning("%s answered HTTP %d", url, response.status_code)
                    raise BackendUnavailable(f"HTTP {response.status_code}")
                return response
            problem, retry_after = f"HTTP {response.status_code}", _retry_after(response)
        pause = retry_after or PAUSES_S[min(attempt, len(PAUSES_S) - 1)]
        attempt += 1
        logger.warning("%s attempt %d failed: %s", url, attempt, problem)
        if clock() - started + pause >= budget:
            raise BackendUnavailable(problem) from cause
        if on_retry:
            on_retry(attempt)
        sleep(pause)


def recommend(api_url: str, payload: dict, *, session=requests, **retry) -> dict:
    """POST /recommend and return the decoded JSON response."""
    response = _request(session.post, f"{api_url}/recommend", json=payload, **retry)
    response.raise_for_status()  # 4xx: a bug in the request
    return response.json()


def geocode(api_url: str, query: str, *, session=requests, **retry) -> dict:
    """GET /geocode: {"name", "lat", "lng"} for an address or place in Berlin."""
    retry.setdefault("budget", GEOCODE_BUDGET_S)
    response = _request(session.get, f"{api_url}/geocode", params={"q": query}, **retry)
    if response.status_code in (404, 422):  # nothing in Berlin, or a too-short query
        raise LocationNotFound(query)
    response.raise_for_status()
    return response.json()


def restaurant(api_url: str, restaurant_link: str, *, session=requests, **retry) -> dict:
    """GET /restaurants/{id}: details and synthetic reviews of one restaurant."""
    response = _request(session.get, f"{api_url}/restaurants/{restaurant_link}", params=None,
                        **retry)
    response.raise_for_status()
    return response.json()


def sample(api_url: str, *, session=requests, **retry) -> dict:
    """GET /sample: the first restaurants and synthetic reviews in the database."""
    response = _request(session.get, f"{api_url}/sample", params=None, **retry)
    response.raise_for_status()
    return response.json()
