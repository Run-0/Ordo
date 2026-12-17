from __future__ import annotations

from dataclasses import dataclass
import logging
import time

from psycopg import Connection

from app.config import settings
from app.db import format_pgvector
from app.rag.chunker import build_parent_child_chunks
from app.rag.embeddings import EmbeddingProvider, get_embedding_provider

logger = logging.getLogger("ordo.rag.indexer")


class SourceNotFoundError(LookupError):
    """Raised when (user_id, source_id) does not exist in sources."""


class IndexingFailedError(RuntimeError):
    """Raised when chunking, embedding, or chunk persistence fails."""


@dataclass(frozen=True)
class IndexResult:
    user_id: int
    source_id: str
    index_status: str
    parent_count: int
    child_count: int
    embedding_provider: str
    embedding_model: str
    embedding_dim: int
    elapsed_ms: float


def _mark_source_failed(conn: Connection, user_id: int, source_id: str) -> None:
    try:
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE sources
                SET index_status = 'failed'
                WHERE user_id = %s AND id = %s
                """,
                (user_id, source_id),
            )
        conn.commit()
    except Exception as mark_err:
        logger.warning(
            "Failed to mark source index_status=failed user_id=%s source_id=%s err=%s",
            user_id,
            source_id,
            mark_err,
        )


def index_source(
    conn: Connection,
    user_id: int,
    source_id: str,
    provider: EmbeddingProvider | None = None,
) -> IndexResult:
    started = time.perf_counter()
    active_provider = provider or get_embedding_provider()

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT title, content
            FROM sources
            WHERE user_id = %s AND id = %s
            """,
            (user_id, source_id),
        )
        row = cur.fetchone()

    if row is None:
        raise SourceNotFoundError(f"Source not found: user_id={user_id}, source_id={source_id}")

    title, content = str(row[0] or ""), str(row[1] or "")

    try:
        chunking = build_parent_child_chunks(
            user_id=user_id,
            source_id=source_id,
            title=title,
            content=content,
            parent_size=settings.rag_parent_size,
            child_size=settings.rag_child_size,
            child_overlap=settings.rag_child_overlap,
        )

        child_vectors: list[list[float]] | None = None
        if active_provider.enabled and chunking.children:
            embed_inputs = [
                f"{title}\n{c.content}" if title and title not in c.content else c.content
                for c in chunking.children
            ]
            child_vectors = active_provider.embed_documents(embed_inputs)
            if child_vectors is not None and len(child_vectors) != len(chunking.children):
                raise IndexingFailedError(
                    f"Vector count mismatch: expected {len(chunking.children)}, got {len(child_vectors)}"
                )

        with conn.transaction():
            with conn.cursor() as cur:
                # Serialize concurrent indexing of the same source (e.g. Java AFTER_COMMIT async vs read-time catch-up)
                cur.execute(
                    "SELECT 1 FROM sources WHERE user_id = %s AND id = %s FOR UPDATE",
                    (user_id, source_id),
                )
                if cur.fetchone() is None:
                    raise SourceNotFoundError(
                        f"Source deleted during indexing: user_id={user_id}, source_id={source_id}"
                    )
                cur.execute(
                    "DELETE FROM source_chunks WHERE user_id = %s AND source_id = %s",
                    (user_id, source_id),
                )

                for parent in chunking.parents:
                    cur.execute(
                        """
                        INSERT INTO source_chunks (
                            id, user_id, source_id, parent_id, chunk_type,
                            section_title, content, tsv, embedding
                        )
                        VALUES (%s, %s, %s, NULL, 'parent', %s, %s, to_tsvector('simple', %s), NULL)
                        """,
                        (
                            parent.id,
                            user_id,
                            source_id,
                            parent.section_title,
                            parent.content,
                            parent.tokens,
                        ),
                    )

                for idx, child in enumerate(chunking.children):
                    vec_literal = (
                        format_pgvector(child_vectors[idx])
                        if child_vectors is not None
                        else None
                    )
                    cur.execute(
                        """
                        INSERT INTO source_chunks (
                            id, user_id, source_id, parent_id, chunk_type,
                            section_title, content, tsv, embedding
                        )
                        VALUES (
                            %s, %s, %s, %s, 'child',
                            %s, %s, to_tsvector('simple', %s), %s::vector
                        )
                        """,
                        (
                            child.id,
                            user_id,
                            source_id,
                            child.parent_id,
                            child.section_title,
                            child.content,
                            child.tokens,
                            vec_literal,
                        ),
                    )

                cur.execute(
                    """
                    UPDATE sources
                    SET index_status = 'indexed',
                        indexed_at = NOW(),
                        embedding_model = %s,
                        embedding_dim = %s
                    WHERE user_id = %s AND id = %s
                    """,
                    (
                        active_provider.model_name if active_provider.enabled else "disabled",
                        active_provider.dimension if active_provider.enabled else 0,
                        user_id,
                        source_id,
                    ),
                )
        conn.commit()
    except SourceNotFoundError:
        raise
    except Exception as exc:
        _mark_source_failed(conn, user_id, source_id)
        logger.exception("Indexing failed user_id=%s source_id=%s", user_id, source_id)
        raise IndexingFailedError(f"Failed to index source {source_id}: {exc}") from exc

    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    logger.info(
        "Indexed source user_id=%s source_id=%s parents=%s children=%s provider=%s elapsed_ms=%s",
        user_id,
        source_id,
        len(chunking.parents),
        len(chunking.children),
        active_provider.provider_name,
        elapsed_ms,
    )
    return IndexResult(
        user_id=user_id,
        source_id=source_id,
        index_status="indexed",
        parent_count=len(chunking.parents),
        child_count=len(chunking.children),
        embedding_provider=active_provider.provider_name,
        embedding_model=active_provider.model_name if active_provider.enabled else "disabled",
        embedding_dim=active_provider.dimension if active_provider.enabled else 0,
        elapsed_ms=elapsed_ms,
    )


def ensure_sources_indexed(
    conn: Connection,
    user_id: int,
    *,
    source_ids: list[str] | None = None,
    kind: str | None = None,
    provider: EmbeddingProvider | None = None,
) -> list[str]:
    """Synchronously index any unindexed sources for the tenant before retrieval."""
    clauses = ["user_id = %s", "index_status <> 'indexed'"]
    params: list[object] = [user_id]
    if source_ids:
        clauses.append("id = ANY(%s)")
        params.append(list(source_ids))
    if kind:
        clauses.append("kind = %s")
        params.append(kind)

    sql = f"SELECT id FROM sources WHERE {' AND '.join(clauses)} ORDER BY created_at ASC"
    with conn.cursor() as cur:
        cur.execute(sql, params)
        pending_ids = [str(r[0]) for r in cur.fetchall()]

    synced: list[str] = []
    for sid in pending_ids:
        index_source(conn, user_id=user_id, source_id=sid, provider=provider)
        synced.append(sid)
    return synced
