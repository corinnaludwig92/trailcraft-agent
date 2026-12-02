"""High-stakes backcountry registration tools gated by ADK Human-in-the-Loop confirmation.

Both ``register_emergency_beacon_float_plan`` and ``reserve_backcountry_hut_permit``
explicitly pause execution via ``tool_context.request_confirmation(...)`` before
committing any synthetic reservation or SAR filing.
"""

from __future__ import annotations

import hashlib
from typing import Any

from pydantic import ValidationError

from app.observability.logging import get_structured_logger, log_structured_event
from app.observability.tracing import traced_operation
from app.schemas.models import (
    FloatPlanReceipt,
    FloatPlanRequest,
    HutPermitReceipt,
    HutPermitRequest,
    ToolErrorResponse,
)

_logger = get_structured_logger("trailcraft.booking_tools")

_SYNTHETIC_HUTS: dict[str, dict[str, Any]] = {
    "silver-saddle-hut": {"name": "Silver Saddle Alpine Hut", "fee_per_person_night": 38.0},
    "cedar-lake-bunkhouse": {"name": "Cedar Lake Bunkhouse", "fee_per_person_night": 26.0},
    "amber-ridge-refuge": {"name": "Amber Ridge Stone Refuge", "fee_per_person_night": 32.0},
}


