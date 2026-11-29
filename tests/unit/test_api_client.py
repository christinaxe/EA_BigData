"""The frontend's API client and its cold-start handling (frontend/api_client.py)."""

import pytest
import requests

import api_client


class FakeResponse:
    def __init__(self, status_code=200, body=None):
        self.status_code = status_code
        self._body = body or {}

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


class FakeSession:
    """Returns (or raises) the given outcomes in order; records the calls."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def post(self, url, json, timeout):
        return self._next(url, timeout)

    def get(self, url, params, timeout):
        return self._next(url, timeout)

    def _next(self, url, timeout):
        self.calls.append((url, timeout))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def test_returns_the_json_body():
    session = FakeSession(FakeResponse(body={"mood": "romantic", "results": []}))
    assert api_client.recommend("http://api", {}, session=session) == {
        "mood": "romantic", "results": []}
    assert session.calls == [("http://api/recommend", api_client.TIMEOUT_S)]


@pytest.mark.parametrize("first", [requests.Timeout("slow"), requests.ConnectionError("down"),
                                   FakeResponse(503)])
def test_retries_once_while_the_backend_wakes_up(first):
    retried = []
    session = FakeSession(first, FakeResponse(body={"ok": True}))
    assert api_client.recommend("http://api", {}, session=session,
                                on_retry=retried.append) == {"ok": True}
    assert retried == [1]


def test_gives_up_after_the_retries():
    session = FakeSession(requests.Timeout("slow"), FakeResponse(502))
    with pytest.raises(api_client.BackendUnavailable, match="HTTP 502"):
        api_client.recommend("http://api", {}, session=session)
    assert len(session.calls) == 2


def test_client_errors_are_not_retried():
    session = FakeSession(FakeResponse(422))
    with pytest.raises(requests.HTTPError):
        api_client.recommend("http://api", {}, session=session)
    assert len(session.calls) == 1


class TestGeocode:
    def test_returns_the_place(self):
        place = {"name": "Alexanderplatz, Mitte", "lat": 52.52, "lng": 13.41}
        session = FakeSession(FakeResponse(body=place))
        assert api_client.geocode("http://api", "Alexanderplatz", session=session) == place
        assert session.calls[0][0] == "http://api/geocode"

    @pytest.mark.parametrize("status", [404, 422])
    def test_not_found(self, status):
        with pytest.raises(api_client.LocationNotFound):
            api_client.geocode("http://api", "Munich", session=FakeSession(FakeResponse(status)))

    @pytest.mark.parametrize("outcome", [FakeResponse(503), requests.Timeout("slow")])
    def test_unavailable(self, outcome):
        with pytest.raises(api_client.BackendUnavailable):
            api_client.geocode("http://api", "Alexanderplatz", session=FakeSession(outcome))


class TestRestaurant:
    def test_returns_the_details(self):
        detail = {"restaurant_name": "Cafe", "reviews": []}
        session = FakeSession(FakeResponse(body=detail))
        assert api_client.restaurant("http://api", "g1", session=session) == detail
        assert session.calls[0][0] == "http://api/restaurants/g1"

    def test_retries_while_waking_up(self):
        session = FakeSession(FakeResponse(503), FakeResponse(body={"ok": True}))
        assert api_client.restaurant("http://api", "g1", session=session) == {"ok": True}

    def test_unknown_restaurant_raises(self):
        with pytest.raises(requests.HTTPError):
            api_client.restaurant("http://api", "nope", session=FakeSession(FakeResponse(404)))
