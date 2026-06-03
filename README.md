# Event Ledger

A two-microservice system that ingests financial transaction events, handles out-of-order delivery and duplicate submissions, and applies balances via synchronous REST calls—with structured logging, trace propagation, health checks, custom metrics, and a circuit breaker for resiliency.

## Architecture

```
Browser / Client ──→ Event Gateway API (:8000)
                         │  REST (sync), X-Trace-Id header
                         ▼
                     Account Service (:8001)
```

| Service | Responsibility | Storage |
|---------|----------------|---------|
| **Event Gateway** | Public API: validate events, idempotency, persist event records, forward transactions to Account Service | SQLite (`gateway/data/events.db`) |
| **Account Service** | Internal API: apply transactions, compute balances, account queries | SQLite (`account-service/data/accounts.db`) |

Each service runs as an independent process with its own embedded database. They do not share state.

### Key behaviors

- **Idempotency**: `eventId` is the idempotency key. Re-submitting the same event returns `200` with the stored event; balance is not double-applied.
- **Out-of-order events**: Balances are computed as `sum(CREDIT) − sum(DEBIT)` (order-independent). Event listings are sorted by `eventTimestamp`.
- **Graceful degradation**: If Account Service is down, `POST /events` returns `503`; `GET /events` and `GET /events/{id}` still work from Gateway storage. Balance queries return `503` with a clear message.

### Resiliency: Circuit breaker

The Gateway wraps Account Service calls in a **circuit breaker** (threshold: 3 consecutive failures; 5s recovery before half-open probe). When open, the Gateway fails fast with `503` instead of hanging or cascading thread exhaustion. This was chosen over retry-with-backoff because duplicate `POST` retries risk confusing idempotency unless carefully deduplicated; failing fast preserves correctness while `GET` endpoints remain available.

Trace IDs are generated at the Gateway (or taken from `X-Trace-Id`), propagated to Account Service, and included in JSON structured logs on both services.

## Prerequisites

- Python 3.9+ (3.12+ recommended)
- Docker & Docker Compose (optional, recommended)

## Setup

```bash
git clone <your-repo-url>
cd event-ledger

# Recommended on Apple Silicon (avoids arm64/x86_64 wheel mismatch)
./scripts/setup-venv.sh
source .venv/bin/activate
```

Manual setup:

```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate

pip install -r requirements-dev.txt
pip install -r account-service/requirements.txt
pip install -r gateway/requirements.txt
```

### Troubleshooting: `incompatible architecture (have 'arm64', need 'x86_64')`

This happens when the terminal runs **x86_64 (Rosetta)** Python but `pip` installed **arm64** wheels (or the reverse). Fix by recreating the venv with one consistent architecture:

```bash
rm -rf .venv
./scripts/setup-venv.sh
source .venv/bin/activate
pytest -v
```

Verify: `python -c "import platform; print(platform.machine())"` should match your intent (`arm64` on M-series Macs).

## Run with Docker Compose

```bash
docker compose up --build
```

- Gateway: http://localhost:8000
- Account Service: http://localhost:8001 (internal; exposed for local debugging)

## API documentation (Swagger)

Both services use FastAPI, which serves interactive OpenAPI docs when the process is running.

### Event Gateway (`:8000`)

| Resource | URL |
|----------|-----|
| **Swagger UI** | http://localhost:8000/docs |
| ReDoc | http://localhost:8000/redoc |
| OpenAPI JSON | http://localhost:8000/openapi.json |

Use this UI to try `POST /events`, list events, check health, and view metrics.

### Account Service (`:8001`)

| Resource | URL |
|----------|-----|
| **Swagger UI** | http://localhost:8001/docs |
| ReDoc | http://localhost:8001/redoc |
| OpenAPI JSON | http://localhost:8001/openapi.json |

Normally called by the Gateway only; exposed locally for debugging and contract inspection.

## Run manually (two terminals)

**Terminal 1 — Account Service**

```bash
cd account-service
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8001
```

**Terminal 2 — Gateway**

```bash
cd gateway
pip install -r requirements.txt
export ACCOUNT_SERVICE_URL=http://localhost:8001
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## Example requests

Gateway (public API):

```bash
# Submit an event (optional trace ID)
curl -s -X POST http://localhost:8000/events \
  -H "Content-Type: application/json" \
  -H "X-Trace-Id: my-trace-001" \
  -d '{
    "eventId": "evt-001",
    "accountId": "acct-123",
    "type": "CREDIT",
    "amount": 150.00,
    "currency": "USD",
    "eventTimestamp": "2026-05-15T14:02:11Z",
    "metadata": {"source": "mainframe-batch", "batchId": "B-9042"}
  }'

# Idempotent resubmit (same eventId → 200, balance unchanged)
curl -s -X POST http://localhost:8000/events \
  -H "Content-Type: application/json" \
  -d '{
    "eventId": "evt-001",
    "accountId": "acct-123",
    "type": "CREDIT",
    "amount": 150.00,
    "currency": "USD",
    "eventTimestamp": "2026-05-15T14:02:11Z"
  }'

