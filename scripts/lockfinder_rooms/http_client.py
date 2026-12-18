from __future__ import annotations

import email.utils
import logging
import random
import time
from collections.abc import Callable
from datetime import datetime, timezone

import httpx

from .config import USER_AGENT, ScrapeSettings

log = logging.getLogger(__name__)

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class FetchError(RuntimeError):
    """Raised when a resource could not be fetched after all allowed attempts."""

    def __init__(self, url: str, message: str, status_code: int | None = None) -> None:
        super().__init__(f"{message} ({url})")
        self.url = url
        self.status_code = status_code


def parse_retry_after(value: str | None, now: datetime | None = None) -> float | None:
    """Return the Retry-After delay in seconds (delta-seconds or HTTP-date), or None."""
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    if value.isdigit():
        return float(value)
    try:
        moment = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    current = now or datetime.now(timezone.utc)
    return max(0.0, (moment - current).total_seconds())


class PoliteHttpClient:
    """Sequential HTTP client with a fixed pause between requests and bounded retries."""

    def __init__(
        self,
        settings: ScrapeSettings,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        jitter: Callable[[], float] = random.random,
    ) -> None:
        self._settings = settings
        self._sleep = sleep
        self._clock = clock
        self._jitter = jitter
        self._last_request_at: float | None = None
        self.requests_made = 0
        self._client = httpx.Client(
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "pl-PL,pl;q=0.9",
            },
            timeout=httpx.Timeout(settings.timeout_seconds, connect=min(10.0, settings.timeout_seconds)),
            follow_redirects=False,
            transport=transport,
        )

    def __enter__(self) -> "PoliteHttpClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def _respect_delay(self) -> None:
        if self._last_request_at is None:
            return
        elapsed = self._clock() - self._last_request_at
        remaining = self._settings.delay_seconds - elapsed
        if remaining > 0:
            self._sleep(remaining)

    def _backoff(self, attempt: int) -> float:
        base = self._settings.backoff_base_seconds * (2**attempt)
        return min(self._settings.backoff_max_seconds, base * (1 + 0.25 * self._jitter()))

    def get(self, url: str, *, allow_not_found: bool = False) -> httpx.Response | None:
        """GET with retries. Returns None for 404/410 when allow_not_found is set."""
        attempts = self._settings.max_retries + 1
        for attempt in range(attempts):
            self._respect_delay()
            self._last_request_at = self._clock()
            self.requests_made += 1
            is_last = attempt == attempts - 1
            try:
                response = self._client.get(url)
            except httpx.TransportError as exc:
                if is_last:
                    raise FetchError(url, f"network error: {exc.__class__.__name__}: {exc}") from exc
                wait = self._backoff(attempt)
                log.warning("Błąd sieci (%s), ponowienie za %.1f s: %s", exc.__class__.__name__, wait, url)
                self._sleep(wait)
                continue

            status = response.status_code
            if status == 200:
                return response
            if allow_not_found and status in (404, 410):
                return None
            if status not in RETRYABLE_STATUS:
                raise FetchError(url, f"HTTP {status}", status)
            if is_last:
                raise FetchError(url, f"HTTP {status} after {attempts} attempts", status)

            wait = self._backoff(attempt)
            retry_after = parse_retry_after(response.headers.get("Retry-After"))
            if retry_after is not None:
                if retry_after > self._settings.max_retry_after_seconds:
                    raise FetchError(url, f"HTTP {status}, Retry-After {retry_after:.0f}s exceeds limit", status)
                wait = max(wait, retry_after)
            log.warning("HTTP %s, ponowienie za %.1f s: %s", status, wait, url)
            self._sleep(wait)
        raise AssertionError("unreachable")
