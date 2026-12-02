"""TrailCraft Multi-Agent ADK Application & Orchestration Topology.

Architecture:
- ``expedition_coordinator`` (LlmAgent, ``gemini-2.5-pro``): Top-level concierge
  and router backed by a dedicated Markdown constitution.
- ``expedition_planning_pipeline`` (SequentialAgent):
  1. ``parallel_recon_stage`` (ParallelAgent):
     - ``route_scout_agent`` (LlmAgent, ``gemini-2.5-flash``)
     - ``weather_hazard_agent`` (LlmAgent, ``gemini-2.5-flash``)
  2. ``gear_quartermaster_agent`` (LlmAgent, ``gemini-2.5-flash``)
  3. ``safety_auditor_agent`` (LlmAgent, ``gemini-2.5-pro``, structured output + HITL tools)
- ``app`` (ADK ``App``): Wraps the root agent with native ``EventsCompactionConfig``,
  ``TrailSafetyPolicyPlugin``, and ``IntentOutcomePlugin``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.app_utils.secrets import SecretManagerProvider
from app.config import get_settings
from app.memory.async_consolidator import AsyncMemoryConsolidator
from app.memory.session_store import build_persistent_session_service
from app.memory.vector_store import ExpeditionVectorStore
from app.observability.intent_outcome import IntentOutcomePlugin
from app.observability.logging import get_structured_logger, log_structured_event
from app.observability.pii_redactor import PIIRedactor
from app.observability.tracing import configure_tracing
from app.plugins.policy_guardrails import TrailSafetyPolicyPlugin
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

_PROMPTS_DIR = Path(__file__).parent / "prompts"
_logger = get_structured_logger("trailcraft.agent")


def load_prompt(filename: str) -> str:
    """Load an external Markdown system prompt constitution file."""
    return (_PROMPTS_DIR / filename).read_text(encoding="utf-8").strip()


def _build_async_memory_callback(
    consolidator: AsyncMemoryConsolidator,
) -> Any:
    """Create an ADK ``after_agent_callback`` that triggers non-blocking memory consolidation."""

    async def after_agent_memory_hook(callback_context: Any) -> None:
        state = getattr(callback_context, "state", {}) or {}
        hiker_id = str(state.get("hiker_id", "hiker-demo-01"))
        latest_text = str(state.get("latest_user_message", ""))
        if latest_text:
            consolidator.schedule_consolidation(
                hiker_id=hiker_id,
                conversation_text=latest_text,
            )

    return after_agent_memory_hook


def create_trailcraft_app() -> tuple[Any, Any, AsyncMemoryConsolidator]:
    """Build and wire the full TrailCraft ADK ``App``, root agent, and memory worker.

    Returns:
        Tuple of ``(adk_app, root_agent, async_memory_consolidator)``.
    """
    from google.adk.agents import (  # type: ignore[import-untyped]
        LlmAgent,
        ParallelAgent,
        SequentialAgent,
    )
    from google.adk.apps.app import (  # type: ignore[import-untyped]
        App,
        EventsCompactionConfig,
    )

    settings = get_settings()
    configure_tracing(service_name=settings.app_name)

    # Resolve optional runtime API key securely via Secret Manager / ADC (never hardcoded)
    secrets = SecretManagerProvider(project_id=settings.gcp_project_id)
    _ = secrets.get_secret("trailcraft-genai-api-key", env_fallback="GOOGLE_API_KEY")

    redactor = PIIRedactor(
        enable_cloud_dlp=settings.enable_cloud_dlp,
        gcp_project_id=settings.gcp_project_id,
    )
    vector_store = ExpeditionVectorStore(
        db_path=settings.memory_db_path,
        redactor=redactor,
    )
    consolidator = AsyncMemoryConsolidator(
        vector_store=vector_store,
        redactor=redactor,
    )

    # Stage 1 (Parallel): Fast-tier reconnaissance sub-agents
    route_scout_agent = LlmAgent(
        name="route_scout_agent",
        model=settings.models.select_model("fast"),
        description="Retrieves synthetic trail segment conditions, elevation gain, closures, and bailout points.",
        instruction=load_prompt("route_scout.md"),
        tools=[fetch_trail_segment_conditions, search_hiker_expedition_journal],
        output_key="route_brief",
    )

    weather_hazard_agent = LlmAgent(
        name="weather_hazard_agent",
        model=settings.models.select_model("fast"),
        description="Evaluates synthetic alpine weather, temperature lows, wind gusts, and avalanche danger.",
        instruction=load_prompt("weather_hazard.md"),
        tools=[assess_alpine_weather_hazard],
        output_key="weather_brief",
    )

    parallel_recon_stage = ParallelAgent(
        name="parallel_recon_stage",
        description="Runs trail condition lookup and alpine weather hazard analysis concurrently.",
        sub_agents=[route_scout_agent, weather_hazard_agent],
    )

    # Stage 2 (Sequential): Fast-tier pack weight & calorie planner
    gear_quartermaster_agent = LlmAgent(
        name="gear_quartermaster_agent",
        model=settings.models.select_model("fast"),
        description="Computes pack weight, daily calories, and mandatory cold/alpine safety gear.",
        instruction=load_prompt("gear_quartermaster.md"),
        tools=[calculate_pack_weight_and_calories],
        output_key="gear_plan",
    )

    # Stage 3 (Sequential): Deep-reasoning Safety Auditor with HITL booking/filing tools
    safety_auditor_agent = LlmAgent(
        name="safety_auditor_agent",
        model=settings.models.select_model("reasoning"),
        description="Audits expedition safety (GO/CONDITIONAL_GO/NO_GO) and handles HITL-gated permits and SAR float plans.",
        instruction=load_prompt("safety_auditor.md"),
        tools=[
            register_emergency_beacon_float_plan,
            reserve_backcountry_hut_permit,
        ],
        output_key="safety_audit",
    )

    expedition_planning_pipeline = SequentialAgent(
        name="expedition_planning_pipeline",
        description="End-to-end sequential expedition planning pipeline: parallel recon -> gear plan -> safety audit.",
        sub_agents=[
            parallel_recon_stage,
            gear_quartermaster_agent,
            safety_auditor_agent,
        ],
    )

    # Root Coordinator Agent (Deep-reasoning tier)
    root_agent = LlmAgent(
        name="expedition_coordinator",
        model=settings.models.select_model("reasoning"),
        description="TrailCraft top-level Alpine & Backcountry Expedition Coordinator.",
        instruction=load_prompt("coordinator_constitution.md"),
        tools=[search_hiker_expedition_journal],
        sub_agents=[expedition_planning_pipeline],
        after_agent_callback=_build_async_memory_callback(consolidator),
    )

    plugins = [
        TrailSafetyPolicyPlugin(
            enable_model_armor=settings.enable_model_armor,
            redactor=redactor,
        ),
        IntentOutcomePlugin(redactor=redactor),
    ]

    adk_app = App(
        name=settings.app_name,
        root_agent=root_agent,
        plugins=plugins,
        events_compaction_config=EventsCompactionConfig(
            compaction_interval=settings.compaction_interval,
            overlap_size=settings.compaction_overlap,
        ),
    )

    log_structured_event(
        _logger,
        "APP_INITIALIZED",
        "TrailCraft ADK App initialized with multi-agent pipeline and AgentOps plugins",
        fast_model=settings.models.fast_model,
        reasoning_model=settings.models.reasoning_model,
        compaction_interval=settings.compaction_interval,
    )
    return adk_app, root_agent, consolidator


def build_runner() -> Any:
    """Create a production-ready ADK ``Runner`` with persistent ``DatabaseSessionService``."""
    from google.adk.runners import Runner  # type: ignore[import-untyped]

    adk_app, _, _ = create_trailcraft_app()
    session_service = build_persistent_session_service()
    return Runner(app=adk_app, session_service=session_service)


# Standard ADK entrypoints discovered by `adk web app` and `google-agents-cli`
app: Any
root_agent: Any
memory_consolidator: AsyncMemoryConsolidator | None
try:  # pragma: no cover - allows unit tests to import module even without google-adk installed
    app, root_agent, memory_consolidator = create_trailcraft_app()
except ImportError:
    app = None
    root_agent = None
    memory_consolidator = None
