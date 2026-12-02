"""Token-budget sliding-window & summarization history compactor.

Complements Google ADK's native ``EventsCompactionConfig`` by providing deterministic
token-budget enforcement and concise summary compaction for long multi-turn
expedition planning conversations.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CompactionResult:
    """Result of compacting a conversation turn list."""

    compacted_turns: list[dict[str, str]]
    original_turn_count: int
    compacted_turn_count: int
    estimated_tokens_before: int
    estimated_tokens_after: int
    did_compact: bool


class HistoryCompactor:
    """Prevents context bloat via sliding-window retention plus rolled-up summaries."""

    def __init__(
        self,
        *,
        max_tokens: int = 16000,
        retain_recent_turns: int = 4,
    ) -> None:
        self._max_tokens = max_tokens
        self._retain_recent_turns = max(1, retain_recent_turns)

    @staticmethod
    def estimate_tokens(turns: list[dict[str, Any]]) -> int:
        """Approximate token count using the standard ~4 chars/token heuristic."""
        total_chars = sum(len(str(turn.get("content", ""))) for turn in turns)
        return max(1, total_chars // 4) if turns else 0

    def compact(self, turns: list[dict[str, str]]) -> CompactionResult:
        """Compact older conversation turns into a single structured summary turn."""
        tokens_before = self.estimate_tokens(turns)
        if tokens_before <= self._max_tokens or len(turns) <= self._retain_recent_turns:
            return CompactionResult(
                compacted_turns=list(turns),
                original_turn_count=len(turns),
                compacted_turn_count=len(turns),
                estimated_tokens_before=tokens_before,
                estimated_tokens_after=tokens_before,
                did_compact=False,
            )

        older = turns[: -self._retain_recent_turns]
        recent = turns[-self._retain_recent_turns :]

        highlights = [
            f"- [{t.get('role', 'unknown')}]: {str(t.get('content', ''))[:120].strip()}"
            for t in older
        ]
        summary_turn = {
            "role": "system",
            "content": (
                f"[Compacted Expedition History — {len(older)} earlier turns summarized]\n"
                + "\n".join(highlights[:12])
            ),
        }
        compacted = [summary_turn, *recent]
        tokens_after = self.estimate_tokens(compacted)
        return CompactionResult(
            compacted_turns=compacted,
            original_turn_count=len(turns),
            compacted_turn_count=len(compacted),
            estimated_tokens_before=tokens_before,
            estimated_tokens_after=tokens_after,
            did_compact=True,
        )
