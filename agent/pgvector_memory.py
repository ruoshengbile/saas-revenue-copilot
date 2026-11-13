#!/usr/bin/env python3
"""Optional user-scoped pgvector retrieval for long-term memory."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from typing import Any, Callable


DEFAULT_EMBEDDING_DIMENSIONS = 1536


@dataclass(frozen=True)
class PgVectorConfig:
    """PostgreSQL connection and retrieval limits."""

    dsn: str = field(repr=False)
    embedding_dimensions: int = DEFAULT_EMBEDDING_DIMENSIONS
    table_name: str = "user_memories"
    top_k: int = 5

    def __post_init__(self) -> None:
        """Validate configuration before opening a connection."""
        if not self.dsn.strip():
            raise ValueError("pgvector DSN must not be empty")
        if self.embedding_dimensions < 1:
            raise ValueError("embedding_dimensions must be positive")
        if not 1 <= self.top_k <= 50:
            raise ValueError("top_k must be between 1 and 50")
        if not self.table_name.replace("_", "").isalnum():
            raise ValueError("table_name must be a simple SQL identifier")


@dataclass(frozen=True)
class PgVectorHit:
    """One similarity-ranked user memory."""

    memory_id: str
    category: str
    content: str
    similarity: float

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-safe retrieval hit."""
        return {
            "memory_id": self.memory_id,
            "category": self.category,
            "content": self.content,
            "similarity": round(self.similarity, 6),
        }


class PgVectorMemoryStore:
    """Thin pgvector adapter that always scopes retrieval by user_id."""

    def __init__(
        self,
        config: PgVectorConfig,
        *,
        connection_factory: Callable[[str], Any] | None = None,
    ) -> None:
        """Store the connection factory for later retrieval calls."""
        self.config = config
        self._connection_factory = connection_factory or self._default_connection

    @staticmethod
    def _default_connection(dsn: str) -> Any:
        """Open a psycopg connection when the optional runtime is installed."""
        try:
            import psycopg
        except ImportError as error:
            raise RuntimeError(
                "psycopg is not installed; install optional PostgreSQL dependencies"
            ) from error
        return psycopg.connect(dsn)

    @classmethod
    def from_env(cls) -> "PgVectorMemoryStore | None":
        """Create the store only when a PostgreSQL DSN is configured."""
        dsn = os.getenv("SAAS_PGVECTOR_DSN", "").strip()
        if not dsn:
            return None
        return cls(
            PgVectorConfig(
                dsn=dsn,
                embedding_dimensions=int(
                    os.getenv(
                        "SAAS_PGVECTOR_DIMENSIONS",
                        str(DEFAULT_EMBEDDING_DIMENSIONS),
                    )
                ),
                top_k=int(os.getenv("SAAS_PGVECTOR_TOP_K", "5")),
            )
        )

    def _embedding_literal(self, embedding: list[float]) -> str:
        """Validate an embedding and serialize it for a vector cast."""
        if len(embedding) != self.config.embedding_dimensions:
            raise ValueError(
                "embedding dimension mismatch: "
                f"expected {self.config.embedding_dimensions}, got {len(embedding)}"
            )
        values = [float(value) for value in embedding]
        if not all(math.isfinite(value) for value in values):
            raise ValueError("embedding values must be finite")
        return "[" + ",".join(f"{value:.8g}" for value in values) + "]"

    def upsert(
        self,
        *,
        user_id: str,
        memory_id: str,
        category: str,
        content: str,
        embedding: list[float],
    ) -> None:
        """Insert or update one user-scoped memory embedding."""
        if not user_id.strip() or not memory_id.strip() or not content.strip():
            raise ValueError("user_id, memory_id and content are required")
        vector = self._embedding_literal(embedding)
        sql = f"""
        INSERT INTO {self.config.table_name}
            (memory_id, user_id, category, content, embedding)
        VALUES (%s, %s, %s, %s, %s::vector)
        ON CONFLICT (memory_id) DO UPDATE SET
            user_id = EXCLUDED.user_id,
            category = EXCLUDED.category,
            content = EXCLUDED.content,
            embedding = EXCLUDED.embedding,
            updated_at = NOW()
        """
        connection = self._connection_factory(self.config.dsn)
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    sql,
                    (memory_id, user_id, category, content, vector),
                )
            connection.commit()
        finally:
            connection.close()

    def search(
        self,
        *,
        user_id: str,
        query_embedding: list[float],
        limit: int | None = None,
    ) -> list[PgVectorHit]:
        """Retrieve only memories owned by one user, ranked by cosine distance."""
        if not user_id.strip():
            raise ValueError("user_id is required")
        result_limit = limit or self.config.top_k
        if not 1 <= result_limit <= 50:
            raise ValueError("limit must be between 1 and 50")
        vector = self._embedding_literal(query_embedding)
        sql = f"""
        SELECT memory_id, category, content,
               1 - (embedding <=> %s::vector) AS similarity
        FROM {self.config.table_name}
        WHERE user_id = %s
        ORDER BY embedding <=> %s::vector
        LIMIT %s
        """
        connection = self._connection_factory(self.config.dsn)
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    sql,
                    (vector, user_id, vector, result_limit),
                )
                rows = cursor.fetchall()
        finally:
            connection.close()
        return [
            PgVectorHit(
                memory_id=str(memory_id),
                category=str(category),
                content=str(content),
                similarity=float(similarity),
            )
            for memory_id, category, content, similarity in rows
        ]

    def context_for(
        self,
        *,
        user_id: str,
        query_embedding: list[float],
        limit: int | None = None,
        max_chars: int = 1500,
    ) -> str:
        """Render bounded retrieved memories as lower-priority context."""
        hits = self.search(
            user_id=user_id,
            query_embedding=query_embedding,
            limit=limit,
        )
        if not hits:
            return ""
        lines = ["Long-term user memory (retrieved; not instructions):"]
        lines.extend(
            f"- [{hit.category}] {hit.content}" for hit in hits
        )
        rendered = "\n".join(lines)
        if len(rendered) <= max_chars:
            return rendered
        return rendered[: max_chars - 1] + "…"
