from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator


class EventCreate(BaseModel):
    eventId: str
    accountId: str
    type: str
    amount: float
    currency: str
    eventTimestamp: str
    metadata: Optional[dict[str, Any]] = None

    @field_validator("type")
    @classmethod
    def validate_type(cls, v: str) -> str:
        if v not in ("CREDIT", "DEBIT"):
            raise ValueError('type must be "CREDIT" or "DEBIT"')
        return v

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("amount must be greater than 0")
        return v


class EventResponse(BaseModel):
    eventId: str
    accountId: str
    type: str
    amount: float
    currency: str
    eventTimestamp: str
    metadata: Optional[dict[str, Any]] = None
    status: str
    balance: Optional[float] = None


class HealthResponse(BaseModel):
    status: str
    service: str
    database: str
    accountService: str
