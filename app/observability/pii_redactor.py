"""Active PII redaction pipeline for logs, traces, and persistent memory.

Supports two execution modes:
1. **Local deterministic scrubber** (always active): Regex-based redaction for
   email addresses, phone numbers, SSNs/national IDs, payment card numbers,
   exact home GPS coordinates, and explicit medical/allergy identifiers.
2. **Google Cloud Sensitive Data Protection (DLP API)** (optional production mode):
   When ``TRAILCRAFT_ENABLE_CLOUD_DLP=TRUE`` and ``GOOGLE_CLOUD_PROJECT`` is set,
   delegates additional de-identification to ``google.cloud.dlp_v2.DlpServiceClient``.
"""

from __future__ import annotations

import re
from typing import Any


class PIIRedactor:
    """Scrubs sensitive PII from strings and nested JSON-serializable structures."""

    _PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
        (
            "[REDACTED_EMAIL]",
            re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        ),
        (
            "[REDACTED_SSN]",
            re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
        ),
        (
            "[REDACTED_CARD]",
            re.compile(r"\b(?:\d[ -]*?){13,16}\b"),
        ),
        (
            "[REDACTED_PHONE]",
            re.compile(
                r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)|\d{2,4})[\s.-]\d{3,4}[\s.-]\d{3,4}(?!\w)"
            ),
        ),
        (
            "[REDACTED_HOME_GPS]",
            re.compile(
                r"(?i)\b(?:home\s+coords?|home\s+gps|residence\s+gps)\s*[:=]\s*-?\d{1,2}\.\d{3,},\s*-?\d{1,3}\.\d{3,}"
            ),
        ),
        (
            "[REDACTED_MEDICAL_ID]",
            re.compile(r"(?i)\b(?:medical\s*id|insurance\s*id|patient\s*id)\s*[:=#]?\s*[A-Z0-9-]{4,20}\b"),
        ),
    )

    _SENSITIVE_KEYS: frozenset[str] = frozenset(
        {
            "phone",
            "phone_number",
            "emergency_phone",
            "email",
            "ssn",
            "credit_card",
            "card_number",
            "api_key",
            "token",
            "password",
            "secret",
            "home_address",
            "medical_id",
        }
    )

    def __init__(
        self,
        *,
        enable_cloud_dlp: bool = False,
        gcp_project_id: str | None = None,
    ) -> None:
        self._enable_cloud_dlp = enable_cloud_dlp and bool(gcp_project_id)
        self._gcp_project_id = gcp_project_id
        self._dlp_client: Any = None

    def _scrub_with_cloud_dlp(self, text: str) -> str:
        """Optionally scrub text with Google Cloud Sensitive Data Protection (DLP)."""
        if not self._enable_cloud_dlp or not self._gcp_project_id:
            return text
        try:
            if self._dlp_client is None:
                from google.cloud import dlp_v2  # type: ignore[import-untyped]

                self._dlp_client = dlp_v2.DlpServiceClient()
            parent = f"projects/{self._gcp_project_id}/locations/global"
            inspect_config = {
                "info_types": [
                    {"name": "EMAIL_ADDRESS"},
                    {"name": "PHONE_NUMBER"},
                    {"name": "CREDIT_CARD_NUMBER"},
                    {"name": "US_SOCIAL_SECURITY_NUMBER"},
                    {"name": "STREET_ADDRESS"},
                ]
            }
            deidentify_config: dict[str, Any] = {
                "info_type_transformations": {
                    "transformations": [
                        {
                            "primitive_transformation": {
                                "replace_with_info_type_config": {}
                            }
                        }
                    ]
                }
            }
            response = self._dlp_client.deidentify_content(
                request={
                    "parent": parent,
                    "inspect_config": inspect_config,
                    "deidentify_config": deidentify_config,
                    "item": {"value": text},
                }
            )
            return str(response.item.value)
        except Exception:
            # Always fail safe: local deterministic scrubbing still runs.
            return text

    def redact_text(self, text: str) -> str:
        """Redact PII patterns from a plain string."""
        if not text:
            return text
        scrubbed = self._scrub_with_cloud_dlp(text)
        for replacement, pattern in self._PATTERNS:
            scrubbed = pattern.sub(replacement, scrubbed)
        return scrubbed

    def redact_payload(self, payload: Any) -> Any:
        """Recursively redact PII from dicts, lists, tuples, and strings."""
        if isinstance(payload, str):
            return self.redact_text(payload)
        if isinstance(payload, dict):
            redacted: dict[str, Any] = {}
            for key, value in payload.items():
                key_str = str(key)
                if key_str.lower() in self._SENSITIVE_KEYS:
                    redacted[key_str] = "[REDACTED_SENSITIVE_FIELD]"
                else:
                    redacted[key_str] = self.redact_payload(value)
            return redacted
        if isinstance(payload, list):
            return [self.redact_payload(item) for item in payload]
        if isinstance(payload, tuple):
            return tuple(self.redact_payload(item) for item in payload)
        return payload
