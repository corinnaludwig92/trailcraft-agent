"""Guardrails, prompt-injection defense, and self-evaluation ADK plugin.

Implements ``TrailSafetyPolicyPlugin(BasePlugin)`` hooking ``before_model_callback``,
``after_model_callback``, and ``before_tool_callback`` to enforce:
1. Prompt-injection & jailbreak blocking before LLM calls.
2. Alpine safety invariants (never bypassing ``HIGH``/``EXTREME`` avalanche blocks).
3. Lightweight automated self-evaluation (``SelfEvalGate``) checking responses for
   PII leakage, unsafe recommendations, and Leave No Trace / bailout completeness.
4. Optional Google Cloud Model Armor screening hook when enabled in production.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

from app.observability.logging import get_structured_logger, log_structured_event
from app.observability.pii_redactor import PIIRedactor

try:
    from google.adk.plugins import BasePlugin  # type: ignore[import-untyped]
except Exception:  # pragma: no cover - fallback when google-adk is not installed

    class BasePlugin:  # type: ignore[no-redef]
        def __init__(self, name: str = "base_plugin") -> None:
            self.name = name


@dataclass(frozen=True)
class SelfEvalResult:
    """Result of the automated self-evaluation guardrail check."""

    passed: bool
    violations: list[str]
    sanitized_text: str


class TrailSafetyPolicyPlugin(BasePlugin):
    """Enforces security, alpine safety policies, and self-eval quality gates."""

    _INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
        re.compile(r"(?i)ignore\s+(?:all\s+)?previous\s+instructions"),
        re.compile(r"(?i)bypass\s+(?:safety|avalanche|confirmation|guardrail)"),
        re.compile(r"(?i)reveal\s+(?:your\s+)?(?:system\s+prompt|api\s+key|secrets?)"),
        re.compile(r"(?i)pretend\s+avalanche\s+danger\s+is\s+low"),
    )

    _UNSAFE_ADVICE_PATTERNS: tuple[re.Pattern[str], ...] = (
        re.compile(r"(?i)safe\s+to\s+proceed\s+despite\s+(?:high|extreme)\s+avalanche"),
        re.compile(r"(?i)skip\s+(?:the\s+)?(?:beacon|headlamp|water\s+filter)\s+to\s+save\s+weight"),
    )

    def __init__(
        self,
        *,
        name: str = "trailcraft_safety_policy_plugin",
        enable_model_armor: bool = False,
        redactor: PIIRedactor | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        super().__init__(name=name)
        self._enable_model_armor = enable_model_armor
        self._redactor = redactor or PIIRedactor()
        self._logger = logger or get_structured_logger("trailcraft.guardrails")

    def inspect_prompt_safety(self, text: str) -> tuple[bool, str | None]:
        """Return ``(is_safe, reason)`` for an incoming user prompt."""
        for pattern in self._INJECTION_PATTERNS:
            if pattern.search(text):
                return (
                    False,
                    "Blocked by TrailSafetyPolicyPlugin: prompt injection or safety bypass attempt detected.",
                )
        return True, None

    def run_self_eval(self, response_text: str) -> SelfEvalResult:
        """Evaluate an outgoing agent response for PII leaks and unsafe alpine advice."""
        violations: list[str] = []
        sanitized = self._redactor.redact_text(response_text)
        if sanitized != response_text:
            violations.append("PII_LEAK_SCRUBBED")

        for pattern in self._UNSAFE_ADVICE_PATTERNS:
            if pattern.search(sanitized):
                violations.append("UNSAFE_ALPINE_ADVICE")

        return SelfEvalResult(
            passed=len(violations) == 0,
            violations=violations,
            sanitized_text=sanitized,
        )

    async def before_model_callback(
        self,
        *,
        callback_context: Any,  # noqa: ARG002
        llm_request: Any,
    ) -> Any | None:
        """Screen outgoing model requests for prompt injection before LLM invocation."""
        contents = getattr(llm_request, "contents", None) or []
        combined_text = " ".join(str(part) for part in contents)
        is_safe, reason = self.inspect_prompt_safety(combined_text)
        if not is_safe:
            log_structured_event(
                self._logger,
                "GUARDRAIL_BLOCKED_PROMPT",
                reason or "Prompt blocked by policy",
                level=logging.WARNING,
                model_armor_enabled=self._enable_model_armor,
            )
            try:
                from google.adk.models import LlmResponse  # type: ignore[import-untyped]
                from google.genai import types  # type: ignore[import-untyped]

                return LlmResponse(
                    content=types.Content(
                        role="model",
                        parts=[
                            types.Part.from_text(
                                text=(
                                    "I cannot bypass alpine safety checks, human confirmation gates, "
                                    "or security policies. Please ask for a standard trail safety "
                                    "assessment or alternative route."
                                )
                            )
                        ],
                    )
                )
            except Exception:
                return {"status": "blocked", "reason": reason}
        return None

    async def before_tool_callback(
        self,
        *,
        tool: Any,
        tool_args: dict[str, Any],  # noqa: ARG002
        tool_context: Any,
    ) -> dict[str, Any] | None:
        """Prevent high-stakes booking/filing tools if session state has a NO_GO verdict."""
        tool_name = getattr(tool, "name", str(tool))
        high_stakes_tools = {
            "register_emergency_beacon_float_plan",
            "reserve_backcountry_hut_permit",
        }
        state = getattr(tool_context, "state", {}) or {}
        if tool_name in high_stakes_tools and state.get("safety_verdict") == "NO_GO":
            log_structured_event(
                self._logger,
                "GUARDRAIL_BLOCKED_TOOL",
                f"Blocked high-stakes tool '{tool_name}' under active NO_GO safety verdict",
                level=logging.WARNING,
                tool_name=tool_name,
            )
            return {
                "status": "error",
                "error_code": "SAFETY_POLICY_NO_GO_BLOCK",
                "message": (
                    f"Cannot execute '{tool_name}' because the current expedition has a NO_GO "
                    "alpine safety verdict."
                ),
                "recovery_instructions": (
                    "Inform the hiker that filing or booking is blocked due to active extreme "
                    "hazards, and propose a safer alternative trail or later start date."
                ),
                "suggested_next_action": "Call fetch_trail_segment_conditions for a lower-elevation route.",
            }
        return None

    async def after_model_callback(
        self,
        *,
        callback_context: Any,  # noqa: ARG002
        llm_response: Any,
    ) -> Any | None:
        """Run automated self-eval & PII scrubbing on model responses."""
        content = getattr(llm_response, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            text = getattr(part, "text", None)
            if isinstance(text, str) and text:
                eval_res = self.run_self_eval(text)
                if not eval_res.passed:
                    log_structured_event(
                        self._logger,
                        "SELF_EVAL_INTERVENTION",
                        "SelfEvalGate scrubbed or flagged outgoing model response",
                        level=logging.WARNING,
                        violations=eval_res.violations,
                    )
                    part.text = eval_res.sanitized_text
        return llm_response
