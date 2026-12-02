"""Unit tests for persistent vector memory, async consolidation, and history compaction."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.app_utils.compaction import HistoryCompactor
from app.config import ModelRoutingConfig
from app.memory.async_consolidator import AsyncMemoryConsolidator
from app.memory.vector_store import ExpeditionVectorStore


class TestMemoryAndCompaction(unittest.IsolatedAsyncioTestCase):
    """Verify persistent SQLite vector recall, async memory writes, and compaction."""

    async def test_async_memory_consolidator_persists_redacted_facts(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "memory.db"
            store = ExpeditionVectorStore(db_path=db_path)
            consolidator = AsyncMemoryConsolidator(vector_store=store)

            task = consolidator.schedule_consolidation(
                hiker_id="hiker-test-99",
                conversation_text=(
                    "I am vegetarian and I own a lightweight 3-season tent. "
                    "My email is hiker99@example.org."
                ),
            )
            written = await task
            await consolidator.drain()

            self.assertGreaterEqual(written, 2)
            results = store.semantic_search(
                hiker_id="hiker-test-99",
                query="vegetarian dietary tent",
                top_k=5,
            )
            self.assertGreaterEqual(len(results), 1)
            for item in results:
                self.assertNotIn("hiker99@example.org", item["content"])

    def test_history_compactor_reduces_token_footprint(self) -> None:
        compactor = HistoryCompactor(max_tokens=50, retain_recent_turns=2)
        turns = [
            {"role": "user", "content": f"Turn {i}: Planning details for Silver Ridge traverse " * 4}
            for i in range(10)
        ]
        res = compactor.compact(turns)
        self.assertTrue(res.did_compact)
        self.assertEqual(res.compacted_turn_count, 3)  # 1 summary + 2 recent
        self.assertLess(res.estimated_tokens_after, res.estimated_tokens_before)
        self.assertIn("Compacted Expedition History", res.compacted_turns[0]["content"])

    def test_strategic_model_routing_tiers(self) -> None:
        routing = ModelRoutingConfig(
            fast_model="gemini-2.5-flash",
            reasoning_model="gemini-2.5-pro",
        )
        self.assertEqual(routing.select_model("fast"), "gemini-2.5-flash")
        self.assertEqual(routing.select_model("reasoning"), "gemini-2.5-pro")


if __name__ == "__main__":
    unittest.main()
