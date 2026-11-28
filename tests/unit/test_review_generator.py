"""LLM calls under free-tier limits (pipeline/review_generator.py), with fake clients."""

import pytest

import review_generator as rg


class ApiError(Exception):
    def __init__(self, code: int, message: str = ""):
        super().__init__(f"{code} {message}")
        self.code = code


@pytest.fixture
def sleeps(monkeypatch) -> list[float]:
    """Record time.sleep calls instead of sleeping."""
    calls: list[float] = []
    monkeypatch.setattr(rg.time, "sleep", calls.append)
    return calls


@pytest.fixture
def no_throttle() -> rg.Throttle:
    return rg.Throttle(rpm=0)


def fake_generate(monkeypatch, outcomes: list):
    """Make _generate_gemini return/raise the given outcomes in order."""
    remaining = list(outcomes)
    calls = []

    def generate(client, model, prompt, json_mode=False):
        calls.append(json_mode)
        outcome = remaining.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(rg, "_generate_gemini", generate)
    return calls


class TestParseBatchResponse:
    def test_plain_json(self):
        text = '[{"id": 1, "review": "Good."}, {"id": 2, "review": "Bad."}]'
        assert rg.parse_batch_response(text, 2) == {1: "Good.", 2: "Bad."}

    def test_code_fences_string_ids_and_whitespace(self):
        text = '```json\n[{"id": "1", "review": "  Nice  "}]\n```'
        assert rg.parse_batch_response(text, 1) == {1: "Nice"}

    def test_drops_out_of_range_empty_and_malformed_entries(self):
        text = ('[{"id": 0, "review": "x"}, {"id": 4, "review": "x"}, {"id": 2, "review": ""},'
                ' {"id": "a", "review": "x"}, "junk", {"id": 3, "review": "Kept"}]')
        assert rg.parse_batch_response(text, 3) == {3: "Kept"}

    @pytest.mark.parametrize("text", ["", "no json here", "[not json]", '{"id": 1}'])
    def test_unparseable_answers_give_nothing(self, text):
        assert rg.parse_batch_response(text, 3) == {}


def test_retry_delay_uses_server_hint_plus_margin():
    assert rg._retry_delay(ApiError(429, "{'retryDelay': '40s'}"), default=5) == 41
    assert rg._retry_delay(ApiError(429, "no hint"), default=5) == 5


def test_status_code_from_code_or_status_code():
    err = Exception()
    err.status_code = 503
    assert rg._status_code(ApiError(429)) == 429
    assert rg._status_code(err) == 503
    assert rg._status_code(ValueError()) is None


def test_throttle_spaces_calls(monkeypatch, sleeps):
    clock = iter([100.0, 100.0, 100.5, 106.0])
    monkeypatch.setattr(rg.time, "monotonic", lambda: next(clock))
    throttle = rg.Throttle(rpm=10)  # 6 s apart
    throttle.wait()  # first call never waits
    throttle.wait()  # 0.5 s after the first → waits the remaining 5.5 s
    assert sleeps == [pytest.approx(5.5)]


class TestCallLlm:
    def test_returns_text_on_success(self, monkeypatch, sleeps, no_throttle):
        calls = fake_generate(monkeypatch, ["review"])
        assert rg.call_llm(None, "gemini", "m", "p", no_throttle, json_mode=True) == "review"
        assert calls == [True]

    def test_retries_transient_errors_then_succeeds(self, monkeypatch, sleeps, no_throttle):
        fake_generate(monkeypatch, [ApiError(503), ApiError(429, "'retryDelay': '7s'"), "ok"])
        assert rg.call_llm(None, "gemini", "m", "p", no_throttle) == "ok"
        assert sleeps == [5.0, 8.0]  # backoff, then the server's retryDelay + 1

    def test_daily_quota_raises(self, monkeypatch, sleeps, no_throttle):
        fake_generate(monkeypatch, [ApiError(429, "GenerateRequestsPerDayPerProjectPerModel")])
        with pytest.raises(rg.QuotaExhausted):
            rg.call_llm(None, "gemini", "m", "p", no_throttle)
        assert sleeps == []

    def test_client_errors_give_up_immediately(self, monkeypatch, sleeps, no_throttle):
        calls = fake_generate(monkeypatch, [ApiError(400, "bad request")])
        assert rg.call_llm(None, "gemini", "m", "p", no_throttle) is None
        assert len(calls) == 1

    def test_gives_up_after_max_attempts(self, monkeypatch, sleeps, no_throttle):
        calls = fake_generate(monkeypatch, [ApiError(503)] * rg._MAX_ATTEMPTS)
        assert rg.call_llm(None, "gemini", "m", "p", no_throttle) is None
        assert len(calls) == rg._MAX_ATTEMPTS
