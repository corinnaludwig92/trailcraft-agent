"""Persistent SQLite semantic vector store for hiker preferences & expedition memory.

Stores PII-redacted hiker facts, past completed trails, and gear ownership in a
persistent SQLite database with deterministic lightweight vector embeddings for
cosine-similarity semantic retrieval. In Google Cloud deployments, can be wired
to Vertex AI Search / Memory Bank via the ``VertexAISearchMemoryAdapter`` hook.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.observability.pii_redactor import PIIRedactor
from app.observability.tracing import traced_operation


def _compute_embedding(text: str, dims: int = 64) -> list[float]:
    """Compute a deterministic L2-normalized bag-of-trigrams vector embedding."""
    vec = [0.0] * dims
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    if not tokens:
        return vec
    for token in tokens:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:2], "big") % dims
        sign = 1.0 if (digest[2] % 2 == 0) else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=False))


class ExpeditionVectorStore:
    """Persistent SQLite-backed vector store with active PII redaction on write."""

    def __init__(
        self,
        db_path: Path | str = Path("./.trailcraft_data/expedition_memory.db"),
        *,
        redactor: PIIRedactor | None = None,
    ) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._redactor = redactor or PIIRedactor()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._db_path)

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS expedition_memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    hiker_id TEXT NOT NULL,
                    category TEXT NOT NULL,
                    content TEXT NOT NULL,
                    embedding_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_expedition_memories_hiker
                ON expedition_memories (hiker_id)
                """
            )

    def upsert_memory(
        self,
        *,
        hiker_id: str,
        category: str,
        content: str,
    ) -> int:
        """Scrub PII and persist a semantic memory entry to SQLite."""
        with traced_operation(
            "memory.vector_store.upsert",
            attributes={"hiker_id": hiker_id, "category": category},
            redactor=self._redactor,
        ):
            clean_content = self._redactor.redact_text(content).strip()
            embedding = _compute_embedding(clean_content)
            created_at = datetime.now(timezone.utc).isoformat()
            with self._connect() as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO expedition_memories
                        (hiker_id, category, content, embedding_json, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        hiker_id,
                        category,
                        clean_content,
                        json.dumps(embedding),
                        created_at,
                    ),
                )
                return int(cursor.lastrowid or 0)

    def semantic_search(
        self,
        *,
        hiker_id: str,
        query: str,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        """Retrieve the top-k most semantically relevant memories for a hiker."""
        with traced_operation(
            "memory.vector_store.search",
            attributes={"hiker_id": hiker_id, "top_k": top_k},
            redactor=self._redactor,
        ):
            query_vec = _compute_embedding(query)
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT id, category, content, embedding_json, created_at
                    FROM expedition_memories
                    WHERE hiker_id = ?
                    """,
                    (hiker_id,),
                ).fetchall()

            scored: list[tuple[float, dict[str, Any]]] = []
            for row_id, category, content, emb_json, created_at in rows:
                emb = json.loads(emb_json)
                score = _cosine_similarity(query_vec, emb)
                scored.append(
                    (
                        score,
                        {
                            "id": row_id,
                            "category": category,
                            "content": content,
                            "similarity_score": round(score, 4),
                            "created_at": created_at,
                        },
                    )
                )
            scored.sort(key=lambda pair: pair[0], reverse=True)
            return [item for _, item in scored[:top_k]]
