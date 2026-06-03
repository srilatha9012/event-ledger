from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from typing import Optional

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from app import metrics, repository
from app.database import check_connectivity, init_db
from app.logging_config import setup_logging, trace_id_var
from app.schemas import (
    AccountResponse,
    BalanceResponse,
    HealthResponse,
    TransactionRequest,
    TransactionResponse,
)

logger = logging.getLogger(__name__)
SERVICE_NAME = "account-service"


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    init_db()
    logger.info("Account service started")
    yield


app = FastAPI(title="Account Service", lifespan=lifespan)


@app.middleware("http")
async def trace_and_metrics(request: Request, call_next):
    trace_id = request.headers.get("X-Trace-Id", "-")
    trace_id_var.set(trace_id)
    endpoint = f"{request.method} {request.url.path}"
    metrics.record_request(endpoint)
    try:
        response = await call_next(request)
        if response.status_code >= 400:
            metrics.record_error(endpoint)
        return response
    except Exception:
        metrics.record_error(endpoint)
        raise


@app.post(
    "/accounts/{account_id}/transactions",
    response_model=TransactionResponse,
)
async def apply_transaction(
    account_id: str,
    body: TransactionRequest,
    x_trace_id: Optional[str] = Header(default=None, alias="X-Trace-Id"),
):
    trace_id_var.set(x_trace_id or "-")
    if body.type not in ("CREDIT", "DEBIT"):
        raise HTTPException(status_code=400, detail="type must be CREDIT or DEBIT")

    existing = repository.get_transaction_by_event_id(body.eventId)
    if existing:
        logger.info("Duplicate transaction eventId=%s (idempotent)", body.eventId)
        balance = repository.compute_balance(account_id)
        return TransactionResponse(
            eventId=body.eventId,
            accountId=account_id,
            type=existing["type"],
            amount=existing["amount"],
            currency=existing["currency"],
            eventTimestamp=existing["event_timestamp"],
            balance=balance,
        )

    result = repository.apply_transaction(
        account_id=account_id,
        event_id=body.eventId,
        tx_type=body.type,
        amount=body.amount,
        currency=body.currency,
        event_timestamp=body.eventTimestamp,
    )
    if result is None:
        existing = repository.get_transaction_by_event_id(body.eventId)
        balance = repository.compute_balance(account_id)
        return TransactionResponse(
            eventId=body.eventId,
            accountId=account_id,
            type=existing["type"],
            amount=existing["amount"],
            currency=existing["currency"],
            eventTimestamp=existing["event_timestamp"],
            balance=balance,
        )

    balance = repository.compute_balance(account_id)
    logger.info(
        "Applied transaction eventId=%s accountId=%s type=%s amount=%s balance=%s",
        body.eventId,
        account_id,
        body.type,
        body.amount,
        balance,
    )
    return TransactionResponse(
        eventId=body.eventId,
        accountId=account_id,
        type=body.type,
        amount=body.amount,
        currency=body.currency,
        eventTimestamp=body.eventTimestamp,
        balance=balance,
    )


@app.get("/accounts/{account_id}/balance", response_model=BalanceResponse)
async def get_balance(account_id: str):
    if not repository.account_exists(account_id):
        return BalanceResponse(accountId=account_id, balance=0.0)
    balance = repository.compute_balance(account_id)
    return BalanceResponse(accountId=account_id, balance=balance)


@app.get("/accounts/{account_id}", response_model=AccountResponse)
async def get_account(account_id: str):
    if not repository.account_exists(account_id):
        raise HTTPException(status_code=404, detail=f"Account {account_id} not found")
    balance = repository.compute_balance(account_id)
    transactions = repository.get_recent_transactions(account_id)
    return AccountResponse(
        accountId=account_id,
        balance=balance,
        transactions=transactions,
    )


@app.get("/health", response_model=HealthResponse)
async def health():
    db_ok = check_connectivity()
    status = "UP" if db_ok else "DOWN"
    return HealthResponse(
        status=status,
        service=SERVICE_NAME,
        database="connected" if db_ok else "disconnected",
    )


@app.get("/metrics")
async def get_metrics():
    return metrics.snapshot()


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8001"))
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, reload=False)
