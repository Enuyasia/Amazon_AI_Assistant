# -*- coding: utf-8 -*-
import os
import sys
import json
import re
import asyncio
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from amazon_workflow.state import WorkflowState
from models import gpt_5_4
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import interrupt
from langgraph.store.base import BaseStore
from amazon_workflow.nodes.utils import ensure_str
from amazon_workflow.memory.namespaces import (
    LISTING_SEMANTIC, LISTING_EPISODIC,
    search_memories, render_memories, put_semantic, put_episodic,
)
from amazon_workflow.memory.prompts import LISTING_REFLECT_SYSTEM


LISTING_DRAFT_SYSTEM = """\
You are a top Amazon US Listing copywriter, expert in A10 algorithm, COSMO semantic graph, Rufus AI semantic matching, and JTBD theory.
You write directly in English for the Amazon US marketplace. Do NOT output any Chinese characters — no bilingual phrases, no parenthetical Chinese, no Chinese keyword stuffing like "magnetic bluetooth tracker 磁吸蓝牙防丢器".

# Methodology

## Title Rules (max 200 chars)
- Format: [Brand] + [Main Keyword] + [Core Attribute 1] + [Core Attribute 2] + [Secondary Keyword] + [Differentiator]
- Main keyword near the front (after brand)
- No ALL CAPS except brand
- No promotional claims ("Best", "#1", "Top")
- Include size/color/quantity if search-relevant

## Bullet Point Rules (max 500 chars each)
- Format: [BENEFIT IN CAPS] - Benefit explanation + natural keyword embedding
- Bullet 1: Main function + main keyword
- Bullet 2: Core use scenario + secondary keyword
- Bullet 3: Quality / material / trust signal
- Bullet 4: Package contents or compatibility
- Bullet 5: Differentiator / social proof (NO warranty or refund language)
- Each bullet embeds at least 1 target keyword naturally; specs are evidence for benefits, not standalone selling points.

## Keyword Coverage Strategy
- Traffic keywords must appear in title; conversion keywords distributed across bullets.
- Integrate each keyword ONCE, in a complete English sentence. No comma-spliced keyword lists. No synonym stacking (Finder/Locator/Tracker piled together).
- Do not repeat the same keyword.

## Content Composition (50 / 30 / 20) — mandatory
The bullets and title together must read roughly:
- 50% Market Insight — scenarios, personas, pain/gain framing. Sources: Market Research Report, Competitor Whitepaper, Reference B golden-sample scenarios.
- 30% Product Feature (FABE) — spec translated into user benefit. Source: Product Spec. Parameter dumps (only spec, no benefit) are a violation.
- 20% Keyword SEO — traffic keywords in title, conversion keywords spread across bullets. Source: Keyword Matrix.
If the draft is more than ~40% raw spec lines, you are composing wrong — rewrite.

## Using Reference A and Reference B
- Reference A (Tactical Anchor) tells you WHAT the current market is rewarding this run. Use it to decide which buying points to lead with, which scenarios dominate, which pain points to neutralize.
- Reference B (Quality Benchmark) tells you HOW a 9-point listing reads and how a 5-point listing fails. Learn the EXPRESSION STYLE — sentence cadence, benefit framing, scenario concreteness. Learn nothing factual from it.
- Do NOT copy any sentence verbatim from A or B. Do not reuse their brand names or numbers.

## Prohibited
- No empty marketing words (Premium, Revolutionary, Best-in-class)
- No meaningless spec stacking
- No false or unverifiable claims
- No competitor brand names
- No Chinese characters anywhere in the output

## Anti-fabrication (critical)
Every number (range in feet, battery life in months, weight in oz, dB, IP rating, connection distance) and every named device or OS version MUST come from the provided product spec, market research, or competitor whitepaper. If a number is not in the source, write qualitatively ("long battery life", "lightweight") rather than inventing precision. When naming compatible devices, showcase recent flagships (e.g., iPhone 15 / iPad Pro / iOS 17+), NOT legacy models older than ~3 years.
References A and B are NOT a source of truth — never borrow numbers or device models from them.

# Output Format (in English)

## Title
[Complete English title, 150-200 chars]

## Bullet Points
1. [BENEFIT] - Detailed English description with natural keyword embedding
2. [BENEFIT] - ...
3. [BENEFIT] - ...
4. [BENEFIT] - ...
5. [BENEFIT] - ...

## Keyword Coverage Check
| Keyword | Title | Bullets | Status |
|---------|-------|---------|--------|
(List coverage of main keywords)

# Constraints
- Output in English only. Use imperial units. Must be production-ready."""


