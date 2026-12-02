"""Centralized configuration and strategic model routing for TrailCraft.

All secrets are retrieved via Google Cloud Secret Manager (or ADC in local dev)
via ``app.app_utils.secrets`` — never hardcoded in source code.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class ModelRoutingConfig:
    """Strategic model routing table separating low-latency vs. deep-reasoning tasks.

    - ``fast_model`` (default: ``gemini-2.5-flash``): Used for high-speed parallel
      reconnaissance (trail lookup, weather hazard lookup), gear/calorie calculation,
      history compaction summarization, and async background memory extraction.
    - ``reasoning_model`` (default: ``gemini-2.5-pro``): Used for complex multi-step
      coordination, alpine safety auditing, and synthesis across conflicting constraints.
    """

    fast_model: str = field(
        default_factory=lambda: os.getenv("TRAILCRAFT_FAST_MODEL", "gemini-2.5-flash")
    )
    reasoning_model: str = field(
        default_factory=lambda: os.getenv("TRAILCRAFT_REASONING_MODEL", "gemini-2.5-pro")
    )

    def select_model(self, task_tier: str) -> str:
        """Select the optimal model for a given task complexity tier.

        Args:
            task_tier: Either ``"fast"`` (extraction, lookup, math, compaction) or
                ``"reasoning"`` (orchestration, safety audit, conflict resolution).

        Returns:
            Model identifier string for Google ADK / GenAI SDK.
        """
        if task_tier == "reasoning":
            return self.reasoning_model
        return self.fast_model


@dataclass(frozen=True)
class TrailCraftSettings:
    """Application-wide runtime settings loaded from environment variables."""

    app_name: str = "trailcraft_expedition_concierge"
    models: ModelRoutingConfig = field(default_factory=ModelRoutingConfig)

    # Persistent session & memory paths
    session_db_url: str = field(
        default_factory=lambda: os.getenv(
            "TRAILCRAFT_SESSION_DB_URL",
            "sqlite+aiosqlite:///./.trailcraft_data/sessions.db",
        )
    )
    memory_db_path: Path = field(
        default_factory=lambda: Path(
            os.getenv("TRAILCRAFT_MEMORY_DB_PATH", "./.trailcraft_data/expedition_memory.db")
        )
    )

    # Context compaction settings
    compaction_interval: int = field(
        default_factory=lambda: int(os.getenv("TRAILCRAFT_COMPACTION_INTERVAL", "4"))
    )
    compaction_overlap: int = field(
        default_factory=lambda: int(os.getenv("TRAILCRAFT_COMPACTION_OVERLAP", "1"))
    )
    max_context_tokens: int = field(
        default_factory=lambda: int(os.getenv("TRAILCRAFT_MAX_CONTEXT_TOKENS", "16000"))
    )

    # Observability, PII redaction, and cloud guardrails
    log_level: str = field(
        default_factory=lambda: os.getenv("TRAILCRAFT_LOG_LEVEL", "INFO")
    )
    otel_exporter: str = field(
        default_factory=lambda: os.getenv("TRAILCRAFT_OTEL_EXPORTER", "console")
    )
    otel_endpoint: str | None = field(
        default_factory=lambda: os.getenv("TRAILCRAFT_OTEL_ENDPOINT")
    )
    enable_cloud_dlp: bool = field(
        default_factory=lambda: os.getenv("TRAILCRAFT_ENABLE_CLOUD_DLP", "FALSE").upper()
        == "TRUE"
    )
    enable_model_armor: bool = field(
        default_factory=lambda: os.getenv("TRAILCRAFT_ENABLE_MODEL_ARMOR", "FALSE").upper()
        == "TRUE"
    )
    gcp_project_id: str | None = field(
        default_factory=lambda: os.getenv("GOOGLE_CLOUD_PROJECT")
    )
    gcp_location: str = field(
        default_factory=lambda: os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    )


def get_settings() -> TrailCraftSettings:
    """Return a fresh ``TrailCraftSettings`` instance reflecting current env vars."""
    return TrailCraftSettings()
