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
