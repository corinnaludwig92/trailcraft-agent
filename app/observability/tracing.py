"""OpenTelemetry distributed tracing setup for TrailCraft.

Links parent-child spans from initial user query through coordinator routing,
parallel reconnaissance sub-agents, tool execution, and async memory consolidation.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from app.config import get_settings
from app.observability.pii_redactor import PIIRedactor

_TRACING_CONFIGURED = False


class _NoOpSpan:
    """Fallback span used only if OpenTelemetry SDK is unavailable in minimal envs."""

    def set_attribute(self, key: str, value: Any) -> None:  # noqa: ARG002
        return None

    def record_exception(self, exc: BaseException) -> None:  # noqa: ARG002
        return None


class _NoOpTracer:
    """Fallback tracer used only if OpenTelemetry SDK is unavailable."""

    @contextmanager
    def start_as_current_span(self, name: str, **kwargs: Any) -> Iterator[_NoOpSpan]:  # noqa: ARG002
        yield _NoOpSpan()


def configure_tracing(service_name: str = "trailcraft-agent") -> bool:
    """Initialize OpenTelemetry ``TracerProvider`` with OTLP or Console exporter.

    Returns:
        ``True`` if OpenTelemetry SDK was configured; ``False`` if running in no-op mode.
    """
    global _TRACING_CONFIGURED
    if _TRACING_CONFIGURED:
        return True

    settings = get_settings()
    try:
        from opentelemetry import trace  # type: ignore[import-untyped]
        from opentelemetry.sdk.resources import Resource  # type: ignore[import-untyped]
        from opentelemetry.sdk.trace import TracerProvider  # type: ignore[import-untyped]
        from opentelemetry.sdk.trace.export import (  # type: ignore[import-untyped]
            BatchSpanProcessor,
            ConsoleSpanExporter,
            SimpleSpanProcessor,
        )

        resource = Resource.create(
            {
                "service.name": service_name,
                "service.version": "0.1.0",
                "deployment.environment": "production"
                if settings.gcp_project_id
                else "local",
            }
        )
        provider = TracerProvider(resource=resource)

        if settings.otel_exporter == "otlp" and settings.otel_endpoint:
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (  # type: ignore[import-untyped]
                OTLPSpanExporter,
            )

            exporter = OTLPSpanExporter(endpoint=settings.otel_endpoint)
            provider.add_span_processor(BatchSpanProcessor(exporter))
        elif settings.otel_exporter == "console":
            provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))

        trace.set_tracer_provider(provider)
        _TRACING_CONFIGURED = True
        return True
    except Exception:
        return False


def get_tracer(name: str = "trailcraft") -> Any:
    """Return an OpenTelemetry tracer (or a safe no-op tracer if SDK is missing)."""
    try:
        from opentelemetry import trace  # type: ignore[import-untyped]

        return trace.get_tracer(name)
    except Exception:
        return _NoOpTracer()


@contextmanager
def traced_operation(
    span_name: str,
    *,
    attributes: dict[str, Any] | None = None,
    redactor: PIIRedactor | None = None,
) -> Iterator[Any]:
    """Run a block inside a PII-scrubbed OpenTelemetry span."""
    tracer = get_tracer("trailcraft.operations")
    scrubber = redactor or PIIRedactor()
    with tracer.start_as_current_span(span_name) as span:
        if attributes:
            safe_attrs = scrubber.redact_payload(attributes)
            for key, value in safe_attrs.items():
                span.set_attribute(key, str(value))
        yield span
