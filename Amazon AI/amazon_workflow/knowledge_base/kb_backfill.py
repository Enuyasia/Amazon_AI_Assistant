# -*- coding: utf-8 -*-
"""Ensure a leaf has enough golden samples for Reference B to be meaningful.

This module is a *diagnostic + planner*, not an autonomous scraper. It counts
what's in the store and, when the count is below the target, returns a plan
describing what a BSR/Sellersprite backfill would need to pull. Actual scraping
is deferred to the existing nodes/agent.py + nodes/scraper.py pipeline — we do
not spawn background scrape jobs from here to keep the graph topology stable.

Typical use (not wired into the graph yet; call from a CLI or a one-shot tool):

    from amazon_workflow.knowledge_base.kb_backfill import ensure_category_corpus
    report = ensure_category_corpus("wireless_carplay", min_golden=5)
    print(report["status"], report["missing"], report["plan"])
"""
from __future__ import annotations

from typing import Optional

from .kb_store import all_leaves, count_golden, iter_samples


def ensure_category_corpus(
    leaf: str,
    min_golden: int = 5,
    bsr_top_n: int = 20,
) -> dict:
    """Return a diagnostic report on whether `leaf` has enough golden samples.

    Shape:
      {
        "leaf": str,
        "status": "ok" | "low" | "unknown_leaf",
        "golden": int,
        "target": int,
        "missing": int,
        "total_samples": int,
        "plan": list[str],   # human-readable steps to run when status == "low"
      }
    """
    if leaf not in set(all_leaves()):
        return {
            "leaf": leaf,
            "status": "unknown_leaf",
            "golden": 0,
            "target": min_golden,
            "missing": min_golden,
            "total_samples": 0,
            "plan": [
                f"Leaf '{leaf}' is not in categories.yaml. "
                f"Either add it via kb_store.add_leaf(parent_group, '{leaf}') "
                f"or re-route via classify_leaf to an existing leaf.",
            ],
        }

    total = sum(1 for _ in iter_samples(leaf))
    golden = count_golden(leaf)
    missing = max(0, min_golden - golden)
    status = "ok" if missing == 0 else "low"

    plan: list[str] = []
    if status == "low":
        plan = [
            f"Run Sellersprite agent on BSR Top {bsr_top_n} for leaf '{leaf}'.",
            f"Feed the returned ASINs into scrape_competitors_async via selected_asins.",
            f"Scraper will compress + score + archive under samples/{leaf}/.",
            f"Target: {missing} more golden_sample(s) at quality_score >= 9.0 Pass.",
        ]

    return {
        "leaf": leaf,
        "status": status,
        "golden": golden,
        "target": min_golden,
        "missing": missing,
        "total_samples": total,
        "plan": plan,
    }


def audit_all(min_golden: int = 5) -> dict[str, dict]:
    """Audit every leaf. Handy for a one-shot CLI status dump."""
    return {leaf: ensure_category_corpus(leaf, min_golden=min_golden)
            for leaf in all_leaves()}


if __name__ == "__main__":
    import json

    report = audit_all()
    print(json.dumps(report, ensure_ascii=False, indent=2))