# Get one event
curl -s http://localhost:8000/events/evt-001

# List events for an account (chronological by eventTimestamp)
curl -s "http://localhost:8000/events?account=acct-123"

# Balance (proxied to Account Service)
curl -s http://localhost:8000/accounts/acct-123/balance

# Health & metrics
curl -s http://localhost:8000/health
curl -s http://localhost:8000/metrics
```

Account Service (direct, for debugging):

```bash
curl -s -X POST http://localhost:8001/accounts/acct-123/transactions \
  -H "Content-Type: application/json" \
  -H "X-Trace-Id: my-trace-001" \
  -d '{
    "eventId": "evt-direct-1",
    "type": "DEBIT",
    "amount": 25.00,
    "currency": "USD",
    "eventTimestamp": "2026-05-16T12:00:00Z"
  }'

curl -s http://localhost:8001/accounts/acct-123/balance
curl -s http://localhost:8001/accounts/acct-123
curl -s http://localhost:8001/health
curl -s http://localhost:8001/metrics
```

## Tests

From the project root:

```bash
pytest -v
```

Coverage includes:

- Idempotency, out-of-order listing, balance computation, validation
- Circuit breaker / `503` when Account Service fails
- Trace ID in response headers and structured logs
- End-to-end Gateway → Account Service flow

## API summary

Interactive docs: [Gateway Swagger](http://localhost:8000/docs) · [Account Service Swagger](http://localhost:8001/docs)

### Event Gateway (`:8000`)

| Method | Path | Description |
|--------|------|-------------|
| POST | `/events` | Submit transaction event (`201` new, `200` duplicate) |
| GET | `/events/{id}` | Get event by ID |
| GET | `/events?account={id}` | List events for account, ordered by `eventTimestamp` |
| GET | `/accounts/{id}/balance` | Account balance (proxied to Account Service) |
| GET | `/health` | Health check (gateway DB + Account Service reachability) |
| GET | `/metrics` | Request/error counters and circuit-breaker opens |

### Account Service (`:8001`)

| Method | Path | Description |
|--------|------|-------------|
| POST | `/accounts/{id}/transactions` | Apply transaction (idempotent on `eventId`) |
| GET | `/accounts/{id}/balance` | Current balance (`CREDIT` − `DEBIT`) |
| GET | `/accounts/{id}` | Account details and recent transactions |
| GET | `/health` | Health check (database connectivity) |
| GET | `/metrics` | Request/error counters |

### Event payload (`POST /events`)

| Field | Type | Required | Notes |
|-------|------|----------|-------|
| `eventId` | string | Yes | Idempotency key |
| `accountId` | string | Yes | Target account |
| `type` | string | Yes | `CREDIT` or `DEBIT` |
| `amount` | number | Yes | Must be greater than 0 |
| `currency` | string | Yes | e.g. `USD` |
| `eventTimestamp` | string | Yes | ISO 8601 |
| `metadata` | object | No | Optional context |

## Project structure

```
event-ledger/
├── account-service/
│   ├── app/
│   │   ├── main.py           # FastAPI routes
│   │   ├── repository.py     # Balance & transactions
│   │   ├── database.py       # SQLite
│   │   ├── schemas.py
│   │   ├── metrics.py
│   │   └── logging_config.py # JSON logs + traceId
│   ├── data/                 # accounts.db (runtime)
│   ├── Dockerfile
│   └── requirements.txt
├── gateway/
│   ├── app/
│   │   ├── main.py           # Public API
│   │   ├── account_client.py # REST + circuit breaker
│   │   ├── circuit_breaker.py
│   │   ├── database.py       # events.db
│   │   ├── schemas.py
│   │   ├── metrics.py
│   │   └── logging_config.py
│   ├── data/                 # events.db (runtime)
│   ├── Dockerfile
│   └── requirements.txt
├── tests/                    # pytest (gateway, account, resiliency, tracing, e2e)
├── scripts/
│   └── setup-venv.sh
├── docker-compose.yml
├── Makefile                  # test, run-*, docker-up
├── requirements-dev.txt
└── README.md
```

## Tech stack

| Layer | Choice |
|-------|--------|
| Language | Python 3.9+ (3.12+ recommended) |
| Framework | FastAPI + Uvicorn |
| API docs | OpenAPI / Swagger UI at `/docs`, ReDoc at `/redoc` |
| Database | SQLite (one embedded DB per service) |
| Service communication | Synchronous REST (`httpx`, 2s timeout) |
| Resiliency | Circuit breaker on Gateway → Account Service calls |
| Observability | JSON structured logs (`traceId`, `service`, `timestamp`), `/health`, `/metrics` |
| Tracing | `X-Trace-Id` header propagated Gateway → Account Service |
| Tests | pytest + FastAPI `TestClient` |
| Containers | Docker Compose (two services) |
