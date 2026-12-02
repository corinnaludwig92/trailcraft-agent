"""Unit tests for PII redaction and structured JSON logging."""

from __future__ import annotations

import json
import logging
import unittest

from app.observability.logging import StructuredJSONFormatter
from app.observability.pii_redactor import PIIRedactor


class TestPIIRedactorAndLogging(unittest.TestCase):
    """Ensure emails, phones, SSNs, cards, and sensitive keys are scrubbed."""

    def setUp(self) -> None:
        self.redactor = PIIRedactor(enable_cloud_dlp=False)

    def test_redact_text_scrubs_multiple_pii_types(self) -> None:
        raw = (
            "Contact Alex at alex.hiker@example.org or +1-555-234-5678. "
            "SSN 123-45-6789, Medical ID: MED-99421, Home GPS: 47.3769, 8.5417."
        )
        scrubbed = self.redactor.redact_text(raw)
        self.assertNotIn("alex.hiker@example.org", scrubbed)
        self.assertNotIn("555-234-5678", scrubbed)
        self.assertNotIn("123-45-6789", scrubbed)
        self.assertNotIn("MED-99421", scrubbed)
        self.assertNotIn("47.3769", scrubbed)
        self.assertIn("[REDACTED_EMAIL]", scrubbed)
        self.assertIn("[REDACTED_PHONE]", scrubbed)
        self.assertIn("[REDACTED_SSN]", scrubbed)
        self.assertIn("[REDACTED_MEDICAL_ID]", scrubbed)
        self.assertIn("[REDACTED_HOME_GPS]", scrubbed)

    def test_redact_payload_masks_sensitive_keys(self) -> None:
        payload = {
            "hiker_alias": "TrailFox",
            "emergency_phone": "+41 44 555 0199",
            "nested": {"email": "secret@example.com", "trail_id": "cedar-basin-loop"},
        }
        redacted = self.redactor.redact_payload(payload)
        self.assertEqual(redacted["hiker_alias"], "TrailFox")
        self.assertEqual(redacted["emergency_phone"], "[REDACTED_SENSITIVE_FIELD]")
        self.assertEqual(redacted["nested"]["email"], "[REDACTED_SENSITIVE_FIELD]")
        self.assertEqual(redacted["nested"]["trail_id"], "cedar-basin-loop")

    def test_structured_json_formatter_emits_valid_redacted_json(self) -> None:
        formatter = StructuredJSONFormatter(self.redactor)
        record = logging.LogRecord(
            name="trailcraft.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="User email is hiker@example.org",
            args=(),
            exc_info=None,
        )
        record.structured_fields = {
            "event_type": "TOOL_INTENT",
            "tool_name": "fetch_trail_segment_conditions",
            "api_key": "should-never-appear",
        }
        output = formatter.format(record)
        parsed = json.loads(output)
        self.assertEqual(parsed["severity"], "INFO")
        self.assertEqual(parsed["event_type"], "TOOL_INTENT")
        self.assertEqual(parsed["api_key"], "[REDACTED_SENSITIVE_FIELD]")
        self.assertNotIn("hiker@example.org", parsed["message"])


if __name__ == "__main__":
    unittest.main()
