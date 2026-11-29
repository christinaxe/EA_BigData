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
