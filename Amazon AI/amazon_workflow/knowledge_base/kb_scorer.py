# -*- coding: utf-8 -*-
"""Score a sample 0-10 and assign a label.

Reuses the spirit of nodes/listing.py::LISTING_CRITIC_SYSTEM but is tuned for
already-published Amazon listings (no "source of truth" anti-fabrication check
against an upstream spec — we're grading craftsmanship, not factual accuracy).

Label policy:
- Compliance=Pass AND score >= 9.0 -> golden_sample
- Compliance=Fail OR score <= 5.0 -> anti_pattern
- else                            -> neutral (not indexed)

LLM optional: heuristic scorer gives a crude but deterministic number so the
demo runs end-to-end without API keys.
"""
from __future__ import annotations

import json
import re
from typing import Optional

BANNED_SYMBOLS = set("!$?_{}^¬¦")
BANNED_PHRASES = (
    "lifetime warranty", "money back", "full refund", "100% satisfaction",
    "终身保修", "全额退款", "100% 满意", "无理由退款",
)
STOPWORDS = {
    "the", "a", "an", "for", "with", "and", "or", "of", "to", "in", "on",
    "by", "at", "from", "your", "you",
}


# ── Heuristic compliance + scoring ────────────────────────────────────────────

def _title_compliance(title: str) -> tuple[bool, list[str]]:
    violations = []
    if len(title) > 200:
        violations.append(f"title_len_{len(title)}>200")
    if any(ch in BANNED_SYMBOLS for ch in title):
        violations.append("banned_symbol_in_title")
    low = title.lower()
    if any(p in low for p in BANNED_PHRASES):
        violations.append("promotional_language_in_title")

    words = re.findall(r"[A-Za-z]+", title.lower())
    freq: dict[str, int] = {}
    for w in words:
        if w in STOPWORDS or len(w) <= 2:
            continue
        freq[w] = freq.get(w, 0) + 1
    for w, c in freq.items():
        if c > 2:
            violations.append(f"root_word_{w}_x{c}")
            break
    return (len(violations) == 0, violations)


def _bullet_compliance(bullets: list[str]) -> list[str]:
    violations = []
    for i, b in enumerate(bullets, 1):
        low = b.lower()
        if any(p in low for p in BANNED_PHRASES):
            violations.append(f"bullet_{i}_promotional")
        if any(ch in BANNED_SYMBOLS for ch in b):
            violations.append(f"bullet_{i}_banned_symbol")
    return violations


def _heuristic_score(title: str, bullets: list[str]) -> dict:
    """Crude but directional: rewards benefit words + scenario words, penalizes
    comma-spliced keyword dumps."""
    all_text = (title + " " + " ".join(bullets)).lower()

    scenario_words = [
        "commute", "travel", "office", "classroom", "church", "meeting",
        "gym", "hiking", "camping", "luggage", "airport", "car", "home",
        "bedroom", "pet", "kid", "elderly",
    ]
    benefit_words = [
        "helps you", "lets you", "so you can", "no more", "instantly",
        "effortless", "peace of mind", "crystal clear", "hands-free",
    ]
    stuffing_signs = [",,", " , ", "finder locator tracker", "tracker finder locator"]

    market_insight = 5.0 + min(3.0, sum(0.5 for w in scenario_words if w in all_text))
    product_feature = 5.0 + min(3.0, sum(0.6 for w in benefit_words if w in all_text))
    if re.search(r"(\b\w+\b)(?:,\s*\b\w+\b){3,}", all_text):
        product_feature -= 2.0
    keyword_seo = 6.0
    if any(s in all_text for s in stuffing_signs):
        keyword_seo -= 2.5
    if len(bullets) != 5:
        product_feature -= 1.5

    market_insight = max(0.0, min(10.0, market_insight))
    product_feature = max(0.0, min(10.0, product_feature))
    keyword_seo = max(0.0, min(10.0, keyword_seo))

    weighted = market_insight * 0.5 + product_feature * 0.3 + keyword_seo * 0.2
    return {
        "market_insight_50": round(market_insight, 2),
        "product_feature_30": round(product_feature, 2),
        "keyword_seo_20": round(keyword_seo, 2),
        "weighted": round(weighted, 2),
    }


