"""Explicit JSON schemas (Pydantic v2) for TrailCraft tool arguments, outputs, and errors.

Strict input/output schemas validate every tool call, constrain LLM outputs, and
provide deterministic, self-healing error recovery instructions.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Season = Literal["spring", "summer", "autumn", "winter"]
ExperienceTier = Literal["beginner", "intermediate", "advanced", "alpine_expert"]
AvalancheDanger = Literal["LOW", "MODERATE", "CONSIDERABLE", "HIGH", "EXTREME"]
SafetyDecision = Literal["GO", "CONDITIONAL_GO", "NO_GO"]


class ToolErrorResponse(BaseModel):
    """Guided error payload returned to the LLM for self-correction instead of crashing."""

    status: Literal["error"] = "error"
    error_code: str = Field(..., description="Machine-readable error category code.")
    message: str = Field(..., description="Clear human-readable explanation of what failed.")
    recovery_instructions: str = Field(
        ...,
        description="Explicit step-by-step guidance telling the LLM how to fix or recover.",
    )
    suggested_next_action: str = Field(
        ...,
        description="Concrete next tool call or clarifying question for the user.",
    )
    valid_options: list[str] = Field(
        default_factory=list,
        description="Optional list of valid parameter values to guide immediate retry.",
    )


class TrailConditionRequest(BaseModel):
    """Validated input schema for ``fetch_trail_segment_conditions``."""

    trail_id: str = Field(
        ...,
        min_length=3,
        max_length=64,
        description="Canonical synthetic trail identifier (e.g., 'silver-ridge-traverse').",
    )
    season: Season = Field(
        ...,
        description="Target hiking season: spring, summer, autumn, or winter.",
    )


class TrailConditionReport(BaseModel):
    """Structured output schema for ``fetch_trail_segment_conditions``."""

    status: Literal["ok"] = "ok"
    trail_id: str
    trail_name: str
    region: str
    distance_km: float = Field(..., gt=0)
    elevation_gain_m: int = Field(..., ge=0)
    max_altitude_m: int = Field(..., ge=0)
    technical_grade: ExperienceTier
    water_reliability: Literal["abundant", "seasonal", "scarce"]
    is_closed: bool
    closure_reason: str | None = None
    bailout_trailhead: str
    trail_notes: str


class WeatherHazardRequest(BaseModel):
    """Validated input schema for ``assess_alpine_weather_hazard``."""

    region: str = Field(
        ...,
        min_length=2,
        max_length=64,
        description="Synthetic alpine region name (e.g., 'Silver Peaks', 'Cedar Basin').",
    )
    start_date: str = Field(
        ...,
        description="Planned expedition start date in ISO-8601 format (YYYY-MM-DD).",
    )
    duration_days: int = Field(
        ...,
        ge=1,
        le=14,
        description="Expedition duration in days (1 to 14).",
    )

    @field_validator("start_date")
    @classmethod
    def validate_iso_date(cls, value: str) -> str:
        """Ensure start_date is a valid ISO-8601 calendar date."""
        date.fromisoformat(value)
        return value


class WeatherHazardAssessment(BaseModel):
    """Structured output schema for ``assess_alpine_weather_hazard``."""

    status: Literal["ok"] = "ok"
    region: str
    start_date: str
    duration_days: int
    min_temp_c: float
    max_temp_c: float
    max_wind_gust_kmh: int = Field(..., ge=0)
    precipitation_probability_pct: int = Field(..., ge=0, le=100)
    avalanche_danger: AvalancheDanger
    lightning_risk: Literal["low", "moderate", "high"]
    advisory_summary: str


class PackLoadoutRequest(BaseModel):
    """Validated input schema for ``calculate_pack_weight_and_calories``."""

    distance_km: float = Field(..., gt=0, le=300)
    elevation_gain_m: int = Field(..., ge=0, le=20000)
    duration_days: int = Field(..., ge=1, le=14)
    min_temp_c: float = Field(..., ge=-45, le=45)
    experience_tier: ExperienceTier
    dietary_preference: Literal["standard", "vegetarian", "vegan", "gluten_free"] = "standard"


class PackLoadoutPlan(BaseModel):
    """Structured output schema for ``calculate_pack_weight_and_calories``."""

    status: Literal["ok"] = "ok"
    base_weight_kg: float = Field(..., gt=0)
    food_weight_kg: float = Field(..., gt=0)
    water_carry_kg: float = Field(..., gt=0)
    total_pack_weight_kg: float = Field(..., gt=0)
    daily_calories_kcal: int = Field(..., gt=0)
    total_calories_kcal: int = Field(..., gt=0)
    mandatory_safety_items: list[str]
    weight_warning: str | None = None


class FloatPlanRequest(BaseModel):
    """Validated input schema for ``register_emergency_beacon_float_plan`` (HITL-gated)."""

    hiker_alias: str = Field(
        ...,
        min_length=2,
        max_length=64,
        description="Hiker display name or alias (avoid raw government IDs).",
    )
    trail_id: str = Field(..., min_length=3, max_length=64)
    start_date: str = Field(..., description="ISO-8601 start date (YYYY-MM-DD).")
    expected_return_date: str = Field(..., description="ISO-8601 return date (YYYY-MM-DD).")
    party_size: int = Field(..., ge=1, le=12)
    emergency_contact_name: str = Field(..., min_length=2, max_length=64)
    beacon_hex_id: str = Field(
        ...,
        min_length=6,
        max_length=24,
        description="Synthetic PLB/satellite beacon identifier (e.g., 'SYN-BEACON-4092').",
    )

    @field_validator("start_date", "expected_return_date")
    @classmethod
    def validate_dates(cls, value: str) -> str:
        date.fromisoformat(value)
        return value


class FloatPlanReceipt(BaseModel):
    """Structured receipt for an approved or pending SAR float plan."""

    status: Literal["confirmed", "pending_confirmation", "rejected"]
    reference_id: str | None = None
    trail_id: str
    start_date: str
    expected_return_date: str
    party_size: int
    message: str


class HutPermitRequest(BaseModel):
    """Validated input schema for ``reserve_backcountry_hut_permit`` (HITL-gated)."""

    hut_id: str = Field(..., min_length=3, max_length=64)
    check_in_date: str = Field(..., description="ISO-8601 check-in date (YYYY-MM-DD).")
    nights: int = Field(..., ge=1, le=5)
    party_size: int = Field(..., ge=1, le=8)

    @field_validator("check_in_date")
    @classmethod
    def validate_check_in(cls, value: str) -> str:
        date.fromisoformat(value)
        return value


class HutPermitReceipt(BaseModel):
    """Structured receipt for an approved or pending backcountry hut reservation."""

    status: Literal["confirmed", "pending_confirmation", "rejected"]
    permit_code: str | None = None
    hut_name: str
    check_in_date: str
    nights: int
    party_size: int
    estimated_fee_usd: float = Field(..., ge=0)
    message: str


class SafetyAuditVerdict(BaseModel):
    """Structured output schema for ``safety_auditor_agent``."""

    decision: SafetyDecision
    risk_score: int = Field(..., ge=0, le=100)
    blocking_hazards: list[str] = Field(default_factory=list)
    required_mitigations: list[str] = Field(default_factory=list)
    bailout_plan: str
    leave_no_trace_reminders: list[str] = Field(default_factory=list)
    summary: str