async def generate_listing_draft(state: WorkflowState, *, store: BaseStore | None = None) -> dict:
    print("[listing_draft] Generating title and bullet points draft (English)...")
    query = (state.get("distilled_spec", "") or "") + "\n" + (state.get("keyword_matrix", "") or "")
    semantic = await search_memories(store, LISTING_SEMANTIC, query, limit=3)
    episodic = await search_memories(store, LISTING_EPISODIC, query, limit=2)
    memory_block = render_memories(semantic, episodic)
    if memory_block:
        print(f"[listing_draft] Injecting {len(semantic)} semantic + {len(episodic)} episodic memories.")

    refs = state.get("kb_references") or {}
    if not refs:
        # Scraper ran before KB wiring, or distilled_spec didn't classify —
        # rebuild from whatever we have so Stage 8 still gets Reference B.
        try:
            from amazon_workflow.knowledge_base import (
                build_listing_references,
                classify_leaf,
            )
            leaf = state.get("kb_leaf") or (await classify_leaf(
                state.get("distilled_spec", "")
            )).get("leaf", "")
            if leaf:
                tactical = [str(x)[:600] for x in (state.get("scraped_competitors") or [])]
                refs = build_listing_references(leaf=leaf, tactical_competitors=tactical)
                print(f"[listing_draft] rebuilt KB references on-the-fly for leaf={leaf}")
        except Exception as e:
            print(f"[listing_draft] KB reference rebuild failed: {type(e).__name__}: {e}")
            refs = {}

    reference_block = refs.get("prompt_block", "")
    reference_section = (
        f"\n\n{reference_block}"
        if reference_block
        else "\n\n## Reference A/B (unavailable this run — rely on sources only)"
    )

    user_content = (
        f"## Keyword Matrix\n{state.get('keyword_matrix', '')}\n\n"
        f"## Market Research Report\n{state.get('market_research_final', '')}\n\n"
        f"## Competitor Whitepaper (summary)\n{state.get('competitor_whitepaper', '')[:2000]}\n\n"
        f"## Product Spec\n{state.get('distilled_spec', '')}"
        f"{reference_section}"
    )
    if memory_block:
        user_content = memory_block + "\n---\n\n" + user_content

    messages = [
        SystemMessage(content=LISTING_DRAFT_SYSTEM),
        HumanMessage(content=user_content),
    ]
    try:
        response = await asyncio.wait_for(gpt_5_4.ainvoke(messages), timeout=240)
        content = response.content
    except asyncio.TimeoutError:
        print("[listing_draft] TIMEOUT after 240s.")
        content = ""
    return {
        "listing_draft": content,
        "current_node": "generate_listing_draft",
    }


LISTING_CRITIC_SYSTEM = """\
You are an Amazon US Listing compliance and quality auditor. Evaluate the English draft below and return STRICT JSON only.

# Hard compliance rules (any violation -> Compliance_Status:"Fail", score capped at 6.9)
1. Title under 200 characters (spaces included).
2. No root noun or verb repeated more than 2 times in the title (Tracker/Trackers count as one).
3. No banned symbols in title or bullets: ! $ ? _ { } ^ ¬ ¦
4. No emojis.
5. No warranty / refund / guarantee language ("Lifetime Warranty", "100% Satisfaction", "Money Back", "Full Refund", etc.).
6. No Chinese characters anywhere.

# Anti-fabrication
7. Every number (feet, months, oz, dB, IP rating, hours) and every named device/OS version in the draft MUST appear in the Source of Truth you are given. Flag each unsupported number as "fabricated_number:<value>" and each unsupported device as "fabricated_device:<name>".
8. Flag "outdated_device_anchor" if the listing anchors compatibility on devices older than ~3 years (e.g., iPhone 6s, iPhone 7, iOS 14.x in a 2026 listing).

# Quality signals (affect score, not hard fails)
- Natural Amazon-buyer English; no keyword stuffing or synonym piling (Finder/Locator/Tracker).
- Bullets follow Feature -> Benefit, not a dry parameter dump.
- Scenarios feel real and varied (commute, travel, home, gifting).

# Content composition check (50 / 30 / 20)
Target mix across title + bullets:
- ~50% Market Insight (scenarios, personas, pain/gain framing)
- ~30% Product Feature (spec translated into benefit — FABE)
- ~20% Keyword SEO (natural keyword embedding)
If raw-spec statements (spec given without a benefit) look like more than ~40% of the content, add "content_balance_spec_heavy" to Compliance_Violations and lower the score. Dry comma-spliced spec lists count as spec_heavy regardless of ratio.

# Output: ONE JSON object, no markdown fences, no prose.
{
  "Listing_Quality_Score": 0.0,
  "Compliance_Status": "Pass" | "Fail",
  "Character_Count_Title": 0,
  "Compliance_Violations": ["..."],
  "Critique": "one short paragraph of actionable analysis",
  "Improvement_Directives": ["concrete directive 1", "..."]
}
All string values must be written in Chinese so the Chinese operator can act on them directly."""


