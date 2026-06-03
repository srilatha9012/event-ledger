from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar
from typing import Optional
from datetime import datetime, timezone

trace_id_var: ContextVar[Optional[str]] = ContextVar("trace_id", default=None)

SERVICE_NAME = "account-service"


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "service": SERVICE_NAME,
            "traceId": trace_id_var.get() or "-",
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload)


def setup_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
