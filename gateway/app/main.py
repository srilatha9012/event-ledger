from __future__ import annotations

import logging
import os
from typing import Optional
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app import database, metrics
from app.account_client import (
    AccountServiceUnavailable,
    apply_transaction,
    get_balance,
)
from app.database import check_connectivity, init_db
from app.logging_config import new_trace_id, setup_logging, trace_id_var
from app.schemas import EventCreate, EventResponse, HealthResponse

logger = logging.getLogger(__name__)
SERVICE_NAME = "event-gateway"
ACCOUNT_SERVICE_URL = os.environ.get("ACCOUNT_SERVICE_URL", "http://localhost:8001")


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    init_db()
    logger.info("Event Gateway started")
    yield


app = FastAPI(title="Event Gateway API", lifespan=lifespan)


@app.middleware("http")
async def trace_and_metrics(request: Request, call_next):
    trace_id = request.headers.get("X-Trace-Id") or new_trace_id()
    trace_id_var.set(trace_id)
    request.state.trace_id = trace_id
    endpoint = f"{request.method} {request.url.path}"
    metrics.record_request(endpoint)
    response = await call_next(request)
    response.headers["X-Trace-Id"] = trace_id
    if response.status_code >= 400:
        metrics.record_error(endpoint)
    return response


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_: Request, exc: RequestValidationError):
    errors = exc.errors()
    messages = []
    for err in errors:
        loc = ".".join(str(x) for x in err.get("loc", []) if x != "body")
        messages.append(f"{loc}: {err.get('msg', 'invalid')}" if loc else err.get("msg", "invalid"))
    return JSONResponse(status_code=400, content={"detail": "; ".join(messages)})


def _event_to_response(event: dict, balance: Optional[float] = None) -> EventResponse:
    return EventResponse(
        eventId=event["eventId"],
        accountId=event["accountId"],
        type=event["type"],
        amount=event["amount"],
        currency=event["currency"],
        eventTimestamp=event["eventTimestamp"],
        metadata=event.get("metadata"),
        status=event.get("status", "PROCESSED"),
        balance=balance,
    )


@app.post("/events", response_model=EventResponse, status_code=201)
async def create_event(request: Request, body: EventCreate):
    trace_id = request.state.trace_id
    existing = database.get_event_by_id(body.eventId)
    if existing:
        logger.info("Duplicate event eventId=%s returning stored event", body.eventId)
        balance = None
        try:
            bal = get_balance(body.accountId, trace_id)
            balance = bal.get("balance")
        except AccountServiceUnavailable:
            pass
        return JSONResponse(
            status_code=200,
            content=_event_to_response(existing, balance).model_dump(),
        )

    event_dict = body.model_dump()
    try:
        result = apply_transaction(body.accountId, event_dict, trace_id)
        balance = result.get("balance")
    except AccountServiceUnavailable as exc:
        logger.error("Account service unavailable: %s", exc)
        raise HTTPException(
            status_code=503,
            detail={
                "message": "Account service is unavailable",
                "reason": str(exc),
                "circuitOpen": getattr(exc, "circuit_open", False),
            },
        ) from exc

    stored = database.insert_event(event_dict, status="PROCESSED")
    logger.info("Stored event eventId=%s accountId=%s", body.eventId, body.accountId)
    return _event_to_response(stored, balance)


@app.get("/events/{event_id}", response_model=EventResponse)
async def get_event(event_id: str):
    event = database.get_event_by_id(event_id)
    if not event:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    return _event_to_response(event)


@app.get("/events", response_model=list[EventResponse])
async def list_events(account: str = Query(..., alias="account")):
    events = database.list_events_by_account(account)
    return [_event_to_response(e) for e in events]


@app.get("/accounts/{account_id}/balance")
async def account_balance(request: Request, account_id: str):
    trace_id = request.state.trace_id
    try:
        return get_balance(account_id, trace_id)
    except AccountServiceUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "message": "Account service is unreachable; balance cannot be retrieved",
                "reason": str(exc),
            },
        ) from exc


@app.get("/health", response_model=HealthResponse)
async def health():
    db_ok = check_connectivity()
    account_status = "unknown"
    try:
        with httpx.Client(timeout=1.0) as client:
            resp = client.get(f"{ACCOUNT_SERVICE_URL}/health")
            account_status = "UP" if resp.status_code == 200 else "DOWN"
    except httpx.HTTPError:
        account_status = "DOWN"

    overall = "UP" if db_ok else "DOWN"
    return HealthResponse(
        status=overall,
        service=SERVICE_NAME,
        database="connected" if db_ok else "disconnected",
        accountService=account_status,
    )


@app.get("/metrics")
async def get_metrics():
    return metrics.snapshot()


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, reload=False)