# ── LLM scorer (optional) ─────────────────────────────────────────────────────

_LLM_SCORER_PROMPT = """\
You are an Amazon US Listing quality auditor. Grade the draft below and return STRICT JSON only.

Hard compliance (any violation -> "Compliance_Status":"Fail", cap Listing_Quality_Score at 6.9):
- Title <= 200 chars
- No banned symbols: ! $ ? _ {{ }} ^ ¬ ¦
- No emojis
- No warranty / refund / guarantee language
- Root word in title not repeated > 2 times

Score three sub-dimensions 0-10:
- market_insight_50: scenario richness, persona, pain coverage (weight 0.5)
- product_feature_30: FABE — specs translated to benefits, not parameter dumps (weight 0.3)
- keyword_seo_20: natural keyword embedding, no stuffing (weight 0.2)

Output schema (no markdown, no prose):
{{
  "Listing_Quality_Score": <0-10>,
  "Compliance_Status": "Pass" | "Fail",
  "score_breakdown": {{
    "market_insight_50": <0-10>,
    "product_feature_30": <0-10>,
    "keyword_seo_20": <0-10>
  }},
  "Compliance_Violations": [string, ...],
  "critique": "one-sentence summary"
}}

TITLE:
{title}

BULLETS:
{bullets}
"""


async def _llm_score(title: str, bullets: list[str]) -> Optional[dict]:
    try:
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from models import claude_sonnet  # type: ignore
        from langchain_core.messages import HumanMessage  # type: ignore

        bullet_block = "\n".join(f"{i}. {b}" for i, b in enumerate(bullets, 1))
        resp = await claude_sonnet.ainvoke([
            HumanMessage(content=_LLM_SCORER_PROMPT.format(title=title, bullets=bullet_block))
        ])
        raw = (resp.content or "").strip()
        raw = re.sub(r"^```[\w]*\n?", "", raw)
        raw = re.sub(r"\n?```$", "", raw).strip()
        return json.loads(raw)
    except Exception as e:
        print(f"[kb_scorer] LLM fallback -> heuristic: {type(e).__name__}: {e}")
        return None


def _label_for(score: float, compliance: str) -> str:
    if compliance == "Fail" or score <= 5.0:
        return "anti_pattern"
    if compliance == "Pass" and score >= 9.0:
        return "golden_sample"
    return "neutral"


async def score_sample(
    title: str,
    bullets: list[str],
    use_llm: bool = True,
) -> dict:
    """Return a dict ready to be merged into a sample JSON record.

    Keys:
      quality_score (float, 0-10)
      compliance    ("Pass" | "Fail")
      score_breakdown (dict)
      label         ("golden_sample" | "anti_pattern" | "neutral")
      violations    (list[str])
      method        ("llm" | "heuristic")
    """
    title = (title or "").strip()
    bullets = [str(b).strip() for b in (bullets or []) if str(b).strip()]

    title_ok, title_v = _title_compliance(title)
    bullet_v = _bullet_compliance(bullets)
    hard_violations = title_v + bullet_v

    if use_llm:
        llm = await _llm_score(title, bullets)
        if llm:
            score = float(llm.get("Listing_Quality_Score", 0.0))
            compliance = llm.get("Compliance_Status", "Fail")
            violations = list(llm.get("Compliance_Violations", [])) + hard_violations
            if hard_violations:
                compliance = "Fail"
                score = min(score, 6.9)
            return {
                "quality_score": round(score, 2),
                "compliance": compliance,
                "score_breakdown": llm.get("score_breakdown", {}),
                "label": _label_for(score, compliance),
                "violations": violations,
                "method": "llm",
                "critique": llm.get("critique", ""),
            }

    breakdown = _heuristic_score(title, bullets)
    score = breakdown["weighted"]
    compliance = "Fail" if hard_violations else "Pass"
    if compliance == "Fail":
        score = min(score, 6.9)
    return {
        "quality_score": round(score, 2),
        "compliance": compliance,
        "score_breakdown": breakdown,
        "label": _label_for(score, compliance),
        "violations": hard_violations,
        "method": "heuristic",
        "critique": "",
    }
