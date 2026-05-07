# -*- coding: utf-8 -*-
"""RAG knowledge base for Amazon Listing generation.

Structure:
    categories.yaml     — 3 top-level groups, 7 leaves (extensible)
    scoring_rubric.md   — 0-10 rubric shared with listing critic
    samples/<leaf>/<ASIN>.json — one file per sample
    kb_categorizer.py   — spec -> leaf (LLM + heuristic fallback)
    kb_scorer.py        — sample -> (quality_score, label)
    kb_store.py         — read / write / top-k
    kb_retriever.py     — A/B two-stage reference builder
"""
from .kb_store import (
    load_category_tree,
    sample_path,
    write_sample,
    read_sample,
    iter_samples,
    top_k_by_score,
)
from .kb_categorizer import classify_leaf
from .kb_scorer import score_sample
from .kb_retriever import build_listing_references
from .kb_backfill import ensure_category_corpus, audit_all

__all__ = [
    "load_category_tree",
    "sample_path",
    "write_sample",
    "read_sample",
    "iter_samples",
    "top_k_by_score",
    "classify_leaf",
    "score_sample",
    "build_listing_references",
    "ensure_category_corpus",
    "audit_all",
]
