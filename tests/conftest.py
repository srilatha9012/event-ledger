import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).parent.parent
ACCOUNT_PATH = str(ROOT / "account-service")
GATEWAY_PATH = str(ROOT / "gateway")


def _clear_app_modules():
    for name in list(sys.modules.keys()):
        if name == "app" or name.startswith("app."):
            del sys.modules[name]


def _load_account_modules():
    _clear_app_modules()
    if ACCOUNT_PATH not in sys.path:
        sys.path.insert(0, ACCOUNT_PATH)
    if GATEWAY_PATH in sys.path:
        sys.path.remove(GATEWAY_PATH)


def _load_gateway_modules():
    _clear_app_modules()
    if GATEWAY_PATH not in sys.path:
        sys.path.insert(0, GATEWAY_PATH)
    if ACCOUNT_PATH in sys.path:
        sys.path.remove(ACCOUNT_PATH)


@pytest.fixture
def account_db_path(tmp_path):
    return tmp_path / "accounts.db"


@pytest.fixture
def account_service(account_db_path, monkeypatch):
    _load_account_modules()
    import app.database as db_mod
    from app.main import app
    from app import metrics as account_metrics

    monkeypatch.setattr(db_mod, "DB_PATH", account_db_path)
    db_mod.init_db()
    account_metrics.reset()
    with TestClient(app) as client:
        yield client


@pytest.fixture
def gateway_db_path(tmp_path):
    return tmp_path / "events.db"


@pytest.fixture
def gateway_service(gateway_db_path, account_service, monkeypatch):
    _load_gateway_modules()
    import app.database as db_mod
    from app.main import app
    from app import account_client as ac
    from app import metrics as gateway_metrics
    import app.main as gateway_main

    monkeypatch.setattr(db_mod, "DB_PATH", gateway_db_path)
    db_mod.init_db()
    gateway_metrics.reset()
    ac.reset_circuit_breaker()

    def apply_transaction(account_id: str, payload: dict, trace_id: str) -> dict:
        if not ac.circuit_breaker.is_call_permitted():
            ac.metrics.record_circuit_open()
            raise ac.AccountServiceUnavailable(
                "Account service circuit breaker is open",
                circuit_open=True,
            )
        response = account_service.post(
            f"/accounts/{account_id}/transactions",
            json={
                "eventId": payload["eventId"],
                "type": payload["type"],
                "amount": payload["amount"],
                "currency": payload["currency"],
                "eventTimestamp": payload["eventTimestamp"],
            },
            headers={"X-Trace-Id": trace_id},
        )
        if response.status_code >= 500:
            ac.circuit_breaker.record_failure()
            raise ac.AccountServiceUnavailable(f"status {response.status_code}")
        response.raise_for_status()
        ac.circuit_breaker.record_success()
        return response.json()

    def get_balance(account_id: str, trace_id: str) -> dict:
        if not ac.circuit_breaker.is_call_permitted():
            raise ac.AccountServiceUnavailable(
                "Account service circuit breaker is open",
                circuit_open=True,
            )
        response = account_service.get(
            f"/accounts/{account_id}/balance",
            headers={"X-Trace-Id": trace_id},
        )
        if response.status_code >= 500:
            ac.circuit_breaker.record_failure()
            raise ac.AccountServiceUnavailable(f"status {response.status_code}")
        response.raise_for_status()
        ac.circuit_breaker.record_success()
        return response.json()

    monkeypatch.setattr(ac, "apply_transaction", apply_transaction)
    monkeypatch.setattr(ac, "get_balance", get_balance)
    monkeypatch.setattr(gateway_main, "apply_transaction", apply_transaction)
    monkeypatch.setattr(gateway_main, "get_balance", get_balance)

    with TestClient(app) as client:
        yield client


@pytest.fixture
def sample_event():
    return {
        "eventId": "evt-001",
        "accountId": "acct-123",
        "type": "CREDIT",
        "amount": 150.00,
        "currency": "USD",
        "eventTimestamp": "2026-05-15T14:02:11Z",
        "metadata": {"source": "mainframe-batch", "batchId": "B-9042"},
    }
