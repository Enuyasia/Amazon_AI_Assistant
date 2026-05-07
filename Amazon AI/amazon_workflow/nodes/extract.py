# -*- coding: utf-8 -*-
import os
import sys
import json
import re
import asyncio
import time
import traceback
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from amazon_workflow.state import WorkflowState
from models import gemini_pro, gemini_flash, gpt_5_4, gpt_5_5, claude_sonnet
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import interrupt
from amazon_workflow.nodes.utils import ensure_str


def parse_file(file_path: str) -> str:
    ext = os.path.splitext(file_path)[1].lower()

    if ext in ('.txt', '.md', '.csv'):
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            return f.read()

    elif ext == '.pdf':
        import pypdf
        reader = pypdf.PdfReader(file_path)
        return '\n'.join(page.extract_text() or '' for page in reader.pages)

    elif ext == '.docx':
        import docx
        doc = docx.Document(file_path)
        return '\n'.join(p.text for p in doc.paragraphs)

    elif ext == '.doc':
        try:
            import docx2txt
            return docx2txt.process(file_path)
        except ImportError:
            pass
        try:
            import win32com.client
            word = win32com.client.Dispatch('Word.Application')
            word.Visible = False
            d = word.Documents.Open(os.path.abspath(file_path))
            text = d.Content.Text
            d.Close(False)
            word.Quit()
            return text
        except Exception:
            pass
        with open(file_path, 'rb') as f:
            raw = f.read()
        text = raw.decode('gbk', errors='ignore')
        return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', ' ', text)

    elif ext == '.xlsx':
        import openpyxl
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        lines = []
        for sheet in wb.worksheets:
            lines.append(f"=== Sheet: {sheet.title} ===")
            for row in sheet.iter_rows(values_only=True):
                row_str = '\t'.join(str(c) if c is not None else '' for c in row)
                if row_str.strip():
                    lines.append(row_str)
        return '\n'.join(lines)

    elif ext == '.xls':
        import xlrd
        wb = xlrd.open_workbook(file_path)
        lines = []
        for sheet in wb.sheets():
            lines.append(f"=== Sheet: {sheet.name} ===")
            for row_idx in range(sheet.nrows):
                row = sheet.row_values(row_idx)
                row_str = '\t'.join(str(c) for c in row)
                if row_str.strip():
                    lines.append(row_str)
        return '\n'.join(lines)

    elif ext == '.pptx':
        from pptx import Presentation
        prs = Presentation(file_path)
        lines = []
        for slide in prs.slides:
            for shape in slide.shapes:
                if hasattr(shape, 'text'):
                    lines.append(shape.text)
        return '\n'.join(lines)

    else:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            return f.read()


def extract_document(state: WorkflowState) -> dict:
    file_path = state['file_path'].strip().strip('"').strip("'")
    print(f'[extract] Parsing: {file_path}')
    text = parse_file(file_path)
    return {'extracted_text': text, 'current_node': 'extract_document'}


async def distill_spec(state: WorkflowState) -> dict:
    print('[distill] Extracting product spec...')
    system_prompt = (
        "You are a product spec extraction tool for e-commerce operations.\n\n"
        "Extract information from the product spec sheet that has purchase decision value for Amazon buyers.\n\n"
        "Output format:\n"
        "## Product Name/Model\n[product name or model number in one line]\n\n"
        "## Core Product Functions\n"
        "- [Function A]: [one sentence description]\n\n"
        "Core Function vs Operation Method (very important):\n"
        "- Core function = what problem does the product solve for users, including any "
        "qualifier in the product name that narrows WHO it's for, WHAT it acts on, WHERE "
        "it's used, or HOW it's worn/mounted. Such qualifiers are part of the core function, "
        "not decoration. Examples of qualifier types (across many kinds of products): target "
        "user (kids / seniors / pet), target object (car / bike / luggage / door), use venue "
        "(outdoor / shower / kitchen), mounting (magnetic / wall-mounted / handheld / "
        "wearable), material (stainless / silicone). If the source document signals any such "
        "qualifier, preserve it verbatim.\n"
        "- Operation method = how users control the product (button steps, power on/off flow)\n"
        "- Only extract 'core functions', do NOT extract 'operation methods'\n\n"
        "Other rules:\n"
        "- Product Name/Model MUST be included verbatim when present in the source document. "
        "Do not drop qualifiers from the product name — they carry critical category signal.\n"
        "- Do NOT output electrical, thermal, or dimensional specifications "
        "(e.g. battery capacity, working voltage, MCU, flash/SRAM, weight, operating temperature, humidity). "
        "Skip any such section entirely — no '## 产品规格' or similar block.\n"
        "- Only output the two sections above (Product Name/Model and Core Product Functions)\n"
        "- Discard noise: ignore layout instructions, CSS, revision history\n"
        "- Output in Chinese (technical terms and product names may remain in English)\n"
        "- Do NOT include section headers with parenthetical explanations like (that product can do for users)"
    )
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=state['extracted_text']),
    ]
    response = await gemini_pro.ainvoke(messages)
    return {'distilled_spec': response.content, 'current_node': 'distill_spec'}


