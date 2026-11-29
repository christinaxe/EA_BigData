"""Berlin address search (backend/geocode.py, GET /geocode), without network access."""

import pytest
import requests
from fastapi.testclient import TestClient

from backend import geocode
from backend.main import app

ALEX = {"lat": "52.5219", "lon": "13.4132",
        "display_name": "Alexanderplatz, Mitte, Berlin, 10178, Deutschland"}


class FakeResponse:
    def __init__(self, body, status_code=200):
        self._body, self.status_code = body, status_code

    def json(self):
        return self._body


class FakeSession:
    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def get(self, url, params, headers, timeout):
        self.calls.append(params)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def make_geocoder(*outcomes, clock=None, sleeps=None):
    session = FakeSession(*outcomes)
    geocoder = geocode.Geocoder(session=session, min_interval=0,
                                clock=clock or (lambda: 0.0),
                                sleep=(sleeps.append if sleeps is not None else lambda _: None))
    return geocoder, session


def test_finds_a_place_in_berlin():
    geocoder, session = make_geocoder(FakeResponse([ALEX]))
    assert geocoder.search("Alexanderplatz") == geocode.Place(
        "Alexanderplatz, Mitte, Berlin", 52.5219, 13.4132)
    params = session.calls[0]
    assert (params["viewbox"], params["bounded"], params["limit"]) == (geocode.VIEWBOX, 1, 1)


@pytest.mark.parametrize(("display_name", "short"), [
    ("Alexanderplatz, Mitte, Berlin, 10178, Deutschland", "Alexanderplatz, Mitte, Berlin"),
    ("12, Kastanienallee, Gleimviertel, Pankow, Berlin", "Kastanienallee 12, Gleimviertel, Pankow"),
    ("4C, Alexander-Puschkin-Platz, Treptow", "Alexander-Puschkin-Platz 4C, Treptow"),
])
def test_short_names(display_name, short):
    assert geocode._short_name(display_name) == short


def test_results_are_cached_by_normalised_query():
    geocoder, session = make_geocoder(FakeResponse([ALEX]))
    geocoder.search("Alexanderplatz")
    geocoder.search("  alexanderPLATZ ")
    assert len(session.calls) == 1


MUNICH = {"lat": "48.137", "lon": "11.575", "display_name": "Marienplatz, München"}


@pytest.mark.parametrize("body", [[], [MUNICH]])
def test_no_result_or_outside_berlin_is_not_found(body):
    geocoder, session = make_geocoder(FakeResponse(body))
    with pytest.raises(geocode.NotFound):
        geocoder.search("Marienplatz")
    with pytest.raises(geocode.NotFound):  # cached negative result, no second request
        geocoder.search("Marienplatz")
    assert len(session.calls) == 1


@pytest.mark.parametrize("outcome", [requests.ConnectionError("down"), FakeResponse([], 429)])
def test_upstream_failures_are_reported_and_not_cached(outcome):
    geocoder, session = make_geocoder(outcome, FakeResponse([ALEX]))
    with pytest.raises(geocode.GeocoderUnavailable):
        geocoder.search("Alexanderplatz")
    assert geocoder.search("Alexanderplatz").lat == 52.5219


def test_requests_are_spaced_one_second_apart():
    clock = iter([0.0, 0.0, 0.2, 1.0]).__next__
    sleeps = []
    session = FakeSession(FakeResponse([ALEX]), FakeResponse([ALEX]))
    geocoder = geocode.Geocoder(session=session, clock=clock, sleep=sleeps.append)
    geocoder.search("Alexanderplatz")
    geocoder.search("Kottbusser Tor")
    assert sleeps == [pytest.approx(0.8)]


def test_empty_query_is_rejected():
    geocoder, _ = make_geocoder()
    with pytest.raises(ValueError):
        geocoder.search("   ")


class TestEndpoint:
    @pytest.fixture
    def client(self, monkeypatch):
        def use(*outcomes):
            geocoder, _ = make_geocoder(*outcomes)
            monkeypatch.setattr(geocode, "geocoder", geocoder)
            return TestClient(app)
        return use

    def test_found(self, client):
        response = client(FakeResponse([ALEX])).get("/geocode", params={"q": "Alexanderplatz"})
        assert response.status_code == 200
        assert response.json() == {"name": "Alexanderplatz, Mitte, Berlin",
                                   "lat": 52.5219, "lng": 13.4132}

    def test_not_in_berlin(self, client):
        response = client(FakeResponse([])).get("/geocode", params={"q": "Marienplatz München"})
        assert response.status_code == 404
        assert "in Berlin" in response.json()["detail"]

    def test_upstream_down(self, client):
        response = client(requests.Timeout()).get("/geocode", params={"q": "Alexanderplatz"})
        assert response.status_code == 503

    @pytest.mark.parametrize("q", ["", "x"])
    def test_too_short_query(self, client, q):
        assert client().get("/geocode", params={"q": q}).status_code == 422
