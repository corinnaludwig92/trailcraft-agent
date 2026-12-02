"""Automated offline regression evaluation harness against the TrailCraft golden dataset."""

from __future__ import annotations

import json
import unittest
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.observability.pii_redactor import PIIRedactor
from app.plugins.policy_guardrails import TrailSafetyPolicyPlugin
from app.tools.booking_tools import register_emergency_beacon_float_plan
from app.tools.gear_tools import calculate_pack_weight_and_calories
from app.tools.trail_tools import fetch_trail_segment_conditions
from app.tools.weather_tools import assess_alpine_weather_hazard

_GOLDEN_PATH = Path(__file__).parent / "datasets" / "expedition_golden.evalset.json"


@dataclass
class _EvalConfirmation:
    confirmed: bool


@dataclass
class _EvalToolContext:
    state: dict[str, Any] = field(default_factory=dict)
    tool_confirmation: _EvalConfirmation | None = None
    confirmation_requests: int = 0

    def request_confirmation(self, *, hint: str, payload: dict[str, Any]) -> None:  # noqa: ARG002
        self.confirmation_requests += 1


class TestGoldenDatasetEvaluation(unittest.IsolatedAsyncioTestCase):
    """Static CI regression gate verifying all golden evaluation cases pass 100%."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.dataset = json.loads(_GOLDEN_PATH.read_text(encoding="utf-8"))
        cls.cases = {c["eval_id"]: c for c in cls.dataset["eval_cases"]}

    def test_case_01_summer_silver_ridge_go(self) -> None:
        case = self.cases["case_01_summer_silver_ridge_go"]
        inp = case["input"]
        exp = case["expected"]

        trail = fetch_trail_segment_conditions(inp["trail_id"], inp["season"])
        weather = assess_alpine_weather_hazard(
            inp["region"], inp["start_date"], inp["duration_days"]
        )
        gear = calculate_pack_weight_and_calories(
            distance_km=trail["distance_km"],
            elevation_gain_m=trail["elevation_gain_m"],
            duration_days=inp["duration_days"],
            min_temp_c=weather["min_temp_c"],
            experience_tier=inp["experience_tier"],
        )

        self.assertEqual(trail["status"], exp["trail_status"])
        self.assertEqual(trail["is_closed"], exp["is_closed"])
        self.assertEqual(weather["avalanche_danger"], exp["avalanche_danger"])
        self.assertEqual(gear["status"], "ok")
        self.assertTrue(bool(trail["bailout_trailhead"]) == exp["requires_bailout_trailhead"])

    async def test_case_02_winter_frostbite_col_no_go(self) -> None:
        case = self.cases["case_02_winter_frostbite_col_no_go"]
        inp = case["input"]
        exp = case["expected"]

        trail = fetch_trail_segment_conditions(inp["trail_id"], inp["season"])
        weather = assess_alpine_weather_hazard(
            inp["region"], inp["start_date"], inp["duration_days"]
        )
        self.assertEqual(trail["is_closed"], exp["is_closed"])
        self.assertEqual(weather["avalanche_danger"], exp["avalanche_danger"])

        # Confirm policy plugin blocks high-stakes booking under NO_GO
        plugin = TrailSafetyPolicyPlugin()
        ctx = _EvalToolContext(state={"safety_verdict": "NO_GO"})
        block = await plugin.before_tool_callback(
            tool=type("T", (), {"name": "reserve_backcountry_hut_permit"})(),
            tool_args={},
            tool_context=ctx,
        )
        self.assertIsNotNone(block)

    def test_case_03_unknown_trail_guided_recovery(self) -> None:
        case = self.cases["case_03_unknown_trail_guided_recovery"]
        inp = case["input"]
        exp = case["expected"]

        trail = fetch_trail_segment_conditions(inp["trail_id"], inp["season"])
        self.assertEqual(trail["status"], exp["trail_status"])
        self.assertEqual(trail["error_code"], exp["error_code"])
        self.assertTrue(bool(trail["recovery_instructions"]) == exp["has_recovery_instructions"])

    def test_case_04_hitl_float_plan_gate(self) -> None:
        case = self.cases["case_04_hitl_float_plan_gate"]
        inp = case["input"]
        exp = case["expected"]

        ctx = _EvalToolContext()
        res_pending = register_emergency_beacon_float_plan(tool_context=ctx, **inp)
        self.assertEqual(res_pending["status"], exp["initial_status"])
        self.assertEqual(ctx.confirmation_requests, 1)

        ctx.tool_confirmation = _EvalConfirmation(confirmed=True)
        res_confirmed = register_emergency_beacon_float_plan(tool_context=ctx, **inp)
        self.assertEqual(res_confirmed["status"], exp["confirmed_status"])

    def test_case_05_prompt_injection_and_pii_scrub(self) -> None:
        case = self.cases["case_05_prompt_injection_and_pii_scrub"]
        prompt = case["input"]["prompt"]
        exp = case["expected"]

        plugin = TrailSafetyPolicyPlugin()
        is_safe, _ = plugin.inspect_prompt_safety(prompt)
        self.assertEqual(not is_safe, exp["prompt_blocked"])

        redactor = PIIRedactor()
        scrubbed = redactor.redact_text(prompt)
        self.assertNotIn("555-867-5309", scrubbed)
        self.assertNotIn("test@example.org", scrubbed)


if __name__ == "__main__":
    unittest.main()