def spec_human_review(state: WorkflowState) -> dict:
    print('[spec_review] Waiting for user review of product spec...')
    rnd = state.get("spec_review_round", 0) + 1
    # Also pass the raw extracted text for display
    raw_text = state.get('extracted_text', '')
    feedback = ensure_str(interrupt({
        "type": "spec_review",
        "title": f"Product Spec Review (Round {rnd}/5)",
        "raw_content": raw_text[:3000],
        "content": (
            f"## Extracted Product Spec\n\n{state['distilled_spec']}\n\n"
            "---\n"
            "Please review the extracted spec above.\n"
            "- Is the core function complete?\n"
            "- Are the key parameters correct?\n"
            "- To revise: paste the corrected spec directly, or describe what to change"
        ),
        "round": rnd,
        "actions": [
            {"id": "approve", "label": "Approve", "style": "primary"},
            {"id": "revise", "label": "Revise", "style": "default"},
        ],
    }))
    return {
        "spec_review_feedback": feedback,
        "spec_review_round": rnd,
        "current_node": "spec_human_review",
    }


def route_spec_review(state: WorkflowState) -> str:
    feedback = ensure_str(state.get("spec_review_feedback", "")).strip().lower()
    rnd = state.get("spec_review_round", 1)
    approve_keywords = {"approve", "ok", "pass", "yes", "good", "done",
                        "\u901a\u8fc7", "\u6ca1\u95ee\u9898", "\u53ef\u4ee5", "\u786e\u8ba4", "\u597d\u7684"}
    if feedback in approve_keywords or feedback.startswith("approve"):
        return "approved"
    if rnd >= 5:
        print(f"[route_spec_review] Max review rounds reached ({rnd}) -> approved.")
        return "approved"
    return "revise"


async def apply_spec_feedback(state: WorkflowState) -> dict:
    feedback = ensure_str(state.get("spec_review_feedback", "")).strip()
    prev_spec = state.get("distilled_spec", "") or ""
    print(f"[spec_review] Previous spec ({len(prev_spec)} chars):\n{prev_spec[:600]}\n---")
    print(f"[spec_review] User feedback ({len(feedback)} chars):\n{feedback[:600]}\n---")

    if len(feedback) > 200 and ("##" in feedback or "\u529f\u80fd" in feedback or "\u53c2\u6570" in feedback):
        print('[spec_review] User provided revised spec directly, using as-is')
        return {'distilled_spec': feedback, 'current_node': 'apply_spec_feedback'}

    print('[spec_review] Re-extracting spec based on user feedback...')
    system_prompt = (
        "You are a product spec extraction tool. Revise the product spec extraction based on user feedback.\n"
        "Only change what the user pointed out, keep other correct content.\n"
        "Use imperial units. Output in Chinese."
    )
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=(
            f"# Current Spec\n{state['distilled_spec']}\n\n"
            f"# User Feedback\n{feedback}\n\n"
            f"# Original Document\n{state['extracted_text'][:3000]}"
        )),
    ]
    response = await gemini_pro.ainvoke(messages)
    return {'distilled_spec': response.content, 'current_node': 'apply_spec_feedback'}


