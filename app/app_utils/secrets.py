"""Secure secret injection using Google Cloud Secret Manager with ADC fallback.

Zero API keys or credentials are ever hardcoded in source files or logged.
In production on Google Cloud (Vertex AI Agent Engine / Cloud Run), secrets are
resolved dynamically from Google Cloud Secret Manager using Workload/Agent Identity.
"""

from __future__ import annotations

import os
from functools import lru_cache


class SecretManagerProvider:
    """Retrieves runtime secrets from Google Cloud Secret Manager or environment."""

    def __init__(self, project_id: str | None = None) -> None:
        self._project_id = project_id or os.getenv("GOOGLE_CLOUD_PROJECT")

    @lru_cache(maxsize=32)  # noqa: B019
    def get_secret(
        self,
        secret_id: str,
        *,
        env_fallback: str | None = None,
        version: str = "latest",
    ) -> str | None:
        """Fetch a secret value securely without logging or caching to disk.

        Args:
            secret_id: Secret name in Google Cloud Secret Manager.
            env_fallback: Optional environment variable name for local development.
            version: Secret version (defaults to ``"latest"``).

        Returns:
            The secret string if available, otherwise ``None``.
        """
        if self._project_id:
            try:
                from google.cloud import secretmanager  # type: ignore[import-untyped]

                client = secretmanager.SecretManagerServiceClient()
                name = (
                    f"projects/{self._project_id}/secrets/{secret_id}/versions/{version}"
                )
                response = client.access_secret_version(request={"name": name})
                return response.payload.data.decode("utf-8").strip()
            except Exception:
                # Fall through to local environment variable fallback if running offline.
                pass

        if env_fallback:
            value = os.getenv(env_fallback)
            return value.strip() if value else None
        return None
