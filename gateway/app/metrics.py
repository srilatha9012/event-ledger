from collections import defaultdict
from threading import Lock

_lock = Lock()
_request_counts: dict[str, int] = defaultdict(int)
_error_counts: dict[str, int] = defaultdict(int)
_circuit_opens: int = 0


def record_request(endpoint: str) -> None:
    with _lock:
        _request_counts[endpoint] += 1


def record_error(endpoint: str) -> None:
    with _lock:
        _error_counts[endpoint] += 1


def record_circuit_open() -> None:
    with _lock:
        global _circuit_opens
        _circuit_opens += 1


def snapshot() -> dict:
    with _lock:
        return {
            "requestCountByEndpoint": dict(_request_counts),
            "errorCountByEndpoint": dict(_error_counts),
            "circuitBreakerOpenCount": _circuit_opens,
        }


def reset() -> None:
    with _lock:
        _request_counts.clear()
        _error_counts.clear()
        global _circuit_opens
        _circuit_opens = 0
