# -*- coding: utf-8 -*-
"""Per-agent memory namespaces + helpers for LangGraph BaseStore."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Iterable

from langgraph.store.base import BaseStore

# Each agent gets three slots. Keep them isolated so, e.g., whitepaper lessons
# never leak into listing context.
LISTING_SEMANTIC   = ("listing",   "semantic")
LISTING_EPISODIC   = ("listing",   "episodic")
LISTING_PROCEDURAL = ("listing",   "procedural")

WHITEPAPER_SEMANTIC   = ("whitepaper",   "semantic")
WHITEPAPER_EPISODIC   = ("whitepaper",   "episodic")
WHITEPAPER_PROCEDURAL = ("whitepaper",   "procedural")

STRATEGY_SEMANTIC   = ("strategy",   "semantic")
STRATEGY_EPISODIC   = ("strategy",   "episodic")
STRATEGY_PROCEDURAL = ("strategy",   "procedural")


def memory_disabled() -> bool:
    return os.environ.get("WORKFLOW_MEMORY_DISABLED", "").lower() in ("1", "true", "yes")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def search_memories(store: BaseStore, namespace: tuple, query: str, limit: int = 3) -> list:
    if store is None or memory_disabled() or not query.strip():
        return []
    try:
        return await store.asearch(namespace, query=query, limit=limit)
    except Exception as e:
        print(f"[memory] search failed ns={namespace}: {e}")
        return []


def render_memories(semantic: Iterable, episodic: Iterable) -> str:
    """Format retrieved memories for prompt injection. Empty string if none."""
    sem = list(semantic or [])
    epi = list(episodic or [])
    if not sem and not epi:
        return ""
    lines = ["### Retrieved Experience (from past approved runs)"]
    if sem:
        lines.append("\n**General lessons:**")
        for i, item in enumerate(sem, 1):
            v = getattr(item, "value", item) or {}
            text = v.get("text") or v.get("lesson") or ""
            tags = v.get("tags") or []
            tag_str = f" [{', '.join(tags)}]" if tags else ""
            if text:
                lines.append(f"{i}. {text}{tag_str}")
    if epi:
        lines.append("\n**Prior cases:**")
        for i, item in enumerate(epi, 1):
            v = getattr(item, "value", item) or {}
            product = (v.get("product") or "")[:200]
            decisions = v.get("key_decisions") or ""
            if isinstance(decisions, list):
                decisions = "; ".join(str(x) for x in decisions)
            if product or decisions:
                lines.append(f"{i}. Product: {product}\n   Key decisions: {decisions}")
    lines.append("")  # trailing newline
    return "\n".join(lines)


async def put_semantic(store: BaseStore, namespace: tuple, text: str, tags: list | None = None):
    if store is None or not text.strip():
        return
    import uuid
    await store.aput(namespace, uuid.uuid4().hex, {
        "text": text,
        "tags": tags or [],
        "usage_count": 0,
        "created_at": now_iso(),
        "confidence": 1.0,
    })


async def put_episodic(store: BaseStore, namespace: tuple, product: str,
                       final: str, key_decisions):
    if store is None:
        return
    import uuid
    await store.aput(namespace, uuid.uuid4().hex, {
        "product": product[:500],
        "final": final[:2000],
        "key_decisions": key_decisions,
        "usage_count": 0,
        "created_at": now_iso(),
    })