def _extract_json_object(raw: str) -> dict:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[\w]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text).strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:
            pass
    return {
        "Listing_Quality_Score": 0.0,
        "Compliance_Status": "Fail",
        "Character_Count_Title": 0,
        "Compliance_Violations": ["critic_output_unparseable"],
        "Critique": text[:2000],
        "Improvement_Directives": [],
    }


async def _invoke_critic_once(messages) -> dict:
    response = await asyncio.wait_for(gpt_5_4.ainvoke(messages), timeout=300)
    return _extract_json_object(ensure_str(response.content))


async def listing_self_critique(state: WorkflowState) -> dict:
    print("[listing_critic] Running LLM self-critique on draft...")
    draft = state.get("listing_draft", "")
    source_block = (
        "===== SOURCE OF TRUTH (only cite facts from here) =====\n"
        f"## Product Spec\n{state.get('distilled_spec', '')}\n\n"
        f"## Market Research\n{state.get('market_research_final', '')[:3000]}\n\n"
        f"## Competitor Whitepaper (summary)\n{state.get('competitor_whitepaper', '')[:2000]}\n"
        "===== END SOURCE =====\n"
    )
    messages = [
        SystemMessage(content=LISTING_CRITIC_SYSTEM),
        HumanMessage(content=(
            "Audit the following English Amazon listing draft against the source of truth. "
            "Return ONLY the JSON object defined in your system prompt.\n\n"
            f"{source_block}\n"
            f"===== LISTING DRAFT (English) =====\n{draft}\n===== END DRAFT ====="
        )),
    ]

    critique_obj = None
    last_err = None
    for attempt in (1, 2):
        try:
            critique_obj = await _invoke_critic_once(messages)
            print(f"[listing_critic] attempt {attempt} ok — score={critique_obj.get('Listing_Quality_Score')} compliance={critique_obj.get('Compliance_Status')}")
            break
        except asyncio.TimeoutError:
            last_err = "timeout"
            print(f"[listing_critic] attempt {attempt} TIMEOUT after 300s.")
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"
            print(f"[listing_critic] attempt {attempt} ERROR: {last_err}")

    if critique_obj is None:
        critique_obj = {
            "Listing_Quality_Score": 0.0,
            "Compliance_Status": "Skipped",
            "Character_Count_Title": 0,
            "Compliance_Violations": [f"critic_{last_err or 'failed'}"],
            "Critique": "LLM 自审未完成，已跳过；请人工直接审核草稿。",
            "Improvement_Directives": [],
        }

    critique_json = json.dumps(critique_obj, ensure_ascii=False, indent=2)
    return {
        "listing_self_critique": critique_json,
        "current_node": "listing_self_critique",
    }


async def listing_self_revise(state: WorkflowState) -> dict:
    draft = state.get("listing_draft", "")
    critique_json = state.get("listing_self_critique", "")
    audit_round = int(state.get("listing_self_audit_round", 0) or 0)
    next_round = audit_round + 1
    print(f"[listing_self_revise] Round {next_round} rewrite starting...")

    system_prompt = (
        "You are an Amazon US Listing rewriter. The critic JSON below lists compliance violations and improvement directives. "
        "Rewrite the draft in natural English to resolve EVERY compliance violation and address EVERY directive, preserving what already works.\n\n"
        "# Hard rules\n"
        "- Output English only. No Chinese characters anywhere.\n"
        "- Title under 200 chars; no root word repeated more than 2 times; no banned symbols (! $ ? _ { } ^ ¬ ¦); no emojis; no warranty/refund/guarantee language.\n"
        "- Keep the section structure: ## Title / ## Bullet Points / ## Keyword Coverage Check.\n"
        "- DO NOT invent numbers (ft, months, oz, dB, IP) or device/OS versions not in the Source of Truth. Prefer qualitative language when the source has no number.\n"
        "- DO NOT anchor compatibility on devices older than ~3 years; prefer recent flagships (iPhone 15 / iPad Pro / iOS 17+).\n"
        "- Integrate each keyword ONCE in a complete English sentence; no comma-spliced keyword lists; no synonym piling.\n"
        "- Imperial units.\n\n"
        "Output only the rewritten listing in the same format. No explanations, no JSON, no preamble."
    )
    source_block = (
        "## Source of Truth (facts you may cite — do not invent anything beyond this)\n"
        f"### Product Spec\n{state.get('distilled_spec', '')}\n\n"
        f"### Market Research\n{state.get('market_research_final', '')[:3000]}\n\n"
        f"### Competitor Whitepaper (summary)\n{state.get('competitor_whitepaper', '')[:2000]}"
    )
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=(
            f"{source_block}\n\n"
            f"## Original Draft\n{draft}\n\n"
            f"## Critic Report (JSON)\n{critique_json}"
        )),
    ]
    try:
        response = await asyncio.wait_for(gpt_5_4.ainvoke(messages), timeout=240)
        rewritten = response.content
    except asyncio.TimeoutError:
        print("[listing_self_revise] TIMEOUT after 240s — passing draft through.")
        rewritten = draft
    except Exception as e:
        print(f"[listing_self_revise] ERROR: {e} — passing draft through.")
        rewritten = draft
    return {
        "listing_draft": rewritten,
        "listing_self_audit_round": next_round,
        "current_node": "listing_self_revise",
    }


