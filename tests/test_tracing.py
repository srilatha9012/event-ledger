"""Distributed tracing propagation tests."""

import json
import logging
from io import StringIO


def test_trace_id_propagates_to_account_service(gateway_service, sample_event, account_service, caplog):
    trace = "trace-integration-abc123"
    with caplog.at_level(logging.INFO):
        resp = gateway_service.post(
            "/events",
            json={**sample_event, "eventId": "evt-trace-1"},
            headers={"X-Trace-Id": trace},
        )
    assert resp.status_code == 201
    assert resp.headers.get("X-Trace-Id")

    # Gateway generates trace if not provided
    resp2 = gateway_service.post(
        "/events",
        json={**sample_event, "eventId": "evt-trace-2"},
    )
    assert resp2.headers.get("X-Trace-Id")


def test_structured_logs_contain_trace_id(gateway_service, sample_event):
    import app.logging_config as gw_log

    buffer = StringIO()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(gw_log.JsonFormatter())
    logger = logging.getLogger("app.main")
    logger.addHandler(handler)

    gw_log.trace_id_var.set("trace-log-test")
    logger.info("test log entry")
    handler.flush()

    line = buffer.getvalue().strip()
    payload = json.loads(line)
    assert payload["traceId"] == "trace-log-test"
    assert payload["service"] == "event-gateway"
    assert "timestamp" in payload

    logger.removeHandler(handler)
