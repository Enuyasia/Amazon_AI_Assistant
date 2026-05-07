# -*- coding: utf-8 -*-
"""Classify a product spec into one of the existing leaves.

Uses LLM (gpt_5_4) when available. Falls back to keyword-based heuristic so the
demo runs without API access.

Low-confidence returns a "propose_new_leaf" payload — to be surfaced to human
reviewer via the existing keyword_human_review interrupt.
"""
from __future__ import annotations

import json
import re
from typing import Optional

from .kb_store import all_leaves


# ── Heuristic table: leaf -> trigger keywords (lowercase) ─────────────────────
# Matches work on distilled_spec. Order matters: first leaf with any hit wins.
_HEURISTICS: list[tuple[str, tuple[str, ...]]] = [
    ("wireless_carplay",        ("carplay", "android auto", "apple carplay")),
    ("wireless_hdmi_kit",       ("hdmi kit", "hdmi transmitter receiver", "wireless hdmi set")),
    ("wireless_hdmi_adapter",   ("hdmi adapter", "wireless hdmi dongle", "screen mirror adapter")),
    ("lightning_hdmi_cable",    ("lightning hdmi", "lightning to hdmi", "lightning cable hdmi")),
    ("kids_gps_tracker",        ("gps tracker", "kids gps", "child gps", "gps for kids")),
    ("airtag_kids_accessory",   ("airtag", "air tag")),
    ("wallet_tracker_card",     ("wallet tracker", "tracker card", "card finder", "slim tracker")),
]


def _heuristic_pick(spec_text: str) -> Optional[str]:
    text = (spec_text or "").lower()
    available = set(all_leaves())
    for leaf, kws in _HEURISTICS:
        if leaf not in available:
            continue
        if any(kw in text for kw in kws):
            return leaf
    return None


_LLM_PROMPT = """\
You are a product category router. Given a product spec, pick exactly one leaf from AVAILABLE_LEAVES.

If none fits with >= 70% confidence, return a new leaf proposal instead.

Return STRICT JSON, no markdown, no prose:
{{"leaf": "<existing_leaf>", "confidence": 0.0-1.0}}
  OR
{{"propose_new_leaf": "<snake_case_name>", "parent_group": "<tracking|video_connectivity>", "confidence": 0.0-1.0}}

AVAILABLE_LEAVES: {leaves}

PRODUCT_SPEC:
{spec}
"""


async def classify_leaf(spec_text: str, use_llm: bool = True) -> dict:
    """Return {"leaf": str} or {"propose_new_leaf": ..., "parent_group": ...}.

    Always includes "confidence" (float) and "method" (heuristic|llm).
    Falls back to heuristic on any LLM error, then to "wireless_carplay" as a
    last resort so the demo keeps running.
    """
    leaves = all_leaves()

    if use_llm:
        try:
            # Imported lazily so the KB module can be used without langchain deps.
            import sys
            from pathlib import Path
            sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
            from models import gpt_5_4  # type: ignore
            from langchain_core.messages import HumanMessage  # type: ignore

            resp = await gpt_5_4.ainvoke([
                HumanMessage(content=_LLM_PROMPT.format(leaves=", ".join(leaves), spec=spec_text[:4000]))
            ])
            raw = (resp.content or "").strip()
            raw = re.sub(r"^```[\w]*\n?", "", raw)
            raw = re.sub(r"\n?```$", "", raw).strip()
            obj = json.loads(raw)
            obj["method"] = "llm"
            return obj
        except Exception as e:
            print(f"[kb_categorizer] LLM fallback -> heuristic: {type(e).__name__}: {e}")

    leaf = _heuristic_pick(spec_text)
    if leaf:
        return {"leaf": leaf, "confidence": 0.6, "method": "heuristic"}
    return {"leaf": leaves[0] if leaves else "wireless_carplay",
            "confidence": 0.1, "method": "heuristic_fallback"}
