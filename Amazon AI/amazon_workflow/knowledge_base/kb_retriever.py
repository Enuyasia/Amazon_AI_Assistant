# -*- coding: utf-8 -*-
"""Two-stage reference builder for Stage 8 (Listing draft).

A: Tactical anchor — competitors the user just filtered this run (from state).
   Tells the model *what* the current market is optimizing for.

B: Quality benchmark — Top-K golden_sample + 1 anti_pattern from the KB.
   Tells the model *how* a 9-point listing reads, and how a 5-point fails.

The returned dict is meant to be merged into the prompt of generate_listing_draft.
"""
from __future__ import annotations

from .kb_store import top_k_by_score


def _format_sample(s: dict) -> str:
    bullets = s.get("bullets", [])
    bullet_block = "\n".join(f"  {i}. {b}" for i, b in enumerate(bullets, 1))
    score = s.get("quality_score", "?")
    return (
        f"- ASIN {s.get('asin','?')} | score {score} | label {s.get('label','?')}\n"
        f"  Title: {s.get('title','')}\n"
        f"{bullet_block}"
    )


def build_listing_references(
    leaf: str,
    tactical_competitors: list | None = None,
    k_golden: int = 3,
    k_anti: int = 1,
) -> dict:
    golden = top_k_by_score(leaf, label="golden_sample", k=k_golden)
    anti = top_k_by_score(leaf, label="anti_pattern", k=k_anti)

    refs = {
        "leaf": leaf,
        "a_tactical": tactical_competitors or [],
        "b_golden": golden,
        "b_anti": anti,
    }
    refs["prompt_block"] = _render_prompt_block(refs)
    return refs


def _render_prompt_block(refs: dict) -> str:
    parts = [f"## Reference A — Tactical Anchor (competitors selected this run, leaf={refs['leaf']})"]
    if refs["a_tactical"]:
        for i, item in enumerate(refs["a_tactical"], 1):
            parts.append(f"{i}. {str(item)[:600]}")
    else:
        parts.append("(none — rely on quality benchmarks only)")

    parts.append("\n## Reference B — Quality Benchmark (learn expression style; do NOT copy verbatim)")
    parts.append("### Golden samples (≥9 / 10)")
    if refs["b_golden"]:
        for s in refs["b_golden"]:
            parts.append(_format_sample(s))
    else:
        parts.append("(library empty — bootstrap this leaf via kb_backfill before next run)")

    parts.append("\n### Anti-pattern (≤5 / 10, avoid these habits)")
    if refs["b_anti"]:
        for s in refs["b_anti"]:
            parts.append(_format_sample(s))
    else:
        parts.append("(no anti-pattern on file yet)")

    parts.append(
        "\n### Hard constraint\n"
        "A describes *what point* the market rewards. B describes *how* 9-point writing reads.\n"
        "Do NOT copy any sentence verbatim. All numbers (ft, months, oz, dB, IP) must come from the product spec."
    )
    return "\n".join(parts)
