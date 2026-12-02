"""Structured JSON logging formatted for Google Cloud Logging with automatic PII redaction."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any

from app.config import get_settings
from app.observability.pii_redactor import PIIRedactor


class StructuredJSONFormatter(logging.Formatter):
    """Formats every log record as a single-line Cloud Logging–compatible JSON object."""

    def __init__(self, redactor: PIIRedactor) -> None:
        super().__init__()
        self._redactor = redactor

    def format(self, record: logging.LogRecord) -> str:
        trace_id, span_id = _current_otel_ids()
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "message": self._redactor.redact_text(record.getMessage()),
            "trace_id": trace_id,
            "span_id": span_id,
        }
        structured_fields = getattr(record, "structured_fields", None)
        if isinstance(structured_fields, dict):
            payload.update(self._redactor.redact_payload(structured_fields))
        if record.exc_info:
            payload["exception"] = self._redactor.redact_text(
                self.formatException(record.exc_info)
            )
        return json.dumps(payload, default=str, ensure_ascii=False)


def _current_otel_ids() -> tuple[str | None, str | None]:
    """Extract active OpenTelemetry trace_id and span_id if available."""
    try:
        from opentelemetry import trace  # type: ignore[import-untyped]

        span = trace.get_current_span()
        ctx = span.get_span_context()
        if ctx and ctx.is_valid:
            return format(ctx.trace_id, "032x"), format(ctx.span_id, "016x")
    except Exception:
        pass
    return None, None


def get_structured_logger(name: str = "trailcraft") -> logging.Logger:
    """Return a logger configured to emit PII-scrubbed structured JSON to stdout."""
    settings = get_settings()
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        redactor = PIIRedactor(
            enable_cloud_dlp=settings.enable_cloud_dlp,
            gcp_project_id=settings.gcp_project_id,
        )
        handler.setFormatter(StructuredJSONFormatter(redactor))
        logger.addHandler(handler)
        logger.propagate = False
    logger.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))
    return logger


def log_structured_event(
    logger: logging.Logger,
    event_type: str,
    message: str,
    *,
    level: int = logging.INFO,
    **fields: Any,
) -> None:
    """Emit a structured JSON log event with typed metadata fields."""
    logger.log(
        level,
        message,
        extra={"structured_fields": {"event_type": event_type, **fields}},
    )
