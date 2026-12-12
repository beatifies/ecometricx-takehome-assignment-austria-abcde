"""HTTP client for the external utility API."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import random
import time
from typing import Callable

import httpx

from app.config import (
    BACKOFF_BASE,
    BACKOFF_CAP,
    HTTP_CONNECT_TIMEOUT,
    HTTP_READ_TIMEOUT,
    MAX_ATTEMPTS,
)


@dataclass(frozen=True)
class Customer:
    id: int
    meter_id: str
    city: str


@dataclass(frozen=True)
class Read:
    interval_start: datetime
    kwh: Decimal
    revision: int


@dataclass(frozen=True)
class Reads:
    attempts: int
    reads: list[Read]


class FetchError(Exception):
    def __init__(self, message: str, attempts: int):
        self.message = message
        self.attempts = attempts
        super().__init__(message)


class NotFoundError(FetchError):
    """A non-retryable upstream HTTP 404."""

    def __init__(self, message: str, attempts: int):
        super().__init__(f"{message} (not retried)", attempts)


class UtilityApiClient:
    def __init__(
        self,
        base_url: str,
        *,
        client: httpx.Client | None = None,
        max_attempts: int = MAX_ATTEMPTS,
        backoff_base: float = BACKOFF_BASE,
        backoff_cap: float = BACKOFF_CAP,
        connect_timeout: float = HTTP_CONNECT_TIMEOUT,
        read_timeout: float = HTTP_READ_TIMEOUT,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if backoff_base < 0 or backoff_cap < 0:
            raise ValueError("backoff values cannot be negative")

        self.base_url = base_url.rstrip("/")
        self.timeout = httpx.Timeout(
            read_timeout,
            connect=connect_timeout,
        )
        self.max_attempts = max_attempts
        self.backoff_base = backoff_base
        self.backoff_cap = backoff_cap
        self.sleep = sleep
        self._owns_client = client is None
        self.client = client or httpx.Client()

    def __enter__(self) -> UtilityApiClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    @staticmethod
    def _response_detail(response: httpx.Response) -> str:
        try:
            body = response.json()
        except ValueError:
            body = None
        if isinstance(body, dict) and isinstance(body.get("detail"), str):
            return body["detail"]
        return response.text or response.reason_phrase

    def _get(
        self, path: str, *, params: dict[str, str] | None = None
    ) -> tuple[httpx.Response, int]:
        last_error = "request failed"
        url = f"{self.base_url}/{path.lstrip('/')}"

        for attempt in range(1, self.max_attempts + 1):
            try:
                response = self.client.get(url, params=params, timeout=self.timeout)
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_error = f"{type(exc).__name__}: {exc}"
            else:
                if response.status_code == 404:
                    raise NotFoundError(
                        f"HTTP 404: {self._response_detail(response)}", attempt
                    )
                if 500 <= response.status_code <= 599:
                    last_error = (
                        f"HTTP {response.status_code}: "
                        f"{self._response_detail(response)}"
                    )
                elif response.is_error:
                    raise FetchError(
                        f"HTTP {response.status_code}: "
                        f"{self._response_detail(response)}",
                        attempt,
                    )
                else:
                    return response, attempt

            if attempt < self.max_attempts:
                delay_ceiling = min(
                    self.backoff_cap,
                    self.backoff_base * (2 ** (attempt - 1)),
                )
                self.sleep(random.uniform(0, delay_ceiling))

        raise FetchError(
            f"{last_error} after {self.max_attempts} attempts",
            self.max_attempts,
        )

    @staticmethod
    def _json(response: httpx.Response, attempts: int) -> object:
        try:
            return response.json()
        except ValueError as exc:
            raise FetchError("Upstream response was not valid JSON", attempts) from exc

    def get_customers(self) -> list[Customer]:
        response, attempts = self._get("/customers")
        payload = self._json(response, attempts)
        if not isinstance(payload, list):
            raise FetchError("Customer response must be a JSON array", attempts)

        customers = []
        for item in payload:
            if not isinstance(item, dict):
                raise FetchError("Customer response contains an invalid customer", attempts)
            customer_id = item.get("id")
            meter_id = item.get("meter_id")
            city = item.get("city")
            if (
                isinstance(customer_id, bool)
                or not isinstance(customer_id, int)
                or not isinstance(meter_id, str)
                or not isinstance(city, str)
            ):
                raise FetchError("Customer response contains an invalid customer", attempts)
            customers.append(Customer(customer_id, meter_id, city))
        return customers

    def get_reads(self, customer_id: int, date: date) -> Reads:
        response, attempts = self._get(
            f"/customers/{customer_id}/reads",
            params={"date": date.isoformat()},
        )
        payload = self._json(response, attempts)
        if not isinstance(payload, dict) or not isinstance(payload.get("reads"), list):
            raise FetchError("Readings response has an invalid shape", attempts)

        reads = []
        for item in payload["reads"]:
            if not isinstance(item, dict):
                raise FetchError("Readings response contains an invalid reading", attempts)
            timestamp = item.get("interval_start")
            kwh_value = item.get("kwh")
            revision = item.get("revision")
            if (
                not isinstance(timestamp, str)
                or isinstance(revision, bool)
                or not isinstance(revision, int)
                or revision < 1
            ):
                raise FetchError("Readings response contains an invalid reading", attempts)

            try:
                interval_start = datetime.fromisoformat(
                    timestamp.replace("Z", "+00:00")
                )
                if interval_start.tzinfo is None:
                    raise ValueError("timestamp has no timezone")
                kwh = Decimal(str(kwh_value))
                if not kwh.is_finite():
                    raise InvalidOperation("kWh must be finite")
            except (InvalidOperation, TypeError, ValueError) as exc:
                raise FetchError(
                    "Readings response contains an invalid reading", attempts
                ) from exc

            reads.append(
                Read(
                    interval_start=interval_start.astimezone(timezone.utc),
                    kwh=kwh,
                    revision=revision,
                )
            )

        return Reads(attempts=attempts, reads=reads)
