"""Account Service unit tests."""


def test_apply_credit_and_balance(account_service, sample_event):
    account_id = sample_event["accountId"]
    resp = account_service.post(
        f"/accounts/{account_id}/transactions",
        json={
            "eventId": sample_event["eventId"],
            "type": sample_event["type"],
            "amount": sample_event["amount"],
            "currency": sample_event["currency"],
            "eventTimestamp": sample_event["eventTimestamp"],
        },
        headers={"X-Trace-Id": "trace-acct-1"},
    )
    assert resp.status_code == 200
    assert resp.json()["balance"] == 150.0

    balance = account_service.get(f"/accounts/{account_id}/balance")
    assert balance.json()["balance"] == 150.0


def test_idempotent_transaction(account_service, sample_event):
    account_id = sample_event["accountId"]
    body = {
        "eventId": sample_event["eventId"],
        "type": sample_event["type"],
        "amount": sample_event["amount"],
        "currency": sample_event["currency"],
        "eventTimestamp": sample_event["eventTimestamp"],
    }
    account_service.post(f"/accounts/{account_id}/transactions", json=body)
    account_service.post(f"/accounts/{account_id}/transactions", json=body)

    balance = account_service.get(f"/accounts/{account_id}/balance")
    assert balance.json()["balance"] == 150.0


def test_out_of_order_balance(account_service):
    account_id = "acct-ooo"
    events = [
        ("evt-late", "DEBIT", 50.0, "2026-05-15T16:00:00Z"),
        ("evt-early", "CREDIT", 200.0, "2026-05-15T10:00:00Z"),
    ]
    for eid, tx_type, amount, ts in events:
        account_service.post(
            f"/accounts/{account_id}/transactions",
            json={
                "eventId": eid,
                "type": tx_type,
                "amount": amount,
                "currency": "USD",
                "eventTimestamp": ts,
            },
        )

    balance = account_service.get(f"/accounts/{account_id}/balance")
    assert balance.json()["balance"] == 150.0

    detail = account_service.get(f"/accounts/{account_id}")
    txs = detail.json()["transactions"]
    timestamps = [t["event_timestamp"] for t in txs]
    assert timestamps == sorted(timestamps)


def test_validation_rejects_invalid_type(account_service, sample_event):
    body = {
        "eventId": "evt-bad",
        "type": "TRANSFER",
        "amount": 10,
        "currency": "USD",
        "eventTimestamp": sample_event["eventTimestamp"],
    }
    resp = account_service.post("/accounts/acct-1/transactions", json=body)
    assert resp.status_code == 400


def test_health_and_metrics(account_service):
    health = account_service.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "UP"
    assert health.json()["database"] == "connected"

    account_service.get("/accounts/acct-x/balance")
    metrics = account_service.get("/metrics")
    assert metrics.status_code == 200
    assert "requestCountByEndpoint" in metrics.json()
