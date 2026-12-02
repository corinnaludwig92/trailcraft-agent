"""Synthetic alpine weather and avalanche hazard assessment tool."""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import ValidationError

from app.observability.tracing import traced_operation
from app.schemas.models import (
    ToolErrorResponse,
    WeatherHazardAssessment,
    WeatherHazardRequest,
)

_SYNTHETIC_REGION_CLIMATE: dict[str, dict[str, Any]] = {
    "silver peaks": {
        "base_min_c": 2.0,
        "base_max_c": 16.0,
        "wind_kmh": 42,
        "precip_pct": 30,
        "summer_avalanche": "LOW",
        "winter_avalanche": "HIGH",
        "lightning": "moderate",
        "advisory": "Afternoon ridge winds increase after 14:00; aim to clear exposed passes before noon.",
    },
    "cedar basin": {
        "base_min_c": 7.0,
        "base_max_c": 21.0,
        "wind_kmh": 22,
        "precip_pct": 20,
        "summer_avalanche": "LOW",
        "winter_avalanche": "MODERATE",
        "lightning": "low",
        "advisory": "Mild sheltered valley conditions with light evening dew.",
    },
    "north spire": {
        "base_min_c": -6.0,
        "base_max_c": 4.0,
        "wind_kmh": 72,
        "precip_pct": 65,
        "summer_avalanche": "CONSIDERABLE",
        "winter_avalanche": "EXTREME",
        "lightning": "high",
        "advisory": "Severe alpine storm corridor; rapid whiteout and wind-slab loading likely.",
    },
    "amber range": {
        "base_min_c": 4.0,
        "base_max_c": 19.0,
        "wind_kmh": 35,
        "precip_pct": 25,
        "summer_avalanche": "LOW",
        "winter_avalanche": "CONSIDERABLE",
        "lightning": "moderate",
        "advisory": "Dry high-altitude air; strong UV exposure and cool radiational nights.",
    },
}


def assess_alpine_weather_hazard(
    region: str,
    start_date: str,
    duration_days: int,
) -> dict[str, Any]:
    """Assess synthetic alpine meteorological and avalanche hazards for a trip window.

    Validates inputs against ``WeatherHazardRequest`` and computes seasonal temperature,
    wind gust, precipitation, lightning, and avalanche danger ratings. Returns guided
    recovery instructions if the region is unrecognized or the date format is invalid.

    Args:
        region: Synthetic alpine region name (e.g., ``"Silver Peaks"``,
            ``"Cedar Basin"``, ``"North Spire"``, ``"Amber Range"``).
        start_date: Planned expedition start date in ISO-8601 format (``YYYY-MM-DD``).
        duration_days: Expedition length in days (integer between 1 and 14).

    Returns:
        A dictionary matching ``WeatherHazardAssessment`` (``status="ok"``) or
        ``ToolErrorResponse`` (``status="error"``) with recovery instructions.
    """
    with traced_operation(
        "tool.assess_alpine_weather_hazard",
        attributes={
            "region": region,
            "start_date": start_date,
            "duration_days": duration_days,
        },
    ):
        try:
            req = WeatherHazardRequest(
                region=region.strip(),
                start_date=start_date.strip(),
                duration_days=int(duration_days),
            )
        except (ValidationError, ValueError) as exc:
            return ToolErrorResponse(
                error_code="INVALID_WEATHER_REQUEST",
                message=f"Could not parse weather hazard request: {exc}",
                recovery_instructions=(
                    "Provide start_date as ISO-8601 'YYYY-MM-DD', duration_days between 1 and 14, "
                    "and a supported region from valid_options."
                ),
                suggested_next_action="Retry assess_alpine_weather_hazard with valid ISO date and region.",
                valid_options=["Silver Peaks", "Cedar Basin", "North Spire", "Amber Range"],
            ).model_dump()

        profile = _SYNTHETIC_REGION_CLIMATE.get(req.region.lower())
        if profile is None:
            return ToolErrorResponse(
                error_code="UNKNOWN_ALPINE_REGION",
                message=f"No synthetic weather station found for region '{req.region}'.",
                recovery_instructions=(
                    "Use the 'region' field returned by fetch_trail_segment_conditions "
                    "or pick from valid_options."
                ),
                suggested_next_action="Call fetch_trail_segment_conditions first to get the canonical region.",
                valid_options=["Silver Peaks", "Cedar Basin", "North Spire", "Amber Range"],
            ).model_dump()

        month = date.fromisoformat(req.start_date).month
        is_cold_season = month in {11, 12, 1, 2, 3, 4}
        temp_offset = -10.0 if is_cold_season else 0.0
        avalanche = profile["winter_avalanche"] if is_cold_season else profile["summer_avalanche"]

        assessment = WeatherHazardAssessment(
            region=req.region,
            start_date=req.start_date,
            duration_days=req.duration_days,
            min_temp_c=round(profile["base_min_c"] + temp_offset, 1),
            max_temp_c=round(profile["base_max_c"] + temp_offset, 1),
            max_wind_gust_kmh=profile["wind_kmh"] + (15 if is_cold_season else 0),
            precipitation_probability_pct=profile["precip_pct"],
            avalanche_danger=avalanche,
            lightning_risk="low" if is_cold_season else profile["lightning"],
            advisory_summary=profile["advisory"],
        )
        return assessment.model_dump()
