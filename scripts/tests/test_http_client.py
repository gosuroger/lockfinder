from datetime import datetime, timezone

import httpx
import pytest

from helpers import FakeClock, fast_settings, make_client
from lockfinder_rooms.config import USER_AGENT
from lockfinder_rooms.http_client import FetchError, parse_retry_after

URL = "https://lock.me/pl/poland/ranking-escape-room"


def sequence_handler(responses, calls):
    def handler(request):
        calls.append(request)
        item = responses[min(len(calls) - 1, len(responses) - 1)]
        if isinstance(item, Exception):
            raise item
        return item

    return handler


class TestRetryAfter:
    def test_seconds(self):
        assert parse_retry_after("120") == 120.0

    def test_http_date(self):
        now = datetime(2026, 12, 17, 10, 0, 0, tzinfo=timezone.utc)
        assert parse_retry_after("Thu, 17 Dec 2026 10:00:30 GMT", now=now) == 30.0

    def test_past_date_is_zero(self):
        now = datetime(2026, 12, 17, 10, 0, 0, tzinfo=timezone.utc)
        assert parse_retry_after("Thu, 17 Dec 2026 09:00:00 GMT", now=now) == 0.0

    @pytest.mark.parametrize("value", [None, "", "soon", "-5"])
    def test_invalid(self, value):
        assert parse_retry_after(value) is None


class TestPoliteHttpClient:
    def test_sends_user_agent_and_returns_response(self):
        calls = []
        client = make_client(sequence_handler([httpx.Response(200, text="ok")], calls))
        assert client.get(URL).text == "ok"
        assert calls[0].headers["User-Agent"] == USER_AGENT

    def test_waits_between_requests(self):
        clock = FakeClock()
        client = make_client(lambda r: httpx.Response(200, text="ok"), fast_settings(delay_seconds=1.5), clock)
        client.get(URL)
        client.get(URL)
        clock.now += 0.5
        client.get(URL)
        assert clock.sleeps == [1.5, 1.0]

    def test_429_respects_retry_after(self):
        calls, clock = [], FakeClock()
        responses = [httpx.Response(429, headers={"Retry-After": "30"}), httpx.Response(200, text="ok")]
        client = make_client(sequence_handler(responses, calls), clock=clock)
        assert client.get(URL).text == "ok"
        assert len(calls) == 2
        assert 30.0 in clock.sleeps

    def test_429_without_retry_after_uses_exponential_backoff(self):
        calls, clock = [], FakeClock()
        responses = [httpx.Response(429), httpx.Response(503), httpx.Response(200, text="ok")]
        client = make_client(sequence_handler(responses, calls), fast_settings(delay_seconds=0), clock)
        client.get(URL)
        assert clock.sleeps == [2.0, 4.0]

    def test_backoff_is_used_when_longer_than_retry_after(self):
        clock = FakeClock()
        responses = [httpx.Response(429, headers={"Retry-After": "1"}), httpx.Response(200)]
        client = make_client(sequence_handler(responses, []), fast_settings(delay_seconds=0), clock)
        client.get(URL)
        assert clock.sleeps == [2.0]

    def test_retry_after_above_limit_aborts(self):
        responses = [httpx.Response(429, headers={"Retry-After": "3600"})]
        client = make_client(sequence_handler(responses, []), fast_settings(max_retry_after_seconds=300))
        with pytest.raises(FetchError, match="Retry-After") as info:
            client.get(URL)
        assert info.value.status_code == 429

    def test_persistent_429_fails_after_limited_retries(self):
        calls = []
        client = make_client(sequence_handler([httpx.Response(429)], calls), fast_settings(max_retries=2))
        with pytest.raises(FetchError, match="after 3 attempts"):
            client.get(URL)
        assert len(calls) == 3

    def test_network_error_is_retried(self):
        calls = []
        responses = [httpx.ConnectError("boom"), httpx.ReadTimeout("slow"), httpx.Response(200, text="ok")]
        client = make_client(sequence_handler(responses, calls))
        assert client.get(URL).text == "ok"
        assert len(calls) == 3

    def test_network_error_exhausts_retries(self):
        calls = []
        client = make_client(sequence_handler([httpx.ConnectError("down")], calls), fast_settings(max_retries=1))
        with pytest.raises(FetchError, match="network error"):
            client.get(URL)
        assert len(calls) == 2

    @pytest.mark.parametrize("status", [400, 403, 404])
    def test_non_retryable_status_fails_immediately(self, status):
        calls = []
        client = make_client(sequence_handler([httpx.Response(status)], calls))
        with pytest.raises(FetchError) as info:
            client.get(URL)
        assert info.value.status_code == status
        assert len(calls) == 1

    def test_not_found_allowed(self):
        client = make_client(lambda r: httpx.Response(410))
        assert client.get(URL, allow_not_found=True) is None

    def test_unexpected_redirect_is_not_followed(self):
        calls = []
        redirect = httpx.Response(302, headers={"Location": "https://example.org/"})
        client = make_client(sequence_handler([redirect, httpx.Response(200)], calls))
        with pytest.raises(FetchError, match="302"):
            client.get(URL)
        assert len(calls) == 1
