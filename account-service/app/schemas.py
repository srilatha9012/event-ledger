from pydantic import BaseModel, Field


class TransactionRequest(BaseModel):
    eventId: str
    type: str
    amount: float = Field(gt=0)
    currency: str
    eventTimestamp: str


class TransactionResponse(BaseModel):
    eventId: str
    accountId: str
    type: str
    amount: float
    currency: str
    eventTimestamp: str
    balance: float


class AccountResponse(BaseModel):
    accountId: str
    balance: float
    transactions: list[dict]


class BalanceResponse(BaseModel):
    accountId: str
    balance: float
    currency: str = "USD"


class HealthResponse(BaseModel):
    status: str
    service: str
    database: str