def register_emergency_beacon_float_plan(
    hiker_alias: str,
    trail_id: str,
    start_date: str,
    expected_return_date: str,
    party_size: int,
    emergency_contact_name: str,
    beacon_hex_id: str,
    tool_context: Any = None,
) -> dict[str, Any]:
    """Register a synthetic Search-and-Rescue (SAR) float plan with mandatory human confirmation.

    High-stakes action: pauses execution via ADK ``tool_context.request_confirmation()``
    so the hiker explicitly verifies dates, party size, and beacon ID before submission.

    Args:
        hiker_alias: Hiker display name or alias (do not pass government IDs).
        trail_id: Target canonical trail identifier (e.g., ``"silver-ridge-traverse"``).
        start_date: Planned departure date in ISO-8601 format (``YYYY-MM-DD``).
        expected_return_date: Overdue trigger return date in ISO-8601 format (``YYYY-MM-DD``).
        party_size: Number of hikers in the party (integer 1 to 12).
        emergency_contact_name: First name or alias of the emergency contact.
        beacon_hex_id: Synthetic PLB/satellite beacon identifier (e.g., ``"SYN-BEACON-4092"``).
        tool_context: ADK ``ToolContext`` injected automatically for HITL confirmation.

    Returns:
        ``FloatPlanReceipt`` dict with ``status="pending_confirmation"``, ``"confirmed"``,
        or ``"rejected"``; or ``ToolErrorResponse`` on invalid inputs.
    """
    with traced_operation(
        "tool.register_emergency_beacon_float_plan",
        attributes={"trail_id": trail_id, "party_size": party_size},
    ):
        try:
            req = FloatPlanRequest(
                hiker_alias=hiker_alias.strip(),
                trail_id=trail_id.strip().lower(),
                start_date=start_date.strip(),
                expected_return_date=expected_return_date.strip(),
                party_size=int(party_size),
                emergency_contact_name=emergency_contact_name.strip(),
                beacon_hex_id=beacon_hex_id.strip().upper(),
            )
        except (ValidationError, ValueError) as exc:
            return ToolErrorResponse(
                error_code="INVALID_FLOAT_PLAN",
                message=f"Float plan validation failed: {exc}",
                recovery_instructions=(
                    "Verify ISO-8601 dates (YYYY-MM-DD), party_size between 1 and 12, "
                    "and a synthetic beacon_hex_id of 6-24 characters."
                ),
                suggested_next_action="Ask the hiker for any missing float-plan fields and retry.",
            ).model_dump()

        if req.expected_return_date < req.start_date:
            return ToolErrorResponse(
                error_code="INVALID_DATE_RANGE",
                message="expected_return_date cannot be earlier than start_date.",
                recovery_instructions="Confirm the trip duration with the hiker and ensure expected_return_date >= start_date.",
                suggested_next_action="Retry register_emergency_beacon_float_plan with corrected dates.",
            ).model_dump()

        # Human-in-the-Loop (HITL) Confirmation Gate
        confirmation = getattr(tool_context, "tool_confirmation", None) if tool_context else None
        if confirmation is None:
            if tool_context and hasattr(tool_context, "request_confirmation"):
                tool_context.request_confirmation(
                    hint=(
                        f"Confirm filing SAR Float Plan for '{req.trail_id}' "
                        f"({req.start_date} to {req.expected_return_date}, party of {req.party_size}, "
                        f"beacon {req.beacon_hex_id}, emergency contact: {req.emergency_contact_name})?"
                    ),
                    payload={
                        "action": "register_emergency_beacon_float_plan",
                        "trail_id": req.trail_id,
                        "start_date": req.start_date,
                        "expected_return_date": req.expected_return_date,
                        "party_size": req.party_size,
                        "beacon_hex_id": req.beacon_hex_id,
                    },
                )
            log_structured_event(
                _logger,
                "HITL_CONFIRMATION_REQUESTED",
                "Paused SAR float plan filing awaiting explicit human confirmation",
                trail_id=req.trail_id,
                party_size=req.party_size,
            )
            return FloatPlanReceipt(
                status="pending_confirmation",
                trail_id=req.trail_id,
                start_date=req.start_date,
                expected_return_date=req.expected_return_date,
                party_size=req.party_size,
                message=(
                    "Human confirmation required before filing this emergency float plan. "
                    "Please review the summary and approve or reject."
                ),
            ).model_dump()

        if not getattr(confirmation, "confirmed", False):
            return FloatPlanReceipt(
                status="rejected",
                trail_id=req.trail_id,
                start_date=req.start_date,
                expected_return_date=req.expected_return_date,
                party_size=req.party_size,
                message="Float plan filing cancelled by hiker.",
            ).model_dump()

        digest = hashlib.sha256(
            f"{req.hiker_alias}:{req.trail_id}:{req.start_date}:{req.beacon_hex_id}".encode()
        ).hexdigest()[:8].upper()
        reference_id = f"SYN-SAR-{digest}"

        log_structured_event(
            _logger,
            "FLOAT_PLAN_CONFIRMED",
            f"Synthetic SAR float plan registered with reference {reference_id}",
            reference_id=reference_id,
            trail_id=req.trail_id,
        )
        return FloatPlanReceipt(
            status="confirmed",
            reference_id=reference_id,
            trail_id=req.trail_id,
            start_date=req.start_date,
            expected_return_date=req.expected_return_date,
            party_size=req.party_size,
            message=f"Synthetic SAR float plan confirmed (Reference: {reference_id}).",
        ).model_dump()