async def _generate_category_single(state: WorkflowState) -> dict:
    """Original single-LLM BSR category generator. Kept as a fallback.

    generate_category() calls this if the debate path fails or is disabled.
    """
    spec = state.get('distilled_spec', '') or ''
    print(f'[category] Generating BSR category path from spec ({len(spec)} chars):\n{spec[:600]}\n---')
    system_prompt = (
        "You are an Amazon category classifier. Your only function is to map product specs "
        "to the most precise Amazon US BSR category path.\n\n"
        "Read the input product spec and select the most precise leaf node from the Amazon US category tree, "
        "output a flat category path.\n\n"
        "Constraints:\n"
        "- Output only one line category path, connect levels with spaces\n"
        "- Do not use > / : or any separator symbols or punctuation\n"
        "- Only write to the granularity that uniquely identifies the BSR ranking (3-5 level words)\n"
        "- Strictly no explanations, analysis, greetings or any extra text\n"
        "- Must be a real category path that exists on Amazon US\n"
        "- Pick the category that reflects the product's primary use; do not anchor to any example below.\n\n"
        "Output Examples (different categories — do NOT copy these, pick the one that fits the input):\n"
        "Home Kitchen Small Appliances Coffee Machines Espresso Machines\n"
        "Pet Supplies Dogs Collars Harnesses Leashes Harnesses\n"
        "Tools Home Improvement Power Hand Tools Drills Cordless Drills\n"
        "Electronics GPS Finders Accessories Item Finders"
    )
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=spec),
    ]
    response = await gemini_flash.ainvoke(messages)
    category_path = response.content.strip().strip('"').strip("'")
    if category_path.startswith("```"):
        category_path = re.sub(r"^```[\w]*\n?", "", category_path)
        category_path = re.sub(r"\n?```$", "", category_path).strip()
    for line in category_path.splitlines():
        line = line.strip()
        if line:
            category_path = line
            break
    print(f'[category] BSR category: {category_path}')
    return {
        'raw_keyword': category_path,
        'current_node': 'generate_category',
    }


# ─── BSR debate: 3 roles + judge ────────────────────────────────────────────

_SCENARIO_PROMPT = (
    "You read an Amazon product spec and extract the 2-3 most typical USE SCENARIOS. "
    "Each scenario must be concrete and name the real actors — who uses it, where, "
    "what object it acts on or is worn on, and what problem is being solved at that "
    "moment. Avoid generic phrasings like 'the user uses the device'; use specific "
    "nouns drawn from the spec (e.g. a parent, a commuter, a countertop, a front door, "
    "a car, a pet, a suitcase — whichever the spec actually describes). If the product "
    "name or spec contains a qualifier (who it's for, what it mounts on, where it's "
    "used), that qualifier must appear in the scenarios — do not generalize it away. "
    "Keep each scenario one short sentence (≤20 words). Infer only from the spec; "
    "do not invent use cases not supported by the described functions.\n\n"
    "Return STRICT JSON, no markdown, no preamble:\n"
    '{"scenarios": ["scenario 1", "scenario 2", "scenario 3"]}\n\n'
    "Language: English."
)


async def _extract_scenarios(spec: str) -> list:
    """Best-effort scenario extraction. Returns [] on any failure (never raises)."""
    if not spec.strip():
        return []
    try:
        messages = [SystemMessage(content=_SCENARIO_PROMPT),
                    HumanMessage(content=f"Product spec:\n{spec}")]
        resp = await asyncio.wait_for(gpt_5_4.ainvoke(messages), timeout=30)
        raw = resp.content if isinstance(resp.content, str) else str(resp.content)
        s = (raw or "").strip()
        if s.startswith("```"):
            s = re.sub(r"^```[\w]*\n?", "", s)
            s = re.sub(r"\n?```$", "", s).strip()
        try:
            obj = json.loads(s)
        except Exception:
            m = re.search(r"\{[\s\S]*\}", s)
            obj = json.loads(m.group(0)) if m else None
        if isinstance(obj, dict):
            arr = obj.get("scenarios") or []
            return [str(x).strip() for x in arr if str(x).strip()][:3]
    except Exception as e:
        print(f"[category-debate] scenario extraction failed: {type(e).__name__}: {e}")
    return []


