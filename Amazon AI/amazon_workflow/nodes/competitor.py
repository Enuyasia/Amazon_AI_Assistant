# -*- coding: utf-8 -*-
"""
Nodes 8-10: dedup + LLM competitive relevance scoring + brand classification -> human review -> parse selection
"""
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
from amazon_workflow.nodes.utils import ensure_str


def _safe_int(s: str) -> int:
    digits = re.sub(r'[^\d]', '', str(s))
    return int(digits) if digits else 0


def _find_asin_col(cells: list) -> int:
    for i, c in enumerate(cells):
        plain = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', c).strip()
        if re.match(r'^B0[A-Z0-9]{8}$', plain):
            return i
    return -1


def _parse_top30_rows(table_text: str) -> list:
    rows = []
    header_cells = []

    for line in table_text.strip().split('\n'):
        if not line.startswith('|'):
            continue
        cells = [c.strip() for c in line.split('|')[1:-1]]
        if not cells:
            continue
        if all(re.match(r'^[-: ]+$', c) for c in cells if c):
            continue

        asin_col = _find_asin_col(cells)
        if asin_col == -1:
            header_cells = [c.lower() for c in cells]
            continue

        raw_asin_cell = cells[asin_col]
        asin = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', raw_asin_cell).strip()

        def col_idx(keywords):
            for kw in keywords:
                for i, h in enumerate(header_cells):
                    if kw in h:
                        return i
            return -1

        title_col = col_idx(['title'])
        sales_col = col_idx(['sales', 'monthly'])
        price_col = col_idx(['price'])

        def get_cell(idx):
            return cells[idx] if 0 <= idx < len(cells) else ''

        if title_col == -1:
            title_col = asin_col + 1
        if sales_col == -1:
            sales_col = asin_col + 2
        if price_col == -1:
            price_col = asin_col + 3

        rows.append({
            'asin': asin,
            'title': get_cell(title_col),
            'monthly_sales': _safe_int(get_cell(sales_col)),
            'price': get_cell(price_col) or 'N/A',
        })
    return rows


async def _llm_dedup_variants(rows: list, spec_text: str) -> list:
    """
    Use LLM to identify and remove color/quantity/size variants.
    Returns deduplicated rows (keep highest-sales representative per product).
    """
    if len(rows) <= 5:
        return rows

    items = "\n".join(
        f"{i+1}. ASIN={r['asin']} | Sales={r['monthly_sales']} | Price={r['price']} | Title={r['title'][:80]}"
        for i, r in enumerate(rows)
    )

    dedup_prompt = (
        "# Task: Remove exact product variants ONLY\n\n"
        "Below is a list of Amazon products. Your job is to remove STRICT duplicates only.\n\n"
        "## STRICT Rules (be conservative - when in doubt, KEEP the item)\n"
        "- REMOVE only if: SAME brand + SAME core product name + ONLY differs in color/quantity/pack size\n"
        "- KEEP if: different brand, different product type, different core function, different form factor\n"
        "- KEEP if: you are unsure whether they are the same product\n"
        "- For each duplicate group, keep the item with the HIGHEST monthly sales\n"
        "- It is better to keep too many than to remove too many\n\n"
        "## Examples of what to REMOVE:\n"
        "- 'Tile Mate (1-pack)' and 'Tile Mate (4-pack)' -> same product, remove lower-sales one\n"
        "- 'AirTag Black' and 'AirTag White' -> same product, remove lower-sales one\n\n"
        "## Examples of what to KEEP:\n"
        "- 'Tile Mate' and 'Tile Pro' -> different models, keep both\n"
        "- 'GPS Tracker' and 'Bluetooth Tracker' -> different technology, keep both\n"
        "- 'Pet Tracker' and 'Luggage Tracker' -> different use case, keep both\n\n"
        "Output ONLY a JSON array of item numbers (1-based) to KEEP, sorted ascending.\n"
        "Example: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]\n"
        "No markdown, no explanation.\n\n"
        "## Product List\n"
        f"{items}"
    )

    try:
        resp = await gpt_5_4.ainvoke([HumanMessage(content=dedup_prompt)])
        raw = resp.content.strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```[\w]*\n?", "", raw)
            raw = re.sub(r"\n?```$", "", raw)
        keep_indices = json.loads(raw.strip())
        if isinstance(keep_indices, list) and len(keep_indices) >= 3:
            kept = [rows[i-1] for i in keep_indices if 1 <= i <= len(rows)]
            removed = len(rows) - len(kept)
            print(f"[dedup] Removed {removed} variants, kept {len(kept)} unique products")
            return kept
    except Exception as e:
        print(f"[dedup] LLM dedup failed: {e}, skipping dedup")

    return rows


