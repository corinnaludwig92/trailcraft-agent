"""Intent vs. Outcome capture plugin for Google ADK tool executions.

Logs a structured ``TOOL_INTENT`` event *before* every tool executes (recording
planned tool name, correlation ID, and PII-redacted arguments) and a matched
``TOOL_OUTCOME`` event *after* execution (recording status, latency, and whether
guided error recovery or HITL confirmation was triggered).
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from app.observability.logging import get_structured_logger, log_structured_event
from app.observability.pii_redactor import PIIRedactor
from app.observability.tracing import get_tracer

try:
    from google.adk.plugins import BasePlugin  # type: ignore[import-untyped]
except Exception:  # pragma: no cover - fallback when google-adk is not installed

    class BasePlugin:  # type: ignore[no-redef]
        """Minimal shim matching ADK BasePlugin interface for offline unit tests."""

        def __init__(self, name: str = "base_plugin") -> None:
            self.name = name


class IntentOutcomePlugin(BasePlugin):
    """ADK lifecycle plugin capturing explicit Intent vs. Outcome telemetry."""

    def __init__(
        self,
        *,
        name: str = "trailcraft_intent_outcome_plugin",
        logger: logging.Logger | None = None,
        redactor: PIIRedactor | None = None,
    ) -> None:
        super().__init__(name=name)
        self._logger = logger or get_structured_logger("trailcraft.intent_outcome")
        self._redactor = redactor or PIIRedactor()
        self._tracer = get_tracer("trailcraft.tools")
        self._inflight: dict[str, tuple[str, float]] = {}
        self.audit_trail: list[dict[str, Any]] = []

    def _key(self, tool_name: str, tool_context: Any) -> str:
        invocation_id = getattr(tool_context, "invocation_id", "local")
        return f"{invocation_id}:{tool_name}"

    async def before_tool_callback(
        self,
        *,
        tool: Any,
        tool_args: dict[str, Any],
        tool_context: Any,
    ) -> dict[str, Any] | None:
        """Record the agent's *intended* action before executing the tool."""
        tool_name = getattr(tool, "name", str(tool))
        correlation_id = str(uuid.uuid4())
        key = self._key(tool_name, tool_context)
        self._inflight[key] = (correlation_id, time.perf_counter())

        safe_args = self._redactor.redact_payload(tool_args)
        record = {
            "phase": "INTENT",
            "correlation_id": correlation_id,
            "tool_name": tool_name,
            "intended_args": safe_args,
        }
        self.audit_trail.append(record)

        log_structured_event(
            self._logger,
            "TOOL_INTENT",
            f"Agent intends to invoke tool '{tool_name}'",
            correlation_id=correlation_id,
            tool_name=tool_name,
            intended_args=safe_args,
        )
        return None

    async def after_tool_callback(
        self,
        *,
        tool: Any,
        tool_args: dict[str, Any],  # noqa: ARG002
        tool_context: Any,
        result: Any,
    ) -> Any:
        """Record the *actual* outcome after tool execution with matched correlation ID."""
        tool_name = getattr(tool, "name", str(tool))
        key = self._key(tool_name, tool_context)
        correlation_id, started = self._inflight.pop(
            key, (str(uuid.uuid4()), time.perf_counter())
        )
        latency_ms = round((time.perf_counter() - started) * 1000, 2)

        outcome_status = "ok"
        if isinstance(result, dict):
            outcome_status = str(result.get("status", "ok"))

        safe_result = self._redactor.redact_payload(result)
        record = {
            "phase": "OUTCOME",
            "correlation_id": correlation_id,
            "tool_name": tool_name,
            "outcome_status": outcome_status,
            "latency_ms": latency_ms,
        }
        self.audit_trail.append(record)

        with self._tracer.start_as_current_span(f"tool.outcome.{tool_name}") as span:
            span.set_attribute("trailcraft.correlation_id", correlation_id)
            span.set_attribute("trailcraft.outcome_status", outcome_status)
            span.set_attribute("trailcraft.latency_ms", latency_ms)

        log_structured_event(
            self._logger,
            "TOOL_OUTCOME",
            f"Tool '{tool_name}' finished with status '{outcome_status}'",
            correlation_id=correlation_id,
            tool_name=tool_name,
            outcome_status=outcome_status,
            latency_ms=latency_ms,
            outcome_preview=str(safe_result)[:240],
        )
        return result
