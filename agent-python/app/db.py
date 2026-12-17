from __future__ import annotations

from contextlib import contextmanager
import threading
from typing import Iterator, Sequence

from psycopg import Connection
from psycopg_pool import ConnectionPool

from app.config import settings

_pool_lock = threading.Lock()
_pool: ConnectionPool | None = None


def init_db_pool(conninfo: str | None = None) -> ConnectionPool:
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = ConnectionPool(
                conninfo=conninfo or settings.database_url,
                min_size=settings.db_pool_min_size,
                max_size=settings.db_pool_max_size,
                open=True,
                kwargs={"autocommit": False},
            )
        return _pool


def close_db_pool() -> None:
    global _pool
    with _pool_lock:
        if _pool is not None:
            _pool.close()
            _pool = None


def get_db_pool() -> ConnectionPool:
    if _pool is None:
        return init_db_pool()
    return _pool


@contextmanager
def get_connection() -> Iterator[Connection]:
    pool = get_db_pool()
    with pool.connection() as conn:
        yield conn


def format_pgvector(values: Sequence[float]) -> str:
    return "[" + ",".join(f"{float(v):.8f}" for v in values) + "]"