async def score_similarity(state: WorkflowState) -> dict:
    """
    Step 1: LLM dedup (remove color/qty variants)
    Step 2: LLM competitive relevance scoring with full product spec
    Step 3: LLM brand classification
    """
    print("[similarity] Parsing competitor table...")
    rows = _parse_top30_rows(state.get('top30_table', ''))
    if not rows:
        return {"similarity_table": state.get('top30_table', ''), "current_node": "score_similarity"}

    spec_text = state.get('distilled_spec', '')

    # Step 1: Dedup variants
    print(f"[similarity] Deduplicating {len(rows)} competitors...")
    rows = await _llm_dedup_variants(rows, spec_text)

    # Step 2: LLM competitive relevance scoring with full spec
    print(f"[similarity] Scoring relevance for {len(rows)} competitors...")
    competitor_list = "\n".join(
        f"{i+1}. ASIN={r['asin']} | Price={r.get('price','N/A')} | Sales={r['monthly_sales']} | Title={r['title'][:100]}"
        for i, r in enumerate(rows)
    )

    scoring_prompt = (
        "# Task: Competitive Relevance Scoring\n\n"
        "Score each competitor's relevance to OUR product on a 0-100 scale.\n\n"
        "## Scoring Dimensions\n"
        "1. Product category match (0-35): Is it the exact same product type? "
        "Same category = 30-35, adjacent category = 15-25, different category = 0-10\n"
        "2. Core function match (0-30): Does it solve the same problem with similar mechanism? "
        "Identical function = 25-30, similar = 15-20, different = 0-10\n"
        "3. Target customer match (0-20): Same buyer persona, use case, and need? "
        "Same = 18-20, overlapping = 10-15, different = 0-8\n"
        "4. Price range match (0-15): Within 1.5x price = 13-15, within 3x = 7-10, beyond 3x = 0-5\n\n"
        "## Key Principle\n"
        "Be STRICT. Only products that directly compete for the same customer purchase decision "
        "should score above 70. Accessories, complementary products, or loosely related items "
        "should score below 50.\n\n"
        "## Our Product Specification\n"
        f"{spec_text[:2000]}\n\n"
        "## Competitor List\n"
        f"{competitor_list}\n\n"
        "## Output\n"
        "Output ONLY a JSON array of integers (0-100), one score per competitor, in order.\n"
        "Example: [92, 88, 75, 60, 45, 30, ...]\n"
        "No markdown, no explanation, just the JSON array."
    )

    try:
        resp = await gpt_5_4.ainvoke([HumanMessage(content=scoring_prompt)])
        raw = resp.content.strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```[\w]*\n?", "", raw)
            raw = re.sub(r"\n?```$", "", raw)
        scores_list = json.loads(raw.strip())
        for i, row in enumerate(rows):
            row['similarity'] = int(scores_list[i]) if i < len(scores_list) else 50
    except Exception as e:
        print(f"[similarity] Scoring error: {e}, using default 50")
        for row in rows:
            row['similarity'] = 50

    # Step 3: Brand classification
    print("[similarity] Brand classification...")
    brand_prompt = (
        "Classify each product title's brand as 'major' (well-known global brand) or 'third' (third-party/private label).\n"
        "Major brands include: Apple, Samsung, Sony, Bose, JBL, Anker, Logitech, Microsoft, Google, Amazon, "
        "Philips, Dyson, Nike, Adidas, LG, Panasonic, Xiaomi, Huawei, DJI, GoPro, Beats, Tile, Life360, "
        "Sennheiser, Bang & Olufsen, Garmin, Fitbit, Ring, Nest, etc.\n\n"
        "Output ONLY a JSON array of 'major' or 'third', one per item, in order.\n"
        "Example: [\"third\", \"major\", \"third\"]\n\n"
        "Product titles:\n" + "\n".join(f"{i+1}. {r['title']}" for i, r in enumerate(rows))
    )
    try:
        resp = await gpt_5_4.ainvoke([HumanMessage(content=brand_prompt)])
        raw_brands = resp.content.strip()
        if raw_brands.startswith("```"):
            raw_brands = re.sub(r"^```[\w]*\n?", "", raw_brands)
            raw_brands = re.sub(r"\n?```$", "", raw_brands)
        brands = json.loads(raw_brands.strip())
        for i, row in enumerate(rows):
            row['brand_type'] = brands[i] if i < len(brands) else 'third'
    except Exception:
        for row in rows:
            row['brand_type'] = 'third'

    # Step 4: Sort by similarity desc, then sales desc
    rows.sort(key=lambda x: (-x['similarity'], -x['monthly_sales']))

    # Step 5: Build output table - Title has hyperlink, Score at far right, all centered
    lines = ["| # | ASIN | Title | Brand | Monthly Sales | Price | Score |",
             "|:---:|:---:|:---|:---:|---:|:---:|:---:|"]
    for i, r in enumerate(rows):
        url = f"https://www.amazon.com/dp/{r['asin']}"
        brand_label = "Major" if r['brand_type'] == 'major' else "3P"
        title_display = r['title'][:80] if len(r['title']) > 80 else r['title']
        lines.append(
            f"| {i+1} | {r['asin']} | [{title_display}]({url}) | {brand_label} | "
            f"{r['monthly_sales']:,} | {r.get('price','N/A')} | {r['similarity']} |"
        )

    table = "\n".join(lines)
    third_count = sum(1 for r in rows if r['brand_type'] == 'third')
    major_count = len(rows) - third_count
    scores = [r['similarity'] for r in rows]
    print(f"[similarity] Done: {len(rows)} unique products ({third_count} 3P + {major_count} major), score range: {min(scores)}-{max(scores)}")
    return {"similarity_table": table, "current_node": "score_similarity"}


