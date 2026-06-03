import logging
import os

import httpx

from app.circuit_breaker import CircuitBreaker
from app import metrics

logger = logging.getLogger(__name__)

ACCOUNT_SERVICE_URL = os.environ.get("ACCOUNT_SERVICE_URL", "http://localhost:8001")
REQUEST_TIMEOUT_SEC = float(os.environ.get("ACCOUNT_SERVICE_TIMEOUT", "2.0"))

circuit_breaker = CircuitBreaker(failure_threshold=3, recovery_timeout_sec=5.0)


class AccountServiceUnavailable(Exception):
    """Raised when account service cannot be reached or circuit is open."""

    def __init__(self, message: str, circuit_open: bool = False):
        super().__init__(message)
        self.circuit_open = circuit_open


def apply_transaction(
    account_id: str,
    payload: dict,
    trace_id: str,
) -> dict:
    if not circuit_breaker.is_call_permitted():
        metrics.record_circuit_open()
        raise AccountServiceUnavailable(
            "Account service circuit breaker is open",
            circuit_open=True,
        )

    url = f"{ACCOUNT_SERVICE_URL}/accounts/{account_id}/transactions"
    headers = {"X-Trace-Id": trace_id, "Content-Type": "application/json"}
    body = {
        "eventId": payload["eventId"],
        "type": payload["type"],
        "amount": payload["amount"],
        "currency": payload["currency"],
        "eventTimestamp": payload["eventTimestamp"],
    }

    try:
        with httpx.Client(timeout=REQUEST_TIMEOUT_SEC) as client:
            response = client.post(url, json=body, headers=headers)
        if response.status_code >= 500:
            opened = circuit_breaker.record_failure()
            if opened:
                logger.warning("Circuit breaker opened after account service failures")
            raise AccountServiceUnavailable(
                f"Account service error: {response.status_code}"
            )
        response.raise_for_status()
        circuit_breaker.record_success()
        return response.json()
    except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as exc:
        opened = circuit_breaker.record_failure()
        if opened:
            logger.warning("Circuit breaker opened: %s", exc)
        raise AccountServiceUnavailable(str(exc)) from exc
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code >= 500:
            circuit_breaker.record_failure()
        raise AccountServiceUnavailable(str(exc)) from exc


def get_balance(account_id: str, trace_id: str) -> dict:
    if not circuit_breaker.is_call_permitted():
        metrics.record_circuit_open()
        raise AccountServiceUnavailable(
            "Account service circuit breaker is open",
            circuit_open=True,
        )

    url = f"{ACCOUNT_SERVICE_URL}/accounts/{account_id}/balance"
    headers = {"X-Trace-Id": trace_id}
    try:
        with httpx.Client(timeout=REQUEST_TIMEOUT_SEC) as client:
            response = client.get(url, headers=headers)
        if response.status_code >= 500:
            circuit_breaker.record_failure()
            raise AccountServiceUnavailable(
                f"Account service error: {response.status_code}"
            )
        response.raise_for_status()
        circuit_breaker.record_success()
        return response.json()
    except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as exc:
        circuit_breaker.record_failure()
        raise AccountServiceUnavailable(str(exc)) from exc


def reset_circuit_breaker() -> None:
    circuit_breaker.reset()
