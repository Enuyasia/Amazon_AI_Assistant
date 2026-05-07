# -*- coding: utf-8 -*-
"""
Node 4-5: Keyword human review (interrupt) -> Keyword modifier
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from amazon_workflow.state import WorkflowState
from models import gemini_flash
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import interrupt
from amazon_workflow.nodes.utils import ensure_str


def keyword_human_review(state: WorkflowState) -> dict:
    """Human review for BSR category path."""
    print("[keyword_review] 等待用户审核BSR类目路径...")
    rnd = state.get("keyword_review_round", 0) + 1

    feedback = ensure_str(interrupt({
        "type": "keyword_review",
        "title": f"BSR类目路径审核 (Round {rnd}/5)",
        "content": (
            f"**BSR类目路径（用于竞品搜索）:** `{state['raw_keyword']}`\n\n"
            "---\n"
            "- 通过：点击「通过」\n"
            "- 修改：直接输入正确的Amazon BSR类目路径（如 Electronics GPS Finders Accessories Item Finders）"
        ),
        "round": rnd,
        "actions": [
            {"id": "approve", "label": "通过", "style": "primary"},
            {"id": "modify", "label": "修改", "style": "default"},
        ],
    }))

    return {
        "keyword_review_feedback": feedback,
        "keyword_review_round": rnd,
        "current_node": "keyword_human_review",
    }


def route_keyword_review(state: WorkflowState) -> str:
    feedback = ensure_str(state.get("keyword_review_feedback", "")).strip().lower()
    rnd = state.get("keyword_review_round", 1)
    approve_keywords = {"pass", "approve", "ok", "yes",
                        "通过", "可以", "没问题",
                        "就这个", "使用原结果"}
    if feedback in approve_keywords or feedback.startswith("approve"):
        return "approved"
    if rnd >= 5:
        print(f"[route_keyword_review] Max review rounds reached ({rnd}) -> approved.")
        return "approved"
    return "revise"


async def keyword_modifier(state: WorkflowState) -> dict:
    """Revise BSR category path based on human feedback, then return to review."""
    feedback = ensure_str(state.get("keyword_review_feedback", "")).strip()
    raw_keyword = state.get("raw_keyword", "")

    print("[keyword_modifier] Modifying category path based on feedback...")
    print(f"[keyword_modifier] Previous category: {raw_keyword}")
    print(f"[keyword_modifier] Human feedback: {feedback[:300]}")
    system_prompt = (
        "# Role\n"
        "You are a BSR category path finalizer.\n\n"
        "# Task\n"
        "Based on the system-generated BSR category path and human feedback, output the final category path.\n\n"
        "# Rules\n"
        "- Output ONLY the final Amazon US BSR category path\n"
        "- Use spaces to join levels (no > / : or punctuation)\n"
        "- 3-5 level words, must be a real Amazon US category\n"
        "- One line only, no explanation, no quotes, no markdown\n"
        "- Pick the category that fits the product; do not anchor to any example below.\n\n"
        "# Output Examples (illustrative only — do NOT copy):\n"
        "Home Kitchen Small Appliances Coffee Machines Espresso Machines\n"
        "Pet Supplies Dogs Collars Harnesses Leashes Harnesses\n"
        "Electronics GPS Finders Accessories Item Finders"
    )

    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=(
            f"## System Category Path\n{raw_keyword}\n\n"
            f"## Product Spec\n{state.get('distilled_spec', '')}\n\n"
            f"## Human Feedback\n{feedback}"
        )),
    ]
    response = await gemini_flash.ainvoke(messages)
    revised = response.content.strip()
    return {
        "raw_keyword": revised,
        "current_node": "keyword_modifier",
    }


def finalize_keyword_approved(state: WorkflowState) -> dict:
    """Copy approved raw_keyword to final_keyword for downstream competitor search."""
    return {
        "final_keyword": state.get("raw_keyword", ""),
        "current_node": "finalize_keyword_approved",
    }
