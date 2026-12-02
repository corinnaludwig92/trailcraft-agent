"""Domain-specific, schema-validated tools for TrailCraft."""

from app.tools.booking_tools import (
    register_emergency_beacon_float_plan,
    reserve_backcountry_hut_permit,
)
from app.tools.gear_tools import calculate_pack_weight_and_calories
from app.tools.trail_tools import (
    fetch_trail_segment_conditions,
    search_hiker_expedition_journal,
)
from app.tools.weather_tools import assess_alpine_weather_hazard

__all__ = [
    "assess_alpine_weather_hazard",
    "calculate_pack_weight_and_calories",
    "fetch_trail_segment_conditions",
    "register_emergency_beacon_float_plan",
    "reserve_backcountry_hut_permit",
    "search_hiker_expedition_journal",
]