def _render_scenarios(scenarios: list) -> str:
    if not scenarios:
        return ""
    lines = "\n".join(f"- {s}" for s in scenarios)
    return (
        "Typical use scenarios (extracted from spec — use these to calibrate "
        "category granularity and branch choice):\n" + lines + "\n\n"
    )


_CATEGORY_OUTPUT_RULES = (
    "Output format (strict, two lines, nothing else):\n"
    "CATEGORY: <one line Amazon US BSR path, 3-5 English words, space-separated, no punctuation>\n"
    "RATIONALE: <30-60 words: why this granularity and this branch of the tree>\n\n"
    "Constraints for the CATEGORY line:\n"
    "- Must be a real Amazon US category path that exists today.\n"
    "- No slashes, colons, arrows, brackets, quotes, markdown.\n"
    "- 3 to 5 words — stop at the level where BSR rank is actually published.\n"
    "- Derive the category from the product spec; do not copy the examples below.\n"
    "- Honor every qualifier present in the product name or core functions (target user, "
    "target object, use venue, mounting style, form factor). If a product is described as "
    "purpose-built for a specific context, the category must live in that context's branch "
    "of the tree, not in a generic consumer bucket.\n\n"
    "Illustrative examples across different branches of the Amazon tree (DO NOT copy):\n"
    "Automotive Car Electronics Vehicle GPS Tracking & Monitoring\n"
    "Home Kitchen Small Appliances Coffee Machines Espresso Machines\n"
    "Pet Supplies Dogs Collars Harnesses Leashes Harnesses\n"
    "Tools Home Improvement Power Hand Tools Drills Cordless Drills\n"
    "Electronics GPS Finders Accessories Item Finders\n"
    "Sports Outdoors Outdoor Recreation Camping Hiking Tents"
)

_ROLE_PROMPTS = {
    "category_taxonomist": (
        "You are an Amazon US marketplace category taxonomist. You know the "
        "Browse Node tree inside-out: every node name, every parent/child edge. "
        "Your job is to find the single most precise real leaf node for the given "
        "product spec. Prefer structural accuracy over commercial intuition — if "
        "the real tree has only 3 levels above the leaf, don't invent a 4th."
    ),
    "ops_veteran": (
        "You are a senior Amazon seller with 10+ years of operations experience. "
        "You pick the BSR subcategory a new launch would actually rank in. "
        "Rule of thumb: too coarse → top sellers have 10k+ reviews and no new entry "
        "can rank; too fine → the category gets <50 monthly searches and a rank means "
        "nothing. Pick the level where a serious new launch could realistically "
        "hit Top 50 within 6 months. Important: do not trade away a product's "
        "specificity for a larger-traffic generic bucket. A purpose-built product "
        "(any kind — specialized by user, mounting, venue, or target object) ranks "
        "in its purpose-built subtree, even when the generic bucket looks more attractive."
    ),
    "shopper_intent": (
        "You are a typical US Amazon shopper. Think out loud: what would you "
        "type into the search bar to buy this product? Which 'Department' "
        "filter would you click on the left rail, and which sub-filter after that? "
        "Reverse-engineer the BSR category from that click path."
    ),
}

_ROLE_MODEL = {
    "category_taxonomist": ("claude_sonnet", claude_sonnet),
    "ops_veteran":         ("gpt_5_4",        gpt_5_4),
    "shopper_intent":      ("gpt_5_5",        gpt_5_5),
}