def reserve_backcountry_hut_permit(
    hut_id: str,
    check_in_date: str,
    nights: int,
    party_size: int,
    tool_context: Any = None,
) -> dict[str, Any]:
    """Reserve a synthetic backcountry alpine hut permit with mandatory human confirmation.

    High-stakes action: calculates estimated permit fees and pauses via ADK
    ``tool_context.request_confirmation()`` before committing the reservation.

    Args:
        hut_id: Canonical synthetic hut ID (``"silver-saddle-hut"``,
            ``"cedar-lake-bunkhouse"``, or ``"amber-ridge-refuge"``).
        check_in_date: Check-in date in ISO-8601 format (``YYYY-MM-DD``).
        nights: Number of consecutive nights (integer 1 to 5).
        party_size: Number of hikers requiring bunks (integer 1 to 8).
        tool_context: ADK ``ToolContext`` injected automatically for HITL confirmation.

    Returns:
        ``HutPermitReceipt`` dict with ``status="pending_confirmation"``, ``"confirmed"``,
        or ``"rejected"``; or ``ToolErrorResponse`` on invalid inputs.
    """
    with traced_operation(
        "tool.reserve_backcountry_hut_permit",
        attributes={"hut_id": hut_id, "nights": nights, "party_size": party_size},
    ):
        try:
            req = HutPermitRequest(
                hut_id=hut_id.strip().lower(),
                check_in_date=check_in_date.strip(),
                nights=int(nights),
                party_size=int(party_size),
            )
        except (ValidationError, ValueError) as exc:
            return ToolErrorResponse(
                error_code="INVALID_HUT_PERMIT_REQUEST",
                message=f"Hut permit validation failed: {exc}",
                recovery_instructions=(
                    "Pass a valid hut_id from valid_options, ISO-8601 check_in_date, "
                    "nights between 1 and 5, and party_size between 1 and 8."
                ),
                suggested_next_action="Retry reserve_backcountry_hut_permit with corrected parameters.",
                valid_options=sorted(_SYNTHETIC_HUTS.keys()),
            ).model_dump()

        hut = _SYNTHETIC_HUTS.get(req.hut_id)
        if hut is None:
            return ToolErrorResponse(
                error_code="HUT_NOT_FOUND",
                message=f"Backcountry hut '{req.hut_id}' does not exist in the synthetic catalog.",
                recovery_instructions="Select a supported hut_id from valid_options.",
                suggested_next_action="Retry reserve_backcountry_hut_permit using a valid hut_id.",
                valid_options=sorted(_SYNTHETIC_HUTS.keys()),
            ).model_dump()

        estimated_fee = round(hut["fee_per_person_night"] * req.nights * req.party_size, 2)

        confirmation = getattr(tool_context, "tool_confirmation", None) if tool_context else None
        if confirmation is None:
            if tool_context and hasattr(tool_context, "request_confirmation"):
                tool_context.request_confirmation(
                    hint=(
                        f"Approve synthetic hut permit at {hut['name']} starting {req.check_in_date} "
                        f"for {req.nights} night(s), party of {req.party_size} "
                        f"(estimated fee: ${estimated_fee:.2f} USD)?"
                    ),
                    payload={
                        "action": "reserve_backcountry_hut_permit",
                        "hut_id": req.hut_id,
                        "check_in_date": req.check_in_date,
                        "nights": req.nights,
                        "party_size": req.party_size,
                        "estimated_fee_usd": estimated_fee,
                    },
                )
            log_structured_event(
                _logger,
                "HITL_CONFIRMATION_REQUESTED",
                "Paused hut permit reservation awaiting explicit human confirmation",
                hut_id=req.hut_id,
                estimated_fee_usd=estimated_fee,
            )
            return HutPermitReceipt(
                status="pending_confirmation",
                hut_name=hut["name"],
                check_in_date=req.check_in_date,
                nights=req.nights,
                party_size=req.party_size,
                estimated_fee_usd=estimated_fee,
                message=(
                    f"Human confirmation required before committing ${estimated_fee:.2f} USD "
                    f"for {hut['name']}."
                ),
            ).model_dump()

        if not getattr(confirmation, "confirmed", False):
            return HutPermitReceipt(
                status="rejected",
                hut_name=hut["name"],
                check_in_date=req.check_in_date,
                nights=req.nights,
                party_size=req.party_size,
                estimated_fee_usd=estimated_fee,
                message="Backcountry hut permit reservation cancelled by hiker.",
            ).model_dump()

        digest = hashlib.sha256(
            f"{req.hut_id}:{req.check_in_date}:{req.party_size}".encode()
        ).hexdigest()[:8].upper()
        permit_code = f"SYN-HUT-{digest}"

        log_structured_event(
            _logger,
            "HUT_PERMIT_CONFIRMED",
            f"Synthetic hut permit confirmed with code {permit_code}",
            permit_code=permit_code,
            hut_id=req.hut_id,
        )
        return HutPermitReceipt(
            status="confirmed",
            permit_code=permit_code,
            hut_name=hut["name"],
            check_in_date=req.check_in_date,
            nights=req.nights,
            party_size=req.party_size,
            estimated_fee_usd=estimated_fee,
            message=f"Synthetic hut permit confirmed (Permit Code: {permit_code}).",
        ).model_dump()
