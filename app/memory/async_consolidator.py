"""Non-blocking asynchronous memory consolidation worker.

Extracts durable hiker preferences (dietary restrictions, gear inventory,
altitude tolerance, past routes) in a background ``asyncio.Task`` so memory
consolidation never blocks the user-facing response latency.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

from app.memory.vector_store import ExpeditionVectorStore
from app.observability.logging import get_structured_logger, log_structured_event
from app.observability.pii_redactor import PIIRedactor
from app.observability.tracing import traced_operation


class AsyncMemoryConsolidator:
    """Schedules background memory extraction and persistence tasks."""

    _FACT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
        ("dietary", re.compile(r"(?i)\b(vegetarian|vegan|gluten[- ]free|nut allergy|lactose)\b.*")),
        ("gear", re.compile(r"(?i)\b(own|have|bring(?:ing)?)\s+(?:a\s+)?([\w\s-]{3,40}?(?:tent|bivy|sleeping bag|stove|beacon|crampons|microspikes))")),
        ("experience", re.compile(r"(?i)\b(beginner|intermediate|advanced|alpine expert|completed\s+[\w\s-]{3,35})")),
    )

    def __init__(
        self,
        vector_store: ExpeditionVectorStore,
        *,
        redactor: PIIRedactor | None = None,
    ) -> None:
        self._store = vector_store
        self._redactor = redactor or PIIRedactor()
        self._logger = get_structured_logger("trailcraft.async_memory")
        self._background_tasks: set[asyncio.Task[Any]] = set()

    def extract_durable_facts(self, conversation_text: str) -> list[tuple[str, str]]:
        """Extract structured, PII-redacted hiker facts from a conversation turn."""
        scrubbed = self._redactor.redact_text(conversation_text)
        facts: list[tuple[str, str]] = []
        for category, pattern in self._FACT_PATTERNS:
            for match in pattern.finditer(scrubbed):
                snippet = match.group(0).strip()[:160]
                if snippet:
                    facts.append((category, snippet))
        return facts

    async def consolidate_turn(
        self,
        *,
        hiker_id: str,
        conversation_text: str,
    ) -> int:
        """Run PII-safe fact extraction and persist memories asynchronously."""
        with traced_operation(
            "memory.async_consolidate",
            attributes={"hiker_id": hiker_id},
            redactor=self._redactor,
        ):
            # Offload SQLite writes to a worker thread so the event loop stays responsive.
            facts = self.extract_durable_facts(conversation_text)
            written = 0
            for category, content in facts:
                await asyncio.to_thread(
                    self._store.upsert_memory,
                    hiker_id=hiker_id,
                    category=category,
                    content=content,
                )
                written += 1

            log_structured_event(
                self._logger,
                "ASYNC_MEMORY_CONSOLIDATED",
                f"Consolidated {written} durable memory facts in background",
                hiker_id=hiker_id,
                facts_written=written,
            )
            return written

    def schedule_consolidation(
        self,
        *,
        hiker_id: str,
        conversation_text: str,
    ) -> asyncio.Task[int]:
        """Fire-and-forget background task to prevent UI/response blocking."""
        task = asyncio.create_task(
            self.consolidate_turn(
                hiker_id=hiker_id,
                conversation_text=conversation_text,
            )
        )
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)
        return task

    async def drain(self) -> None:
        """Await all pending background consolidation tasks (used in tests/shutdown)."""
        if self._background_tasks:
            await asyncio.gather(*list(self._background_tasks), return_exceptions=True)
