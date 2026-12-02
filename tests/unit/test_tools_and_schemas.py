"""Unit tests for TrailCraft tools, strict Pydantic schemas, and guided error recovery."""

from __future__ import annotations

import unittest

from app.tools.gear_tools import calculate_pack_weight_and_calories
from app.tools.trail_tools import fetch_trail_segment_conditions
from app.tools.weather_tools import assess_alpine_weather_hazard


class TestToolsAndSchemas(unittest.TestCase):
    """Verify happy paths, schema validation, and guided error recovery."""

    def test_fetch_trail_segment_conditions_happy_path(self) -> None:
        result = fetch_trail_segment_conditions("silver-ridge-traverse", "summer")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["region"], "Silver Peaks")
        self.assertFalse(result["is_closed"])
        self.assertGreater(result["distance_km"], 0)

    def test_fetch_trail_segment_conditions_winter_closure(self) -> None:
        result = fetch_trail_segment_conditions("frostbite-col-circuit", "winter")
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["is_closed"])
        self.assertIn("avalanche", result["closure_reason"].lower())

    def test_fetch_trail_segment_conditions_guided_error_recovery(self) -> None:
        result = fetch_trail_segment_conditions("unknown-peak-trail", "summer")
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error_code"], "TRAIL_NOT_FOUND")
        self.assertIn("valid_options", result)
        self.assertIn("silver-ridge-traverse", result["valid_options"])
        self.assertTrue(len(result["recovery_instructions"]) > 10)

    def test_fetch_trail_segment_conditions_invalid_season_recovery(self) -> None:
        result = fetch_trail_segment_conditions("silver-ridge-traverse", "monsoon")
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error_code"], "INVALID_TRAIL_REQUEST")
        self.assertIn("spring/summer/autumn/winter", result["recovery_instructions"])

    def test_assess_alpine_weather_hazard_cold_season(self) -> None:
        result = assess_alpine_weather_hazard("North Spire", "2026-01-15", 3)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["avalanche_danger"], "EXTREME")
        self.assertLess(result["min_temp_c"], -10.0)

    def test_assess_alpine_weather_hazard_invalid_date_recovery(self) -> None:
        result = assess_alpine_weather_hazard("Silver Peaks", "15-07-2026", 2)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error_code"], "INVALID_WEATHER_REQUEST")
        self.assertIn("YYYY-MM-DD", result["recovery_instructions"])

    def test_calculate_pack_weight_and_calories_cold_gear(self) -> None:
        result = calculate_pack_weight_and_calories(
            distance_km=34.5,
            elevation_gain_m=1850,
            duration_days=3,
            min_temp_c=-8.0,
            experience_tier="intermediate",
            dietary_preference="vegetarian",
        )
        self.assertEqual(result["status"], "ok")
        self.assertGreater(result["daily_calories_kcal"], 3000)
        self.assertTrue(
            any("avalanche" in item.lower() for item in result["mandatory_safety_items"])
        )

    def test_calculate_pack_weight_invalid_duration_recovery(self) -> None:
        result = calculate_pack_weight_and_calories(
            distance_km=10.0,
            elevation_gain_m=300,
            duration_days=30,
            min_temp_c=5.0,
        )
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error_code"], "INVALID_LOADOUT_PARAMETERS")


if __name__ == "__main__":
    unittest.main()
