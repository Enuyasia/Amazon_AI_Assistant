# -*- coding: utf-8 -*-
"""Smoke test for scraper -> KB wiring.

Builds a synthetic Gemini-compressed block in the exact format
COMPRESS_SYSTEM_PROMPT emits, runs the parser the scraper uses, then runs the
same classify -> score -> write_sample chain _archive_to_kb runs. We import
the parser by reading scraper.py directly to avoid pulling its langchain/dotenv
top-level deps (system Python may not have them; the KB modules run fine
without them thanks to lazy imports).
"""
from __future__ import annotations

import asyncio
import ast
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))  # project root

from amazon_workflow.knowledge_base import (
    build_listing_references,
    classify_leaf,
    score_sample,
)
from amazon_workflow.knowledge_base.kb_store import sample_path, write_sample


def _load_parse_scraped_block():
    """Extract _parse_scraped_block from scraper.py without triggering its
    top-level `from models import gemini_flash` import (which requires dotenv
    and the full project env)."""
    scraper_path = HERE.parent / "nodes" / "scraper.py"
    src = scraper_path.read_text(encoding="utf-8")
    tree = ast.parse(src)
    # Grab the _BULLET_LINE assignment + the _parse_scraped_block function.
    wanted = {"_BULLET_LINE", "_parse_scraped_block"}
    keep_nodes = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id in wanted:
                    keep_nodes.append(node)
                    break
        elif isinstance(node, ast.FunctionDef) and node.name in wanted:
            keep_nodes.append(node)
    module = ast.Module(body=keep_nodes, type_ignores=[])
    ns: dict = {"re": __import__("re")}
    exec(compile(module, str(scraper_path), "exec"), ns)
    return ns["_parse_scraped_block"]


_parse_scraped_block = _load_parse_scraped_block()


SAMPLE_BLOCK = """\
ASIN: B0SMOKE01
Title: Orbital Wireless CarPlay Adapter, Converts Wired CarPlay to Wireless for iPhone 15 and iPad Pro, Plug-and-Play Dongle for Commute and Business Travel
Bullet Points:
1. HANDS-FREE COMMUTE - Take calls the moment you sit in the car so you can focus on traffic.
2. MULTI-SCENARIO - Works across commute, airport, and office pickup with auto reconnect.
3. STABLE CONNECTION - Crystal-clear audio handoff between Apple Maps, Spotify, and Siri.
4. UNIVERSAL FIT - Supports iPhone 15 and iPad Pro running iOS 17 through the factory CarPlay port.
5. PEACE OF MIND - Effortless pairing with no phone modifications.

A+ Page Key Points: Designed for drivers who want seamless wireless CarPlay without fumbling cables.

Top 5 Negative Review Pain Points (1-3 stars):
1. Occasional disconnects on long drives.
2. Slow initial pairing on older iPhones.
3. Slight audio delay with Bluetooth.
4. Firmware updates require a laptop.
5. Packaging felt flimsy.

Top 5 Positive Review Highlights (4-5 stars):
1. Plug-and-play, worked in under a minute.
2. Rock-solid connection for daily commute.
3. Great audio quality for hands-free calls.
4. Small footprint near the factory port.
5. Siri and Apple Maps handoff is seamless.
"""

BAD_BLOCK = """\
ASIN: B0BAD0001
Title: N/A
Bullet Points:
N/A
"""


async def _archive_chain(spec_text: str, blocks: list[str]) -> tuple[str, dict]:
    """Mirror of scraper._archive_to_kb — kept in sync by hand since we can't
    import it here."""
    routing = await classify_leaf(spec_text, use_llm=False)
    leaf = routing.get("leaf") or ""
    if not leaf:
        return "", {}

    parsed = [p for p in (_parse_scraped_block(b) for b in blocks) if p]

    async def _score_pack(rec: dict) -> dict:
        score = await score_sample(rec["title"], rec["bullets"], use_llm=False)
        return {**rec, **score, "source": "stage5_scraper"}

    packed = await asyncio.gather(*[_score_pack(r) for r in parsed])
    for p in packed:
        write_sample(leaf, p)

    tactical = [f"{p['title']} | " + " / ".join(p.get("bullets", []))[:160] for p in parsed]
    refs = build_listing_references(leaf=leaf, tactical_competitors=tactical)
    return leaf, refs


async def main() -> int:
    print("=== Parse test 1: well-formed block ===")
    rec = _parse_scraped_block(SAMPLE_BLOCK)
    assert rec is not None, "parser returned None on a well-formed block"
    print(json.dumps(rec, ensure_ascii=False, indent=2))
    assert rec["asin"] == "B0SMOKE01"
    assert len(rec["bullets"]) == 5
    assert len(rec["pain_points_top5"]) == 5
    assert len(rec["praise_top5"]) == 5
    assert rec["aplus_highlights"] and "seamless wireless" in rec["aplus_highlights"][0]

    print("\n=== Parse test 2: N/A block ===")
    rec2 = _parse_scraped_block(BAD_BLOCK)
    assert rec2 is None, "parser should drop N/A blocks"
    print("  dropped as expected")

    print("\n=== Archive chain (mirrors scraper._archive_to_kb) ===")
    leaf, refs = await _archive_chain(
        "Product: wireless CarPlay adapter, plug-and-play dongle for iPhone 15 "
        "and iPad Pro. Target: commuters, business travelers.",
        [SAMPLE_BLOCK, BAD_BLOCK],
    )
    print(f"  leaf   -> {leaf}")
    print(f"  refs keys -> {sorted(refs.keys())}")
    assert leaf, "no leaf returned"
    path = sample_path(leaf, "B0SMOKE01")
    print(f"  path   -> {path}  exists={path.exists()}")
    assert path.exists(), "sample was not archived"
    loaded = json.loads(path.read_text(encoding="utf-8"))
    print(f"  label  -> {loaded.get('label')}  score={loaded.get('quality_score')}  "
          f"source={loaded.get('source')}")
    assert loaded["source"] == "stage5_scraper"
    assert loaded["label"] in {"golden_sample", "anti_pattern", "neutral"}
    assert "prompt_block" in refs and refs["prompt_block"]

    print("\nAll smoke assertions passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