def competitor_human_review(state: WorkflowState) -> dict:
    print("[competitor_review] Waiting for competitor selection...")
    feedback = ensure_str(interrupt({
        "type": "competitor_review",
        "title": "Competitor Selection",
        "content": (
            f"## Competitor Relevance Table\n\n{state['similarity_table']}\n\n"
            "Please review the competitors above and enter your selection:\n"
            "- Remove items 3,5,7\n"
            "- Keep only 1-10\n"
            "- Keep 1,2,4,6,8\n"
            "- Remove all with score below 60"
        ),
        "actions": [
            {"id": "confirm", "label": "Confirm Selection", "style": "primary"},
        ],
    }))
    return {
        "competitor_review_feedback": feedback,
        "current_node": "competitor_human_review",
    }


async def parse_competitor_selection(state: WorkflowState) -> dict:
    print("[parse_selection] Parsing selection instruction...")
    system_prompt = (
        "You are a selection instruction parser.\n"
        "Based on the user's instruction, determine which ASINs to keep from the competitor list.\n"
        "Supported formats:\n"
        "- 'Remove 3,5,7' -> delete items 3,5,7, keep the rest\n"
        "- 'Keep only 1-10' -> keep items 1 through 10\n"
        "- 'Keep 1,2,4,6,8' -> keep only these items\n"
        "- 'Remove all with score below 60' -> filter by score column\n"
        "Output ONLY a JSON array of ASINs to keep.\n"
        "Example: [\"B0CG53LVZB\",\"B00DQFGJR4\"]\n"
        "No markdown code blocks. If instruction is unclear, keep all ASINs."
    )

    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=(
            f"# Competitor List\n{state['similarity_table']}\n\n"
            f"# User Instruction\n{state['competitor_review_feedback']}"
        )),
    ]
    response = await gpt_5_4.ainvoke(messages)
    raw_text = response.content.strip()
    selected_asins = _parse_asin_json(raw_text)
    return {
        "selected_asins": selected_asins,
        "current_node": "parse_competitor_selection",
    }


