"""Event Gateway unit tests."""


def test_create_event_returns_201(gateway_service, sample_event):
    resp = gateway_service.post("/events", json=sample_event)
    assert resp.status_code == 201
    data = resp.json()
    assert data["eventId"] == sample_event["eventId"]
    assert data["balance"] == 150.0
    assert "X-Trace-Id" in resp.headers


def test_idempotency_returns_200_with_same_event(gateway_service, sample_event):
    first = gateway_service.post("/events", json=sample_event)
    assert first.status_code == 201

    second = gateway_service.post("/events", json=sample_event)
    assert second.status_code == 200
    assert second.json()["eventId"] == sample_event["eventId"]

    balance = gateway_service.get(f"/accounts/{sample_event['accountId']}/balance")
    assert balance.json()["balance"] == 150.0


def test_out_of_order_event_listing(gateway_service):
    account = "acct-list"
    events = [
        {
            "eventId": "evt-2",
            "accountId": account,
            "type": "DEBIT",
            "amount": 25.0,
            "currency": "USD",
            "eventTimestamp": "2026-05-16T12:00:00Z",
        },
        {
            "eventId": "evt-1",
            "accountId": account,
            "type": "CREDIT",
            "amount": 100.0,
            "currency": "USD",
            "eventTimestamp": "2026-05-15T08:00:00Z",
        },
    ]
    for e in events:
        gateway_service.post("/events", json=e)

    listed = gateway_service.get("/events", params={"account": account})
    assert listed.status_code == 200
    timestamps = [e["eventTimestamp"] for e in listed.json()]
    assert timestamps == sorted(timestamps)


def test_balance_after_mixed_transactions(gateway_service):
    account = "acct-bal"
    gateway_service.post(
        "/events",
        json={
            "eventId": "c1",
            "accountId": account,
            "type": "CREDIT",
            "amount": 300,
            "currency": "USD",
            "eventTimestamp": "2026-05-10T10:00:00Z",
        },
    )
    gateway_service.post(
        "/events",
        json={
            "eventId": "d1",
            "accountId": account,
            "type": "DEBIT",
            "amount": 75,
            "currency": "USD",
            "eventTimestamp": "2026-05-11T10:00:00Z",
        },
    )
    balance = gateway_service.get(f"/accounts/{account}/balance")
    assert balance.json()["balance"] == 225.0


def test_validation_errors(gateway_service, sample_event):
    bad = {**sample_event, "amount": 0}
    resp = gateway_service.post("/events", json=bad)
    assert resp.status_code == 400

    bad_type = {**sample_event, "eventId": "evt-x", "type": "INVALID"}
    resp2 = gateway_service.post("/events", json=bad_type)
    assert resp2.status_code == 400


def test_get_event_by_id(gateway_service, sample_event):
    gateway_service.post("/events", json=sample_event)
    got = gateway_service.get(f"/events/{sample_event['eventId']}")
    assert got.status_code == 200
    assert got.json()["eventId"] == sample_event["eventId"]


def test_get_events_works_when_account_down(gateway_service, sample_event, monkeypatch):
    gateway_service.post("/events", json=sample_event)

    import app.account_client as ac
    import app.main as gateway_main

    def fail_balance(*_args, **_kwargs):
        raise ac.AccountServiceUnavailable("down")

    monkeypatch.setattr(ac, "get_balance", fail_balance)
    monkeypatch.setattr(gateway_main, "get_balance", fail_balance)

    listed = gateway_service.get("/events", params={"account": sample_event["accountId"]})
    assert listed.status_code == 200

    by_id = gateway_service.get(f"/events/{sample_event['eventId']}")
    assert by_id.status_code == 200


def test_health_endpoint(gateway_service):
    resp = gateway_service.get("/health")
    assert resp.status_code == 200
    assert resp.json()["database"] == "connected"
