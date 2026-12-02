"""Pack weight, calorie expenditure, and mandatory alpine safety gear calculator."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from app.observability.tracing import traced_operation
from app.schemas.models import (
    PackLoadoutPlan,
    PackLoadoutRequest,
    ToolErrorResponse,
)


def calculate_pack_weight_and_calories(
    distance_km: float,
    elevation_gain_m: int,
    duration_days: int,
    min_temp_c: float,
    experience_tier: str = "intermediate",
    dietary_preference: str = "standard",
) -> dict[str, Any]:
    """Calculate total pack weight, daily calorie needs, and mandatory safety gear.

    Uses deterministic backpacking physics heuristics validated by ``PackLoadoutRequest``
    to estimate base gear weight, food weight, water carry weight, and temperature-dependent
    safety equipment.

    Args:
        distance_km: Total route distance in kilometers (must be > 0 and <= 300).
        elevation_gain_m: Cumulative positive elevation gain in meters (0 to 20,000).
        duration_days: Trip duration in days (1 to 14).
        min_temp_c: Lowest forecasted overnight temperature in degrees Celsius (-45 to 45).
        experience_tier: Hiker skill tier (``"beginner"``, ``"intermediate"``,
            ``"advanced"``, or ``"alpine_expert"``).
        dietary_preference: Meal plan preference (``"standard"``, ``"vegetarian"``,
            ``"vegan"``, or ``"gluten_free"``).

    Returns:
        A dictionary matching ``PackLoadoutPlan`` (``status="ok"``) or
        ``ToolErrorResponse`` (``status="error"``) with recovery guidance.
    """
    with traced_operation(
        "tool.calculate_pack_weight_and_calories",
        attributes={
            "distance_km": distance_km,
            "elevation_gain_m": elevation_gain_m,
            "duration_days": duration_days,
            "min_temp_c": min_temp_c,
        },
    ):
        try:
            req = PackLoadoutRequest(
                distance_km=float(distance_km),
                elevation_gain_m=int(elevation_gain_m),
                duration_days=int(duration_days),
                min_temp_c=float(min_temp_c),
                experience_tier=experience_tier.strip().lower(),  # type: ignore[arg-type]
                dietary_preference=dietary_preference.strip().lower(),  # type: ignore[arg-type]
            )
        except (ValidationError, ValueError) as exc:
            return ToolErrorResponse(
                error_code="INVALID_LOADOUT_PARAMETERS",
                message=f"Invalid pack calculation parameters: {exc}",
                recovery_instructions=(
                    "Ensure distance_km > 0, elevation_gain_m >= 0, duration_days in 1..14, "
                    "experience_tier in beginner/intermediate/advanced/alpine_expert, and "
                    "dietary_preference in standard/vegetarian/vegan/gluten_free."
                ),
                suggested_next_action="Retry calculate_pack_weight_and_calories using values from route_brief and weather_brief.",
            ).model_dump()

        # Experience-adjusted base weight (kg) + cold-weather insulation penalty
        base_by_tier = {
            "beginner": 9.2,
            "intermediate": 7.6,
            "advanced": 6.4,
            "alpine_expert": 5.8,
        }
        cold_gear_kg = 2.4 if req.min_temp_c < -5 else (1.1 if req.min_temp_c < 3 else 0.0)
        base_weight_kg = round(base_by_tier[req.experience_tier] + cold_gear_kg, 2)

        # Daily calorie model: baseline 2,200 + distance & climb load + cold thermogenesis
        daily_km = req.distance_km / req.duration_days
        daily_climb_m = req.elevation_gain_m / req.duration_days
        cold_kcal = 450 if req.min_temp_c < 0 else 0
        daily_calories = int(round(2200 + (daily_km * 65) + (daily_climb_m * 0.9) + cold_kcal))
        total_calories = daily_calories * req.duration_days

        # Dehydrated backcountry food ~ 4,000 kcal/kg
        food_weight_kg = round(total_calories / 4000.0, 2)
        water_carry_kg = 2.5 if daily_km > 15 else 2.0
        total_pack_kg = round(base_weight_kg + food_weight_kg + water_carry_kg, 2)

        mandatory_items = [
            "Headlamp with spare lithium batteries",
            "Water filtration system + backup purification tablets",
            "Emergency thermal bivy & compact first-aid kit",
            "Offline topographic map & baseplate compass",
            "Leave No Trace trowel & pack-out waste bag",
        ]
        if req.min_temp_c < 2:
            mandatory_items.append("0°C-or-lower rated insulated sleeping bag & R>=4.0 pad")
        if req.min_temp_c < -5:
            mandatory_items.extend(
                [
                    "4-season storm shelter & hardshell layers",
                    "Microspikes / crampons & avalanche transceiver kit",
                ]
            )

        weight_warning = None
        if total_pack_kg > 16.0:
            weight_warning = (
                f"Total pack weight ({total_pack_kg} kg) exceeds 16 kg ergonomic guideline. "
                "Consider sharing shelter/stove weight or resupplying food mid-route without "
                "removing mandatory safety items."
            )

        plan = PackLoadoutPlan(
            base_weight_kg=base_weight_kg,
            food_weight_kg=food_weight_kg,
            water_carry_kg=water_carry_kg,
            total_pack_weight_kg=total_pack_kg,
            daily_calories_kcal=daily_calories,
            total_calories_kcal=total_calories,
            mandatory_safety_items=mandatory_items,
            weight_warning=weight_warning,
        )
        return plan.model_dump()