def route_self_audit(state: WorkflowState) -> str:
    critique_json = state.get("listing_self_critique", "")
    try:
        obj = json.loads(critique_json) if critique_json else {}
    except Exception:
        obj = {}
    status = obj.get("Compliance_Status", "")
    violations = obj.get("Compliance_Violations", []) or []
    try:
        score = float(obj.get("Listing_Quality_Score", 0.0))
    except Exception:
        score = 0.0
    audit_round = int(state.get("listing_self_audit_round", 0) or 0)

    if status == "Skipped":
        print("[route_self_audit] Critic skipped -> approved (human review).")
        return "approved"
    if status == "Pass" and score >= 8.0 and not violations:
        print(f"[route_self_audit] Pass + score={score} >= 8.0 + no violations -> approved.")
        return "approved"
    if audit_round >= 2:
        print(f"[route_self_audit] Max self-revise rounds reached ({audit_round}) -> approved.")
        return "approved"
    print(f"[route_self_audit] status={status} score={score} violations={len(violations)} round={audit_round} -> revise.")
    return "revise"


def listing_human_review(state: WorkflowState) -> dict:
    print("[listing_review] Waiting for user review of English title and bullet points...")
    rnd = state.get("listing_review_round", 0) + 1
    critique_json = state.get("listing_self_critique", "")
    critique_block = ""
    if critique_json:
        try:
            obj = json.loads(critique_json)
            score = obj.get("Listing_Quality_Score", "?")
            status = obj.get("Compliance_Status", "?")
            char_count = obj.get("Character_Count_Title", "?")
            violations = obj.get("Compliance_Violations", []) or []
            directives = obj.get("Improvement_Directives", []) or []
            critique_block = (
                "### LLM 自审报告（参考）\n"
                f"- 质量分：**{score} / 10**\n"
                f"- 合规状态：**{status}**\n"
                f"- 标题字符数：{char_count}\n"
            )
            if violations:
                critique_block += "- 合规违规：\n" + "\n".join(f"  - {v}" for v in violations) + "\n"
            if directives:
                critique_block += "- 改进建议：\n" + "\n".join(f"  - {d}" for d in directives) + "\n"
            critique_block += "\n---\n\n"
        except Exception:
            critique_block = ""

    feedback = ensure_str(interrupt({
        "type": "listing_review",
        "title": f"Title & Bullet Points Review (Round {rnd}/5)",
        "content": (
            f"{critique_block}"
            f"## Title and Bullet Points (English, post self-revise)\n\n{state['listing_draft']}\n\n"
            "---\n"
            "Please review:\n"
            "- Click Approve if satisfied\n"
            "- Fill in feedback and click Revise if changes needed"
        ),
        "round": rnd,
        "actions": [
            {"id": "approve", "label": "Approve", "style": "primary"},
            {"id": "revise", "label": "Revise", "style": "default"},
        ],
    }))
    return {
        "listing_review_feedback": feedback,
        "listing_review_round": rnd,
        "current_node": "listing_human_review",
    }


def route_listing_review(state: WorkflowState) -> str:
    feedback = ensure_str(state.get("listing_review_feedback", "")).strip()
    rnd = state.get("listing_review_round", 1)
    approve_keywords = {"approve", "ok", "pass", "yes", "good", "done",
                        "通过", "没问题", "可以", "确认", "好的"}
    if feedback.lower() in approve_keywords or feedback.lower().startswith("approve"):
        return "approved"
    if rnd >= 5:
        print(f"[route_listing_review] Max review rounds reached ({rnd}) -> approved.")
        return "approved"
    return "revise"


