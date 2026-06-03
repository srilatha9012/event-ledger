"""Resiliency and circuit breaker tests."""


def test_post_events_returns_503_when_account_unavailable(gateway_service, sample_event, monkeypatch):
    import app.account_client as ac
    import app.main as gateway_main

    def fail_apply(*_args, **_kwargs):
        ac.circuit_breaker.record_failure()
        raise ac.AccountServiceUnavailable("connection refused")

    monkeypatch.setattr(ac, "apply_transaction", fail_apply)
    monkeypatch.setattr(gateway_main, "apply_transaction", fail_apply)

    resp = gateway_service.post(
        "/events",
        json={**sample_event, "eventId": "evt-fail-1"},
    )
    assert resp.status_code == 503
    assert "unavailable" in resp.json()["detail"]["message"].lower()


def test_circuit_breaker_opens_after_failures(gateway_service, sample_event, monkeypatch):
    import app.account_client as ac
    import app.main as gateway_main

    ac.reset_circuit_breaker()

    def always_fail(*_args, **_kwargs):
        if not ac.circuit_breaker.is_call_permitted():
            ac.metrics.record_circuit_open()
            raise ac.AccountServiceUnavailable("circuit open", circuit_open=True)
        ac.circuit_breaker.record_failure()
        raise ac.AccountServiceUnavailable("fail")

    monkeypatch.setattr(ac, "apply_transaction", always_fail)
    monkeypatch.setattr(gateway_main, "apply_transaction", always_fail)

    for i in range(4):
        gateway_service.post(
            "/events",
            json={**sample_event, "eventId": f"evt-cb-{i}", "accountId": "acct-cb"},
        )

    assert ac.circuit_breaker.state.value == "OPEN"

    resp = gateway_service.post(
        "/events",
        json={**sample_event, "eventId": "evt-cb-open", "accountId": "acct-cb"},
    )
    assert resp.status_code == 503
    detail = resp.json()["detail"]
    assert detail.get("circuitOpen") is True

    metrics = gateway_service.get("/metrics")
    assert metrics.json().get("circuitBreakerOpenCount", 0) >= 1


def test_balance_returns_503_when_account_unreachable(gateway_service, monkeypatch):
    import app.account_client as ac
    import app.main as gateway_main

    def fail_balance(*_args, **_kwargs):
        raise ac.AccountServiceUnavailable("unreachable")

    monkeypatch.setattr(ac, "get_balance", fail_balance)
    monkeypatch.setattr(gateway_main, "get_balance", fail_balance)

    resp = gateway_service.get("/accounts/acct-999/balance")
    assert resp.status_code == 503
    assert "unreachable" in resp.json()["detail"]["message"].lower()
