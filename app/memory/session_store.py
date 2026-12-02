"""Persistent ADK session service factory.

Uses ``google.adk.sessions.DatabaseSessionService`` backed by SQLite locally
(persisting conversational state across restarts and HITL pauses) and supports
Cloud SQL (PostgreSQL) or Vertex AI Agent Engine session backends via env vars.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.config import get_settings
from app.observability.logging import get_structured_logger, log_structured_event

_logger = get_structured_logger("trailcraft.session_store")


def build_persistent_session_service(db_url: str | None = None) -> Any:
    """Create a persistent ADK ``DatabaseSessionService`` instance.

    Args:
        db_url: Optional SQLAlchemy database URL. Defaults to
            ``TRAILCRAFT_SESSION_DB_URL`` (SQLite file under ``.trailcraft_data/``).

    Returns:
        Configured ADK ``DatabaseSessionService`` (or falls back to
        ``InMemorySessionService`` only if database driver is unavailable).
    """
    settings = get_settings()
    resolved_url = db_url or settings.session_db_url

    if resolved_url.startswith("sqlite"):
        # Ensure parent directory exists for local SQLite persistence
        raw_path = resolved_url.split("///")[-1]
        if raw_path and raw_path != ":memory:":
            Path(raw_path).parent.mkdir(parents=True, exist_ok=True)

    try:
        from google.adk.sessions import DatabaseSessionService  # type: ignore[import-untyped]

        service = DatabaseSessionService(db_url=resolved_url)
        log_structured_event(
            _logger,
            "SESSION_STORE_READY",
            "Initialized persistent DatabaseSessionService",
            backend="DatabaseSessionService",
            is_sqlite=resolved_url.startswith("sqlite"),
        )
        return service
    except Exception as exc:
        from google.adk.sessions import InMemorySessionService  # type: ignore[import-untyped]

        log_structured_event(
            _logger,
            "SESSION_STORE_FALLBACK",
            f"Falling back to InMemorySessionService: {exc}",
            backend="InMemorySessionService",
        )
        return InMemorySessionService()
