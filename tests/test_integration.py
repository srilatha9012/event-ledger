"""Full Gateway → Account Service integration test."""


def test_end_to_end_event_flow(gateway_service, account_service, sample_event):
    trace = "e2e-trace-001"
    create = gateway_service.post(
        "/events",
        json=sample_event,
        headers={"X-Trace-Id": trace},
    )
    assert create.status_code == 201
    created = create.json()
    assert created["balance"] == 150.0

    fetched = gateway_service.get(f"/events/{sample_event['eventId']}")
    assert fetched.status_code == 200

    listed = gateway_service.get(
        "/events",
        params={"account": sample_event["accountId"]},
    )
    assert len(listed.json()) == 1

    balance = gateway_service.get(f"/accounts/{sample_event['accountId']}/balance")
    assert balance.json()["balance"] == 150.0

    account_detail = account_service.get(f"/accounts/{sample_event['accountId']}")
    assert account_detail.json()["balance"] == 150.0

    # Duplicate submission
    dup = gateway_service.post("/events", json=sample_event, headers={"X-Trace-Id": trace})
    assert dup.status_code == 200
    assert account_service.get(f"/accounts/{sample_event['accountId']}/balance").json()["balance"] == 150.0