def _build_selected_preview(similarity_table: str, selected_asins: list) -> str:
    """Build a small markdown preview showing which rows from similarity_table were kept."""
    if not selected_asins:
        return "_(未解析出任何 ASIN，将默认保留全部)_"
    keep = set(selected_asins)
    lines = similarity_table.strip().split("\n")
    header_lines = []
    kept_rows = []
    for i, line in enumerate(lines):
        if not line.startswith("|"):
            continue
        if i < 2:
            header_lines.append(line)
            continue
        cells = [c.strip() for c in line.split("|")[1:-1]]
        if any(re.search(r"B0[A-Z0-9]{8}", c) for c in cells):
            for c in cells:
                m = re.search(r"B0[A-Z0-9]{8}", c)
                if m and m.group(0) in keep:
                    kept_rows.append(line)
                    break
    if not kept_rows:
        return f"_(未在原表中匹配到选中 ASIN: {', '.join(selected_asins[:5])}...)_"
    return "\n".join(header_lines + kept_rows)


def competitor_confirm_review(state: WorkflowState) -> dict:
    """Show the user the actual list of ASINs the parser decided to keep,
    so they can confirm before the expensive scraping stage."""
    print("[competitor_confirm] Waiting for user to confirm parsed selection...")
    rnd = state.get("competitor_confirm_round", 0) + 1
    selected = state.get("selected_asins", []) or []
    preview = _build_selected_preview(state.get("similarity_table", ""), selected)

    feedback = ensure_str(interrupt({
        "type": "competitor_confirm",
        "title": f"Confirm Parsed Competitor Selection (Round {rnd}/5)",
        "content": (
            f"## Parsed Selection ({len(selected)} ASINs kept)\n\n"
            f"{preview}\n\n"
            f"ASIN list: `{', '.join(selected) if selected else '(empty)'}`\n\n"
            "---\n"
            "- Click **Confirm** to start scraping these competitors\n"
            "- Click **Revise** and re-enter your selection instruction if the parser got it wrong"
        ),
        "round": rnd,
        "actions": [
            {"id": "approve", "label": "Confirm", "style": "primary"},
            {"id": "revise", "label": "Revise", "style": "default"},
        ],
    }))
    return {
        "competitor_confirm_feedback": feedback,
        "competitor_confirm_round": rnd,
        "current_node": "competitor_confirm_review",
    }


def route_competitor_confirm(state: WorkflowState) -> str:
    feedback = ensure_str(state.get("competitor_confirm_feedback", "")).strip().lower()
    rnd = state.get("competitor_confirm_round", 1)
    approve_kw = {"approve", "confirm", "ok", "pass", "yes", "good", "done",
                  "通过", "没问题", "可以", "确认", "好的"}
    if feedback in approve_kw or feedback.startswith("approve") or feedback.startswith("confirm"):
        return "approved"
    if rnd >= 5:
        print(f"[route_competitor_confirm] Max rounds reached ({rnd}) -> approved.")
        return "approved"
    return "revise"


def _parse_asin_json(text: str) -> list:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[\w]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
        text = text.strip()
    try:
        arr = json.loads(text)
        if isinstance(arr, list):
            return [str(a) for a in arr]
    except Exception:
        pass
    return re.findall(r"B0[A-Z0-9]{8}", text)
