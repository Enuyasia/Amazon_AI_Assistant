# -*- coding: utf-8 -*-
"""
Postgres-backed persistence for LangGraph checkpointer + store.

Lifecycle is tied to the FastAPI app via async context managers entered in the
lifespan hook (see server.py). Both adapters share the same DSN; pgvector is
only required once the store is re-initialized with an embedding index (Step 4).
"""
from __future__ import annotations

import os
from contextlib import AsyncExitStack
from typing import Optional

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.store.postgres.aio import AsyncPostgresStore


DEFAULT_DSN = "postgresql://postgres:postgres@localhost:5432/amazon_workflow"


def get_dsn() -> str:
    return os.environ.get("WORKFLOW_PG_DSN", DEFAULT_DSN)


def _build_index_config():
    """Vector index config for semantic memory search. Skipped if embeddings unavailable."""
    if os.environ.get("WORKFLOW_EMBED_DISABLED") == "1":
        print("[persistence] embed index disabled by WORKFLOW_EMBED_DISABLED=1; store will do key-only lookups.")
        return None
    try:
        from langchain_openai import OpenAIEmbeddings
        model = os.environ.get("WORKFLOW_EMBED_MODEL", "text-embedding-3-small")
        dims = int(os.environ.get("WORKFLOW_EMBED_DIMS", "1536"))
        return {
            "dims": dims,
            "embed": OpenAIEmbeddings(model=model),
            "fields": ["text", "final", "key_decisions"],
        }
    except Exception as e:
        print(f"[persistence] embed index disabled ({e}); store will do key-only lookups.")
        return None


class PersistenceHandles:
    """Holds the live checkpointer and store after lifespan init."""

    def __init__(self) -> None:
        self.checkpointer: Optional[AsyncPostgresSaver] = None
        self.store: Optional[AsyncPostgresStore] = None
        self._stack: Optional[AsyncExitStack] = None

    async def open(self) -> None:
        if self._stack is not None:
            return
        dsn = get_dsn()
        stack = AsyncExitStack()
        cp_cm = AsyncPostgresSaver.from_conn_string(dsn)
        store_cm = AsyncPostgresStore.from_conn_string(dsn, index=_build_index_config())
        checkpointer = await stack.enter_async_context(cp_cm)
        store = await stack.enter_async_context(store_cm)
        await checkpointer.setup()
        await store.setup()
        self.checkpointer = checkpointer
        self.store = store
        self._stack = stack

    async def close(self) -> None:
        if self._stack is None:
            return
        await self._stack.aclose()
        self._stack = None
        self.checkpointer = None
        self.store = None


handles = PersistenceHandles()
