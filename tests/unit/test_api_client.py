"""The frontend's API client and its cold-start handling (frontend/api_client.py)."""

import pytest
import requests

import api_client


class FakeResponse:
    def __init__(self, status_code=200, body=None, headers=None):
        self.status_code = status_code
        self._body = body or {}
        self.headers = headers or {}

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


class FakeTime:
    """A clock that only moves when the client sleeps."""

    def __init__(self):
        self.now = 0.0
        self.pauses = []

    def sleep(self, seconds):
        self.pauses.append(seconds)
        self.now += seconds

    def kwargs(self):
        return {"sleep": self.sleep, "clock": lambda: self.now}


@pytest.fixture
def fake_time():
    return FakeTime()


def test_returns_the_json_body():
    session = FakeSession(FakeResponse(body={"mood": "romantic", "results": []}))
    assert api_client.recommend("http://api", {}, session=session) == {
        "mood": "romantic", "results": []}
    assert session.calls == [("http://api/recommend", api_client.TIMEOUT_S)]


@pytest.mark.parametrize("first", [requests.Timeout("slow"), requests.ConnectionError("down"),
                                   FakeResponse(429), FakeResponse(502), FakeResponse(503),
                                   FakeResponse(504)])
def test_retries_while_the_backend_wakes_up(first, fake_time):
    retried = []
    session = FakeSession(first, FakeResponse(body={"ok": True}))
    assert api_client.recommend("http://api", {}, session=session, on_retry=retried.append,
                                **fake_time.kwargs()) == {"ok": True}
    assert retried == [1]
    assert fake_time.pauses == [2]


def test_keeps_trying_with_growing_pauses(fake_time):
    """A sleeping host can answer at once for a whole minute: one retry isn't enough."""
    session = FakeSession(*[FakeResponse(429)] * 8, FakeResponse(body={"ok": True}))
    assert api_client.recommend("http://api", {}, session=session,
                                **fake_time.kwargs()) == {"ok": True}
    assert fake_time.pauses == [2, 4, 8, 10, 10, 10, 10, 10]


def test_honours_a_capped_retry_after(fake_time):
    session = FakeSession(FakeResponse(429, headers={"Retry-After": "5"}),
                          FakeResponse(429, headers={"Retry-After": "600"}),
                          FakeResponse(body={}))
    api_client.recommend("http://api", {}, session=session, **fake_time.kwargs())
    assert fake_time.pauses == [5, api_client.MAX_RETRY_AFTER_S]


def test_gives_up_when_the_time_budget_is_used(fake_time, caplog):
    session = FakeSession(*[FakeResponse(429)] * 100)
    with pytest.raises(api_client.BackendUnavailable, match="HTTP 429"):
        api_client.recommend("http://api", {}, session=session, **fake_time.kwargs())
    assert 100 < fake_time.now < api_client.WAKE_BUDGET_S
    assert "failed: HTTP 429" in caplog.text  # the cause is logged


def test_a_later_attempt_only_gets_the_remaining_time(fake_time):
    session = FakeSession(FakeResponse(503), FakeResponse(body={}))
    api_client.recommend("http://api", {}, session=session, budget=30, **fake_time.kwargs())
    assert [timeout for _, timeout in session.calls] == [30, 28]


@pytest.mark.parametrize("status", [404, 422])
def test_client_errors_are_not_retried(status, fake_time):
    session = FakeSession(FakeResponse(status))
    with pytest.raises(requests.HTTPError):
        api_client.recommend("http://api", {}, session=session, **fake_time.kwargs())
    assert len(session.calls) == 1


def test_a_server_error_is_not_retried(fake_time):
    session = FakeSession(FakeResponse(500))
    with pytest.raises(api_client.BackendUnavailable, match="HTTP 500"):
        api_client.recommend("http://api", {}, session=session, **fake_time.kwargs())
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
    def test_gives_up_sooner_than_a_search(self, outcome, fake_time):
        with pytest.raises(api_client.BackendUnavailable):
            api_client.geocode("http://api", "Alexanderplatz",
                               session=FakeSession(*[outcome] * 100), **fake_time.kwargs())
        assert fake_time.now < api_client.GEOCODE_BUDGET_S


class TestRestaurant:
    def test_returns_the_details(self):
        detail = {"restaurant_name": "Cafe", "reviews": []}
        session = FakeSession(FakeResponse(body=detail))
        assert api_client.restaurant("http://api", "g1", session=session) == detail
        assert session.calls[0][0] == "http://api/restaurants/g1"

    def test_retries_while_waking_up(self, fake_time):
        session = FakeSession(FakeResponse(503), FakeResponse(body={"ok": True}))
        assert api_client.restaurant("http://api", "g1", session=session,
                                     **fake_time.kwargs()) == {"ok": True}

    def test_unknown_restaurant_raises(self):
        with pytest.raises(requests.HTTPError):
            api_client.restaurant("http://api", "nope", session=FakeSession(FakeResponse(404)))


class TestSample:
    def test_returns_the_excerpt(self, fake_time):
        excerpt = {"restaurants": [], "reviews": []}
        session = FakeSession(FakeResponse(429), FakeResponse(body=excerpt))
        assert api_client.sample("http://api", session=session, **fake_time.kwargs()) == excerpt
        assert session.calls[-1][0] == "http://api/sample"
