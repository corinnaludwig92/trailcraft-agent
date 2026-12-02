"""Trail intelligence and persistent hiker expedition journal tools.

All trail records are 100% synthetic toy datasets designed for safe public demos.
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from app.config import get_settings
from app.memory.vector_store import ExpeditionVectorStore
from app.observability.tracing import traced_operation
from app.schemas.models import (
    ToolErrorResponse,
    TrailConditionReport,
    TrailConditionRequest,
)

# Strictly synthetic alpine trail catalog (no real-world or private data).
_SYNTHETIC_TRAILS: dict[str, dict[str, Any]] = {
    "silver-ridge-traverse": {
        "trail_name": "Silver Ridge Alpine Traverse",
        "region": "Silver Peaks",
        "distance_km": 34.5,
        "elevation_gain_m": 1850,
        "max_altitude_m": 3120,
        "technical_grade": "intermediate",
        "water_reliability": "abundant",
        "winter_closed": False,
        "bailout_trailhead": "Pine Hollow Trailhead (km 16.0)",
        "trail_notes": "Exposed granite ridgeline above 2,700m; well-marked cairns; bears active in lower valley.",
    },
    "cedar-basin-loop": {
        "trail_name": "Cedar Basin Subalpine Loop",
        "region": "Cedar Basin",
        "distance_km": 18.2,
        "elevation_gain_m": 640,
        "max_altitude_m": 2150,
        "technical_grade": "beginner",
        "water_reliability": "abundant",
        "winter_closed": False,
        "bailout_trailhead": "Cedar Creek Ranger Station (km 9.5)",
        "trail_notes": "Sheltered timberline trail ideal for first-time overnight backpackers; established tent pads.",
    },
    "frostbite-col-circuit": {
        "trail_name": "Frostbite Col Glacier Circuit",
        "region": "North Spire",
        "distance_km": 46.0,
        "elevation_gain_m": 2950,
        "max_altitude_m": 3890,
        "technical_grade": "alpine_expert",
        "water_reliability": "scarce",
        "winter_closed": True,
        "closure_reason": "Seasonal cornice and slab avalanche closure in effect during winter.",
        "bailout_trailhead": "North Moraine Emergency Shelter (km 21.0)",
        "trail_notes": "Requires crampons, ice axe, and crevasse rescue proficiency; meltwater snowfields only.",
    },
    "amber-pass-trek": {
        "trail_name": "Amber Pass High-Meadow Trek",
        "region": "Amber Range",
        "distance_km": 27.4,
        "elevation_gain_m": 1240,
        "max_altitude_m": 2840,
        "technical_grade": "intermediate",
        "water_reliability": "seasonal",
        "winter_closed": False,
        "bailout_trailhead": "Meadow Brook Road Crossing (km 13.0)",
        "trail_notes": "Upper creeks dry after late August; carry 3L water capacity across the pass.",
    },
}


def fetch_trail_segment_conditions(trail_id: str, season: str) -> dict[str, Any]:
    """Fetch verified synthetic trail conditions, elevation metrics, and closure status.

    Validates all inputs against ``TrailConditionRequest`` and returns a structured
    ``TrailConditionReport``. If an unknown ``trail_id`` or invalid ``season`` is
    provided, returns a guided ``ToolErrorResponse`` listing valid options so the
    agent can self-correct without crashing.

    Args:
        trail_id: Canonical hyphenated trail identifier from the synthetic catalog
            (e.g., ``"silver-ridge-traverse"``, ``"cedar-basin-loop"``,
            ``"frostbite-col-circuit"``, ``"amber-pass-trek"``).
        season: Planned hiking season. Must be one of ``"spring"``, ``"summer"``,
            ``"autumn"``, or ``"winter"``.

    Returns:
        A JSON-serializable dictionary matching ``TrailConditionReport`` on success
        (``status="ok"``), or ``ToolErrorResponse`` (``status="error"``) containing
        explicit recovery instructions on invalid arguments.
    """
    with traced_operation(
        "tool.fetch_trail_segment_conditions",
        attributes={"trail_id": trail_id, "season": season},
    ):
        try:
            req = TrailConditionRequest(
                trail_id=trail_id.strip().lower(),
                season=season.strip().lower(),  # type: ignore[arg-type]
            )
        except ValidationError as exc:
            return ToolErrorResponse(
                error_code="INVALID_TRAIL_REQUEST",
                message=f"Invalid trail condition request: {exc.errors()[0]['msg']}",
                recovery_instructions=(
                    "Normalize 'season' to one of spring/summer/autumn/winter and pass a "
                    "valid hyphenated 'trail_id' from valid_options."
                ),
                suggested_next_action="Retry fetch_trail_segment_conditions with corrected arguments.",
                valid_options=sorted(_SYNTHETIC_TRAILS.keys()),
            ).model_dump()

        record = _SYNTHETIC_TRAILS.get(req.trail_id)
        if record is None:
            return ToolErrorResponse(
                error_code="TRAIL_NOT_FOUND",
                message=f"Trail '{req.trail_id}' was not found in the synthetic alpine catalog.",
                recovery_instructions=(
                    "Select the closest matching trail_id from 'valid_options' or ask the "
                    "hiker to pick one of the supported routes."
                ),
                suggested_next_action="Retry fetch_trail_segment_conditions with a trail_id from valid_options.",
                valid_options=sorted(_SYNTHETIC_TRAILS.keys()),
            ).model_dump()

        is_closed = bool(record["winter_closed"] and req.season == "winter")
        closure_reason = record.get("closure_reason") if is_closed else None

        report = TrailConditionReport(
            trail_id=req.trail_id,
            trail_name=record["trail_name"],
            region=record["region"],
            distance_km=record["distance_km"],
            elevation_gain_m=record["elevation_gain_m"],
            max_altitude_m=record["max_altitude_m"],
            technical_grade=record["technical_grade"],
            water_reliability=record["water_reliability"],
            is_closed=is_closed,
            closure_reason=closure_reason,
            bailout_trailhead=record["bailout_trailhead"],
            trail_notes=record["trail_notes"],
        )
        return report.model_dump()


def search_hiker_expedition_journal(
    hiker_id: str,
    query: str,
    top_k: int = 5,
) -> dict[str, Any]:
    """Search a hiker's persistent expedition memory store for preferences and past trips.

    Retrieves semantically similar PII-redacted records (such as dietary restrictions,
    owned ultralight gear, altitude tolerance, and previously completed trails) from
    the persistent SQLite vector store.

    Args:
        hiker_id: Unique synthetic hiker identifier (e.g., ``"hiker-demo-01"``).
        query: Natural-language search query describing the context to recall
            (e.g., ``"dietary allergies and owned sleeping bag"``).
        top_k: Maximum number of memory records to return (between 1 and 10).

    Returns:
        A dictionary with ``status="ok"``, ``hiker_id``, ``match_count``, and
        ``memories`` list; or a guided ``ToolErrorResponse`` if inputs are invalid.
    """
    with traced_operation(
        "tool.search_hiker_expedition_journal",
        attributes={"hiker_id": hiker_id, "top_k": top_k},
    ):
        if not hiker_id or not hiker_id.strip():
            return ToolErrorResponse(
                error_code="MISSING_HIKER_ID",
                message="A non-empty hiker_id is required to search expedition memory.",
                recovery_instructions="Pass a synthetic hiker_id (e.g., 'hiker-demo-01') from session state.",
                suggested_next_action="Retry search_hiker_expedition_journal with hiker_id='hiker-demo-01'.",
            ).model_dump()

        bounded_k = max(1, min(int(top_k), 10))
        settings = get_settings()
        store = ExpeditionVectorStore(db_path=settings.memory_db_path)
        matches = store.semantic_search(
            hiker_id=hiker_id.strip(),
            query=query.strip(),
            top_k=bounded_k,
        )
        return {
            "status": "ok",
            "hiker_id": hiker_id.strip(),
            "match_count": len(matches),
            "memories": matches,
        }