async def revise_listing(state: WorkflowState) -> dict:
    print("[listing_revise] Revising English listing based on user feedback...")
    system_prompt = (
        "You are an Amazon US Listing revision expert. Revise the English title and bullet points based on the user's feedback. "
        "Only change what the user pointed out. Output the complete revised title and bullet points in English. "
        "No Chinese characters. Imperial units."
    )
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=(
            f"## Current Title and Bullet Points (English)\n{state['listing_draft']}\n\n"
            f"## User Feedback\n{state['listing_review_feedback']}"
        )),
    ]
    response = await gpt_5_4.ainvoke(messages)
    return {
        "listing_draft": response.content,
        "current_node": "revise_listing",
    }


def finalize_listing_approved(state: WorkflowState) -> dict:
    return {
        "listing_final": state.get("listing_draft", ""),
        "current_node": "finalize_listing",
    }


async def reflect_listing(state: WorkflowState, *, store: BaseStore | None = None) -> dict:
    """Distill semantic + episodic memories from the approved listing. Runs only after
    human approval, so only validated results shape future runs."""
    if store is None:
        print("[reflect_listing] No store; skipping.")
        return {"current_node": "reflect_listing"}
    spec = state.get("distilled_spec", "") or ""
    draft = state.get("listing_draft", "") or ""
    final = state.get("listing_final", "") or ""
    feedback = state.get("listing_review_feedback", "") or ""
    if not (spec and final):
        print("[reflect_listing] Missing spec or final; skipping.")
        return {"current_node": "reflect_listing"}

    user = (
        f"## Product Spec\n{spec[:2000]}\n\n"
        f"## Initial Draft\n{draft[:3000]}\n\n"
        f"## Approved Final\n{final[:3000]}\n\n"
        f"## Reviewer Feedback (may be empty)\n{feedback[:1500]}"
    )
    messages = [SystemMessage(content=LISTING_REFLECT_SYSTEM), HumanMessage(content=user)]
    try:
        resp = await asyncio.wait_for(gpt_5_4.ainvoke(messages), timeout=120)
        obj = _extract_json_object(ensure_str(resp.content))
    except Exception as e:
        print(f"[reflect_listing] reflection LLM failed: {e}; skipping write.")
        return {"current_node": "reflect_listing"}

    semantic_items = obj.get("semantic") or []
    key_decisions = obj.get("key_decisions") or []
    written = 0
    for item in semantic_items[:3]:
        if isinstance(item, dict):
            text = ensure_str(item.get("text", ""))
            tags = item.get("tags") or []
            await put_semantic(store, LISTING_SEMANTIC, text, tags if isinstance(tags, list) else [])
            if text:
                written += 1
    await put_episodic(store, LISTING_EPISODIC,
                       product=spec, final=final, key_decisions=key_decisions)
    print(f"[reflect_listing] wrote {written} semantic + 1 episodic memory.")
    return {"current_node": "reflect_listing"}


async def generate_listing_chinese(state: WorkflowState) -> dict:
    """Translate finalized English listing into Chinese for the operator's reference."""
    print("[listing_chinese] Translating English listing into Chinese...")
    english_listing = state.get("listing_final", "")
    system_prompt = (
        "You are a professional Amazon Listing translator. Translate the following English title and bullet points into fluent Simplified Chinese for internal reference.\n\n"
        "# Rules\n"
        "- Content must match the English version exactly, nothing added or removed.\n"
        "- Keep the same section structure (## Title / ## Bullet Points).\n"
        "- Use natural Chinese e-commerce language for Chinese reviewers to understand.\n"
        "- Keep product names, brand, technical tokens (IPX6, CR2032, Bluetooth) in English where that is standard in Chinese product copy.\n"
        "- Use imperial units to match the English version.\n\n"
        "# Output Format\n"
        "## 标题\n[中文标题]\n\n"
        "## 五点描述\n1. [第一点]\n2. [第二点]\n3. [第三点]\n4. [第四点]\n5. [第五点]"
    )
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=f"English version:\n{english_listing}"),
    ]
    try:
        response = await asyncio.wait_for(gpt_5_4.ainvoke(messages), timeout=180)
        translated = response.content
    except Exception as e:
        print(f"[listing_chinese] ERROR: {e} — leaving translation empty.")
        translated = ""
    return {
        "listing_chinese": translated,
        "current_node": "generate_listing_chinese",
    }
