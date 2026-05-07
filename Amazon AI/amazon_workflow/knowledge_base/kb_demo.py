# -*- coding: utf-8 -*-
"""End-to-end demo for the RAG knowledge base.

Run:
    python -m amazon_workflow.knowledge_base.kb_demo
    # or:
    python amazon_workflow/knowledge_base/kb_demo.py

Pipeline exercised:
  1. Seed 4 samples across 2 leaves (score + label + write)
  2. Simulate a new Stage-5 scrape result for a fresh competitor
  3. Classify -> score -> archive
  4. Build two-stage references for the current product spec
  5. Print the prompt block that would be injected into Stage 8

No network calls, no LLM calls — everything falls back to heuristics so the
demo is deterministic and runs without API keys.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))  # project root on sys.path

from amazon_workflow.knowledge_base import (  # noqa: E402
    build_listing_references,
    classify_leaf,
    score_sample,
)
from amazon_workflow.knowledge_base.kb_store import (  # noqa: E402
    count_golden,
    iter_samples,
    write_sample,
)
from amazon_workflow.knowledge_base.seed_samples import SEEDS  # noqa: E402


async def seed(use_llm: bool = False) -> None:
    print("\n=== Step 1: seed samples (hand-curated, label overridden) ====")
    for entry in SEEDS:
        leaf = entry["leaf"]
        s = dict(entry["sample"])
        score = await score_sample(s["title"], s["bullets"], use_llm=use_llm)
        s.update(score)
        # Hand-curated seeds carry an authoritative label so retrieval works
        # before the LLM scorer has been calibrated. Real Stage-5 scraper hits
        # go through the scorer only — no override path.
        if "label_override" in entry:
            s["label"] = entry["label_override"]
            s["quality_score"] = entry.get("score_override", s["quality_score"])
            s["method"] = "seed_override"
        path = write_sample(leaf, s)
        mark = "wrote" if path else "skipped (fresh)"
        print(f"  [{leaf}] {s['asin']}  score={s['quality_score']:<5} "
              f"label={s['label']:<14} {mark}")


async def ingest_new_competitor(use_llm: bool = False) -> dict:
    print("\n=== Step 2: simulate a new scraper hit =======================")
    product_spec = (
        "Product: wireless CarPlay adapter. Plug-and-play dongle that converts "
        "factory wired CarPlay to wireless. Target: commuters, business "
        "travelers. Compatible with iPhone 15, iPad Pro, iOS 17."
    )
    incoming = {
        "asin": "B0NEW123",
        "source": "stage5_scraper",
        "title": "Anker Wireless CarPlay Adapter, Plug-and-Play Dongle for iPhone 15 and iPad Pro, Hands-Free Commute and Business Travel",
        "bullets": [
            "HANDS-FREE COMMUTE - Lets you take calls the moment you start the car.",
            "MULTI-SCENARIO - Works in commute, airport, and office pickup settings.",
            "STABLE CONNECTION - Reconnects automatically when your iPhone is nearby.",
            "UNIVERSAL FIT - Compatible with recent flagships including iPhone 15 and iPad Pro on iOS 17.",
            "PEACE OF MIND - Effortless pairing, no phone modifications needed."
        ],
    }

    routing = await classify_leaf(product_spec, use_llm=use_llm)
    print(f"  classify -> {routing}")
    leaf = routing.get("leaf", "wireless_carplay")

    score = await score_sample(incoming["title"], incoming["bullets"], use_llm=use_llm)
    print(f"  score    -> {score['quality_score']} | {score['label']} "
          f"| compliance={score['compliance']}")

    incoming.update(score)
    path = write_sample(leaf, incoming)
    print(f"  archive  -> {path if path else 'skipped (already fresh)'}")
    return {"leaf": leaf, "spec": product_spec, "scraped": [incoming]}


def dump_library():
    print("\n=== Step 3: library state ====================================")
    for s in iter_samples():
        print(f"  {s['category_leaf']:<22} {s['asin']:<12} "
              f"score={s.get('quality_score','?'):<5} label={s.get('label','?')}")


def build_and_show_references(leaf: str, tactical: list) -> None:
    print(f"\n=== Step 4: two-stage references for leaf={leaf} =============")
    print(f"  golden available: {count_golden(leaf)}")

    refs = build_listing_references(
        leaf=leaf,
        tactical_competitors=[c["title"] + " | " + " / ".join(c["bullets"])[:160]
                              for c in tactical],
    )

    print("\n=== Step 5: prompt block injected into Stage 8 ================\n")
    print(refs["prompt_block"])
    print("\n=== Raw retrieval payload ====================================")
    print(json.dumps(
        {
            "leaf": refs["leaf"],
            "b_golden": [{"asin": s["asin"], "score": s["quality_score"]}
                         for s in refs["b_golden"]],
            "b_anti":   [{"asin": s["asin"], "score": s["quality_score"]}
                         for s in refs["b_anti"]],
        },
        ensure_ascii=False, indent=2,
    ))


async def main() -> None:
    use_llm = "--llm" in sys.argv
    print(f"Running KB demo (use_llm={use_llm})")

    await seed(use_llm=use_llm)
    ctx = await ingest_new_competitor(use_llm=use_llm)
    dump_library()
    build_and_show_references(ctx["leaf"], ctx["scraped"])
    print("\nDone.")


if __name__ == "__main__":
    asyncio.run(main())