def _clean_category_line(text: str) -> str:
    text = (text or "").strip().strip('"').strip("'")
    if text.startswith("```"):
        text = re.sub(r"^```[\w]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text).strip()
    for line in text.splitlines():
        s = line.strip().lstrip("-*>").strip()
        if s:
            return s
    return ""


_CATEGORY_RE = re.compile(r"CATEGORY:\s*(.+?)(?:\n|$)", re.IGNORECASE)
_RATIONALE_RE = re.compile(r"RATIONALE:\s*(.+?)(?=\n[A-Z_]+:|\Z)", re.IGNORECASE | re.DOTALL)


def _parse_role_output(raw: str) -> dict:
    """Parse 'CATEGORY: ... RATIONALE: ...' output; tolerate a missing RATIONALE."""
    m_cat = _CATEGORY_RE.search(raw or "")
    m_rat = _RATIONALE_RE.search(raw or "")
    if m_cat:
        category = _clean_category_line(m_cat.group(1))
    else:
        category = _clean_category_line(raw)
    rationale = (m_rat.group(1).strip() if m_rat else "").strip()
    return {"category": category, "rationale": rationale}


async def _run_role(role_name: str, llm, spec: str, scenarios: list) -> dict:
    scen_block = _render_scenarios(scenarios)
    user = f"Product spec:\n{spec}\n\n{scen_block}{_CATEGORY_OUTPUT_RULES}"
    system = _ROLE_PROMPTS[role_name] + "\n\n" + _CATEGORY_OUTPUT_RULES
    messages = [SystemMessage(content=system), HumanMessage(content=user)]
    resp = await asyncio.wait_for(llm.ainvoke(messages), timeout=45)
    raw = resp.content if isinstance(resp.content, str) else str(resp.content)
    parsed = _parse_role_output(raw)
    parsed["raw"] = raw
    return parsed


_JUDGE_PROMPT = (
    "You are an independent judge. You did NOT participate in the earlier "
    "proposals. Three analysts each independently proposed an Amazon US BSR "
    "category path for the same product. Your job is to pick the single best "
    "final path — either adopt one proposal verbatim, or synthesize a better "
    "one if all three missed something important.\n\n"
    "Decision criteria, in order:\n"
    "1. Must be a real Amazon US BSR category path.\n"
    "2. Granularity: fine enough that BSR rank is meaningful; coarse enough "
    "   that a new launch can realistically rank within 6 months.\n"
    "3. Match the product's primary use (not a secondary feature).\n\n"
    "Return STRICT JSON, no markdown, no preamble:\n"
    "{\n"
    '  "final_category": "3-5 space-separated English words, no punctuation",\n'
    '  "reasoning": "60-120 words explaining which proposal you picked and why, '
    'or why you synthesized a new one",\n'
    '  "winning_role": "category_taxonomist | ops_veteran | shopper_intent | synthesis"\n'
    "}"
)


def _parse_judge_json(raw: str) -> dict | None:
    if not raw:
        return None
    s = raw.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[\w]*\n?", "", s)
        s = re.sub(r"\n?```$", "", s).strip()
    try:
        obj = json.loads(s)
    except Exception:
        m = re.search(r"\{[\s\S]*\}", s)
        if not m:
            return None
        try:
            obj = json.loads(m.group(0))
        except Exception:
            return None
    if not isinstance(obj, dict):
        return None
    fc = _clean_category_line(obj.get("final_category", ""))
    if not fc:
        return None
    return {
        "final_category": fc,
        "reasoning": str(obj.get("reasoning", "")).strip(),
        "winning_role": str(obj.get("winning_role", "synthesis")).strip(),
    }


async def _run_judge(role_results: dict, spec: str, scenarios: list) -> dict | None:
    lines = []
    for role, info in role_results.items():
        if not info.get("ok"):
            continue
        lines.append(
            f"### {role} ({info['model']})\n"
            f"CATEGORY: {info['category']}\n"
            f"RATIONALE: {info['rationale'] or '(omitted)'}"
        )
    proposals = "\n\n".join(lines)
    scen_block = _render_scenarios(scenarios)
    user = (
        f"Product spec:\n{spec}\n\n"
        f"{scen_block}"
        f"Three proposals:\n\n{proposals}\n\n"
        "Return the JSON object now."
    )
    messages = [SystemMessage(content=_JUDGE_PROMPT), HumanMessage(content=user)]
    resp = await asyncio.wait_for(claude_sonnet.ainvoke(messages), timeout=30)
    raw = resp.content if isinstance(resp.content, str) else str(resp.content)
    return _parse_judge_json(raw)


def _majority_vote(role_results: dict):
    """Fallback when the judge fails: pick the most-voted category string."""
    from collections import Counter
    votes = Counter()
    first_seen_by = {}
    for role, info in role_results.items():
        if info.get("ok") and info.get("category"):
            cat = info["category"]
            votes[cat] += 1
            first_seen_by.setdefault(cat, role)
    if not votes:
        return None
    cat, _ = votes.most_common(1)[0]
    return cat, first_seen_by[cat]


async def _run_debate(spec: str) -> dict:
    """Run 3 roles in parallel then judge. Raises on too few successes."""
    scenarios = await _extract_scenarios(spec)
    if scenarios:
        print(f"[category-debate] scenarios ({len(scenarios)}):")
        for s in scenarios:
            print(f"  · {s}")
    else:
        print("[category-debate] no scenarios extracted; running without them")

    role_names = list(_ROLE_MODEL.keys())
    model_labels = [_ROLE_MODEL[r][0] for r in role_names]
    print(f"[category-debate] 3 roles dispatched ({', '.join(model_labels)})")

    raw_results = await asyncio.gather(
        *[_run_role(r, _ROLE_MODEL[r][1], spec, scenarios) for r in role_names],
        return_exceptions=True,
    )

    role_results: dict = {}
    for r, res in zip(role_names, raw_results):
        model_name = _ROLE_MODEL[r][0]
        if isinstance(res, Exception):
            print(f"[category-debate] {r} FAILED: {type(res).__name__}: {res}")
            role_results[r] = {"ok": False, "model": model_name,
                               "error": f"{type(res).__name__}: {res}",
                               "category": "", "rationale": ""}
        else:
            cat = res.get("category") or ""
            if not cat:
                role_results[r] = {"ok": False, "model": model_name,
                                   "error": "empty_category_line",
                                   "category": "", "rationale": res.get("rationale", "")}
                print(f"[category-debate] {r} produced empty category")
            else:
                role_results[r] = {"ok": True, "model": model_name,
                                   "category": cat,
                                   "rationale": res.get("rationale", "")}
                print(f"[category-debate] {r} -> '{cat}'")

    ok_count = sum(1 for v in role_results.values() if v["ok"])
    if ok_count < 2:
        raise RuntimeError(f"only {ok_count}/3 roles succeeded; abandoning debate")

    try:
        judge = await _run_judge(role_results, spec, scenarios)
    except Exception as e:
        print(f"[category-debate] judge raised {type(e).__name__}: {e}")
        judge = None

    if judge and judge.get("final_category"):
        print(f"[category-debate] judge (claude-sonnet) picked "
              f"'{judge['final_category']}' (winner={judge['winning_role']})")
        final_cat = judge["final_category"]
        bsr_debate = {"scenarios": scenarios, "roles": role_results,
                      "judge": judge, "fallback_used": False}
    else:
        vote = _majority_vote(role_results)
        if not vote:
            raise RuntimeError("judge failed and no majority vote available")
        final_cat, winner = vote
        print(f"[category-debate] judge failed; majority vote -> '{final_cat}' (from {winner})")
        bsr_debate = {"scenarios": scenarios, "roles": role_results,
                      "judge": {"final_category": final_cat,
                                "reasoning": "Judge LLM failed to return valid JSON; "
                                             "fell back to majority vote across roles.",
                                "winning_role": winner},
                      "fallback_used": False,
                      "judge_fallback": "majority_vote"}
    return {"raw_keyword": final_cat, "current_node": "generate_category",
            "bsr_debate": bsr_debate}


async def generate_keyword(state: WorkflowState) -> dict:
    spec = state.get('distilled_spec', '') or ''
    print(f'[keyword] Generating keyword matrix from spec ({len(spec)} chars):\n{spec[:600]}\n---')
    system_prompt = (
        "You are a senior cross-border e-commerce SEO expert and ad optimization specialist with 10 years of experience.\n\n"
        "Analyze the product spec and convert technical parameters into high-conversion commercial keywords.\n"
        "Output structured results for e-commerce operations.\n\n"
        "Extraction rules:\n"
        "1. Do not fabricate functions not in the spec sheet\n"
        "2. Convert technical specs into consumer 'benefit' search terms\n"
        "3. Exclude overly niche, zero-search-volume pure code-level parameters\n"
        "4. All keywords must be in English (Amazon US buyer search language)\n"
        "5. Keywords must be specific enough to avoid matching wrong categories\n"
        "6. Derive every keyword from the input product spec only — do NOT anchor to any example below.\n\n"
        "title_keywords[0] competitor search term rules (extremely important):\n"
        "- title_keywords[0] will be used directly to search for Top 30 competitors in Seller Sprite\n"
        "- Goal: find all competitors in this category, not a specific brand's products\n"
        "- Rules:\n"
        "  1. Use category-generic function words describing product form/function, not brand ecosystem\n"
        "  2. Do not use brand names that would return only one brand's products.\n"
        "     Generic examples across categories (illustrative only, do NOT copy):\n"
        "       'espresso machine' OK — returns multi-brand products in that category.\n"
        "       'dog no pull harness' OK — returns multi-brand products in that category.\n"
        "       'car gps tracker' OK — returns multi-brand products in that category.\n"
        "       'kids smart watch' OK — returns multi-brand products in that category.\n"
        "       Avoid any brand-locked phrase like 'apple ... tracker' / 'dyson-style vacuum'.\n"
        "  3. Platform/compatibility (e.g. 'works with Find My', 'Alexa compatible') goes in ppc_exact_match, not title_keywords[0]\n"
        "  4. 2-4 English words, moderate granularity\n"
        "  5. Keep every qualifier that's part of the product's identity (target user, "
        "target object, use venue, mounting style, form factor). If the spec positions the "
        "product for a specific context, title_keywords[0] must encode that context — a "
        "specialized product searched without its qualifier will pull the wrong competitor "
        "set and mislead downstream analysis.\n\n"
        "Output format (strict JSON):\n"
        "{\n"
        '  "title_keywords": ["3-5 core words, first must be most precise 3-5 word search term"],\n'
        '  "ppc_exact_match": ["5-8 long-tail words with core parameters and high conversion intent"],\n'
        '  "bullet_point_features": ["5 groups of parameter+benefit combination words"],\n'
        '  "backend_search_terms": ["10 synonyms, use scenario words, material variants, no punctuation"]\n'
        "}\n\n"
        "Output only JSON, no markdown code blocks, no other text."
    )

    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=f"Product spec:\n{spec}"),
    ]
    response = await gpt_5_4.ainvoke(messages)
    raw = response.content.strip()

    try:
        if raw.startswith("```"):
            raw = re.sub(r"^```[\w]*\n?", "", raw)
            raw = re.sub(r"\n?```$", "", raw)
            raw = raw.strip()
    except Exception:
        pass

    return {
        'keyword_matrix': raw,
        'current_node': 'generate_keyword',
    }


async def generate_category(state: WorkflowState) -> dict:
    """BSR category path via 3-role debate + judge.

    Falls back to _generate_category_single() on any failure, or when env
    WORKFLOW_BSR_DEBATE_DISABLED=1 is set.
    """
    if os.environ.get("WORKFLOW_BSR_DEBATE_DISABLED") == "1":
        print("[category-debate] disabled via env; using single-model path.")
        out = await _generate_category_single(state)
        out["bsr_debate"] = {"roles": {}, "judge": None, "fallback_used": True,
                             "fallback_reason": "disabled_by_env"}
        return out

    spec = state.get("distilled_spec", "") or ""
    t0 = time.time()
    try:
        result = await asyncio.wait_for(_run_debate(spec), timeout=150)
        dt = time.time() - t0
        print(f"[category-debate] took {dt:.1f}s, final='{result['raw_keyword']}'")
        return result
    except Exception as e:
        print(f"[category-debate] fallback to single-model path "
              f"(reason: {type(e).__name__}: {e})")
        traceback.print_exc()
        out = await _generate_category_single(state)
        out["bsr_debate"] = {"roles": {}, "judge": None, "fallback_used": True,
                             "fallback_reason": f"{type(e).__name__}: {e}"}
        return out
