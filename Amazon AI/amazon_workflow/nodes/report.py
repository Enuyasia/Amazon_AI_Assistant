# -*- coding: utf-8 -*-
import os, sys, asyncio, re, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from amazon_workflow.state import WorkflowState
from models import gemini_flash, gpt_5_4, gpt_5_5, claude_sonnet
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import interrupt
from langgraph.store.base import BaseStore
from amazon_workflow.nodes.utils import ensure_str
from amazon_workflow.memory.namespaces import (
    WHITEPAPER_SEMANTIC, WHITEPAPER_EPISODIC,
    STRATEGY_SEMANTIC, STRATEGY_EPISODIC,
    search_memories, render_memories, put_semantic, put_episodic,
)
from amazon_workflow.memory.prompts import (
    WHITEPAPER_REFLECT_SYSTEM, STRATEGY_REFLECT_SYSTEM,
)


def _safe_json_from_llm(raw: str) -> dict:
    """Tolerant JSON extractor shared by reflect_* nodes."""
    text = (raw or "").strip()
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
    return {}


async def _reflect_generic(store: BaseStore | None, spec: str, draft: str,
                           final: str, feedback: str,
                           system_prompt: str,
                           semantic_ns: tuple, episodic_ns: tuple,
                           tag: str) -> dict:
    if store is None:
        print(f"[{tag}] No store; skipping.")
        return {"current_node": tag}
    if not (spec and final):
        print(f"[{tag}] Missing spec/final; skipping.")
        return {"current_node": tag}
    user = (
        f"## Product Spec\n{spec[:2000]}\n\n"
        f"## Initial Draft\n{draft[:3500]}\n\n"
        f"## Approved Final\n{final[:3500]}\n\n"
        f"## Reviewer Feedback\n{feedback[:1500]}"
    )
    try:
        resp = await asyncio.wait_for(
            gpt_5_4.ainvoke([SystemMessage(content=system_prompt), HumanMessage(content=user)]),
            timeout=120,
        )
        obj = _safe_json_from_llm(ensure_str(resp.content))
    except Exception as e:
        print(f"[{tag}] reflection LLM failed: {e}")
        return {"current_node": tag}

    written = 0
    for item in (obj.get("semantic") or [])[:3]:
        if isinstance(item, dict):
            text = ensure_str(item.get("text", ""))
            tags = item.get("tags") or []
            await put_semantic(store, semantic_ns, text, tags if isinstance(tags, list) else [])
            if text:
                written += 1
    await put_episodic(store, episodic_ns,
                       product=spec, final=final,
                       key_decisions=obj.get("key_decisions") or [])
    print(f"[{tag}] wrote {written} semantic + 1 episodic memory.")
    return {"current_node": tag}

MAP_SYSTEM = (
    "You are an Amazon competitor data extractor. Extract structured JSON from the competitor summary.\n"
    "Output ONLY valid JSON, no markdown fences.\n"
    "{\n  \"asin\": \"...\", \"title\": \"...\",\n"
    "  \"bullet_points\": [\"bp1\",\"bp2\",\"bp3\",\"bp4\",\"bp5\"],\n"
    "  \"aplus_summary\": \"...\",\n"
    "  \"title_keywords\": [\"kw1\",\"kw2\"],\n"
    "  \"positive_themes\": [\"theme1\",\"theme2\"],\n"
    "  \"negative_themes\": [\"theme1\",\"theme2\"]\n}\n"
    "Rules: positive_themes from 4-5 star highlights, negative_themes from 1-3 star pain points.\n"
    "If data missing use empty array []. Keep each item concise."
)

WHITEPAPER_SYSTEM = (
    "You are a senior Amazon competitor analyst. Based on the structured competitor data below,\n"
    "generate a competitor whitepaper in Chinese Markdown with EXACTLY these 10 sections.\n"
    "Do NOT compare with our product. Analyze ONLY the selected competitors.\n"
    "Do NOT include severity ratings. Do NOT include price range analysis.\n\n"
    "Required sections:\n"
    "## 1. \u76ee\u6807\u7528\u6237\u6982\u89c8\n"
    "Analyze target users based on competitor products. Do NOT mention our product.\n\n"
    "## 2. \u4e70\u5bb6\u753b\u50cf Buyer Persona Cards\n"
    "Generate 3 buyer personas as markdown tables.\n"
    "Columns: \u9879\u76ee | \u5185\u5bb9\n"
    "Rows: \u5e74\u9f84, \u804c\u4e1a, \u6838\u5fc3\u9700\u6c42, \u8d2d\u4e70\u52a8\u673a, \u5173\u6ce8\u70b9, \u8bc1\u636e\u4f9d\u636e\n"
    "Do NOT include price range. Do NOT compare with our product.\n\n"
    "## 3. \u76ee\u6807\u7528\u6237\u603b\u7ed3\n"
    "3-5 bullet points summarizing target user insights. Do NOT mention our product.\n\n"
    "## 4. Top 5 \u8d1f\u9762\u8bc4\u8bba\u75db\u70b9\u6982\u89c8\n"
    "Table: | # | \u75db\u70b9\u4e3b\u9898 | \u51fa\u73b0\u9891\u7387 | \u7ade\u54c1\u6570\u91cf |\n"
    "No severity column. Based purely on competitor review data.\n\n"
    "## 5. Top 5 \u8d1f\u9762\u8bc4\u8bba\u75db\u70b9\u8be6\u7ec6\n"
    "For each: theme, complaints, root cause, evidence. Concise. No severity. No product comparison.\n\n"
    "## 6. Top 5 \u597d\u8bc4\u8bc4\u8bba\u6982\u89c8\n"
    "Table: | # | \u597d\u8bc4\u4e3b\u9898 | \u51fa\u73b0\u9891\u7387 | \u7ade\u54c1\u6570\u91cf |\n\n"
    "## 7. Top 5 \u597d\u8bc4\u8bc4\u8bba\u8be6\u7ec6\n"
    "For each: theme, praises, why buyers love it, evidence. Concise. No product comparison.\n\n"
    "## 8. \u7ade\u54c1A+\u9875\u9762\u5171\u540c\u70b9\n"
    "Common patterns in competitor A+ pages. Table or bullet list.\n\n"
    "## 9. \u7ade\u54c1\u6807\u9898\u63cf\u8ff0\u5171\u540c\u70b9\n"
    "Common patterns in competitor titles (keywords, format, structure).\n\n"
    "## 10. \u7ade\u54c1Listing\u63cf\u8ff0\u5171\u540c\u70b9\n"
    "Common patterns in competitor bullet points and listing descriptions.\n\n"
    "All analysis fixed to Amazon US marketplace. Output in Chinese."
)

# Per-section prompts for parallel Reduce. Each section is self-contained so
# independent LLM calls produce consistent output without cross-section context.
WHITEPAPER_COMMON_RULES = (
    "You are a senior Amazon competitor analyst. Based on the structured competitor data,\n"
    "produce ONE SECTION of a competitor whitepaper in Chinese Markdown.\n"
    "Rules (strict):\n"
    "- Analyze ONLY the provided competitors. Do NOT compare with our product.\n"
    "- Do NOT mention price range or severity ratings.\n"
    "- Do NOT include any evidence, citation, source, or reference fields such as "
    "'\u8bc1\u636e\u4f9d\u636e', '\u8bc1\u636e\u5f15\u7528', '\u8bc1\u636e', 'Evidence', '\u6765\u6e90', 'ASIN refs', or quoted review snippets. "
    "Strip these entirely from all tables and bullet lists.\n"
    "- Output ONLY the requested section, starting with its heading exactly as given.\n"
    "- Do NOT emit any <think>, </think>, thinking tags, scratchpad, planning notes, "
    "preambles like 'Here is...', 'Let me...', 'I'll...', or any meta commentary. "
    "Output must start directly with the section heading.\n"
    "- Do NOT add closing remarks or summaries.\n"
    "- Output in Chinese. Amazon US marketplace.\n\n"
)

WHITEPAPER_SECTIONS = [
    ("1", "## 1. \u76ee\u6807\u7528\u6237\u6982\u89c8",
     "Analyze target users based on competitor products. 1 short paragraph then 3-5 bullet points. "
     "No evidence/citation fields."),
    ("2", "## 2. \u4e70\u5bb6\u753b\u50cf Buyer Persona Cards",
     "Generate 3 buyer personas as markdown tables.\n"
     "Each persona is its own table with columns: \u9879\u76ee | \u5185\u5bb9\n"
     "Rows (exactly these, nothing else): \u5e74\u9f84, \u804c\u4e1a, \u6838\u5fc3\u9700\u6c42, \u8d2d\u4e70\u52a8\u673a, \u5173\u6ce8\u70b9\n"
     "Do NOT include a \u8bc1\u636e\u4f9d\u636e row, \u8bc1\u636e row, Evidence row, or any source/citation row."),
    ("3", "## 3. \u76ee\u6807\u7528\u6237\u603b\u7ed3",
     "3-5 concise bullet points summarizing target user insights. No evidence/citation fields."),
    ("4", "## 4. Top 5 \u8d1f\u9762\u8bc4\u8bba\u75db\u70b9\u6982\u89c8",
     "One markdown table only. Columns: | # | \u75db\u70b9\u4e3b\u9898 | \u51fa\u73b0\u9891\u7387 | \u7ade\u54c1\u6570\u91cf |\n"
     "Exactly 5 rows. Based purely on negative_themes from the data. "
     "No severity column. No evidence/citation column."),
    ("5", "## 5. Top 5 \u8d1f\u9762\u8bc4\u8bba\u75db\u70b9\u8be6\u7ec6",
     "For each of the top 5 pain point themes, write a short subsection with:\n"
     "theme name, typical complaints, likely root cause. Concise. "
     "Do NOT include evidence quotes, ASIN refs, or any '\u8bc1\u636e'/'Evidence'/'\u6765\u6e90' field."),
    ("6", "## 6. Top 5 \u597d\u8bc4\u8bc4\u8bba\u6982\u89c8",
     "One markdown table only. Columns: | # | \u597d\u8bc4\u4e3b\u9898 | \u51fa\u73b0\u9891\u7387 | \u7ade\u54c1\u6570\u91cf |\n"
     "Exactly 5 rows. Based purely on positive_themes from the data. No evidence column."),
    ("7", "## 7. Top 5 \u597d\u8bc4\u8bc4\u8bba\u8be6\u7ec6",
     "For each of the top 5 positive themes, write a short subsection with:\n"
     "theme name, typical praises, why buyers love it. "
     "Do NOT include evidence quotes, ASIN refs, or any '\u8bc1\u636e'/'Evidence'/'\u6765\u6e90' field."),
    ("8", "## 8. \u7ade\u54c1A+\u9875\u9762\u5171\u540c\u70b9",
     "Summarize common patterns in competitor A+ pages (layout, modules, selling points). Table or bullets. "
     "No evidence/citation field."),
    ("9", "## 9. \u7ade\u54c1\u6807\u9898\u63cf\u8ff0\u5171\u540c\u70b9",
     "Summarize common patterns in competitor titles: keyword choices, formats, structural order. Bullets. "
     "No evidence/citation field."),
    ("10", "## 10. \u7ade\u54c1Listing\u63cf\u8ff0\u5171\u540c\u70b9",
     "Summarize common patterns in competitor bullet_points and listing descriptions. Bullets. "
     "No evidence/citation field."),
]

STRATEGY_SYSTEM = (
    "You are a senior Amazon product strategy analyst.\n"
    "Generate a Product Strategy Analysis in Chinese Markdown.\n\n"
    "STRICT Rules:\n"
    "1. Do NOT mention price range or pricing strategy\n"
    "2. Do NOT suggest product improvements - product features are FIXED\n"
    "3. Do NOT say our product should add or change any feature\n"
    "4. Focus ONLY on: positioning, differentiation, listing strategy, keyword strategy\n\n"
    "Required sections:\n"
    "## 1. \u5e02\u573a\u7ade\u4e89\u683c\u5c40\u5206\u6790\n"
    "Market structure, key players, competitive intensity based on whitepaper.\n\n"
    "## 2. \u4ea7\u54c1\u5dee\u5f02\u5316\u5b9a\u4f4d\n"
    "Where does our product stand out vs competitors? Unique angles to emphasize. No product changes.\n\n"
    "## 3. \u76ee\u6807\u7528\u6237\u5339\u914d\u5206\u6790\n"
    "Which buyer personas from the whitepaper best match our product? Why?\n\n"
    "## 4. \u6807\u9898\u7b56\u7565\u5efa\u8bae\n"
    "Title structure recommendations, must-include keywords, keyword order.\n"
    "Provide 2-3 title template examples.\n\n"
    "## 5. \u4e94\u70b9\u63cf\u8ff0\u7b56\u7565\u5efa\u8bae\n"
    "For each of the 5 bullet points: angle, keywords to include, pain points to address.\n\n"
    "## 6. \u5173\u952e\u8bcd\u4f18\u5148\u7ea7\u5efa\u8bae\n"
    "Prioritized keyword list: title vs bullets vs backend, with rationale.\n\n"
    "Output in Chinese. All analysis based on Amazon US marketplace."
)


async def _map_one(summary: str, idx: int, sem: asyncio.Semaphore) -> str:
    msgs = [SystemMessage(content=MAP_SYSTEM),
            HumanMessage(content=f"Competitor #{idx+1}:\n{summary}")]
    async with sem:
        try:
            r = await asyncio.wait_for(gemini_flash.ainvoke(msgs), timeout=120)
            return r.content
        except Exception as e:
            return '{' + f'"error":"map failed #{idx+1}: {e}"' + '}'


# Round-robin model pool for section writers. Each call is independent, so
# picking different models spreads load across providers instead of hammering one.
_SECTION_WRITERS = [gpt_5_4, gpt_5_5, claude_sonnet]


_SECTION_ID_RE = re.compile(r"^##\s*(\d+)\b")
_THINK_RE = re.compile(r"<think(?:ing)?\b[^>]*>.*?</think(?:ing)?\s*>", re.IGNORECASE | re.DOTALL)
_ORPHAN_OPEN_THINK_RE = re.compile(r"<think(?:ing)?\b[^>]*>.*?(?=\n##|\Z)", re.IGNORECASE | re.DOTALL)
_EVIDENCE_TABLE_ROW_RE = re.compile(
    r"^\s*\|\s*(?:证据依据|证据引用|证据|来源|引用|Evidence|Source)\s*\|.*$",
    re.IGNORECASE | re.MULTILINE,
)


def _clean_section_output(text: str, heading: str) -> str:
    """Strip thinking tags, leaked preambles, and evidence rows that slipped past the prompt."""
    if not text:
        return text
    s = text

    # Strip well-formed <think>…</think> / <thinking>…</thinking>
    s = _THINK_RE.sub("", s)
    # Strip orphan opening tags with no close (some proxies drop the closing tag)
    s = _ORPHAN_OPEN_THINK_RE.sub("", s)
    # Strip markdown code fences if the whole thing is wrapped
    s = s.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[\w]*\n?", "", s)
        s = re.sub(r"\n?```\s*$", "", s).strip()

    # Drop any leading preamble before the actual section heading.
    # If the heading is present somewhere, cut everything before it.
    idx = s.find(heading)
    if idx > 0:
        s = s[idx:]

    # Remove evidence/citation rows from any markdown tables.
    s = _EVIDENCE_TABLE_ROW_RE.sub("", s)

    # Ensure section starts with its heading.
    s = s.strip()
    if not s.startswith("## "):
        s = f"{heading}\n\n{s}"
    return s


def _extract_section_id(heading_line: str) -> str | None:
    m = _SECTION_ID_RE.match(heading_line.strip())
    return m.group(1) if m else None


def _split_sections(md_text: str) -> list[tuple[str, str]]:
    """Split a markdown doc into [(heading_line, body), ...] at every '## N.' boundary."""
    if not md_text:
        return []
    lines = md_text.splitlines()
    chunks: list[tuple[str, str]] = []
    cur_heading: str | None = None
    cur_body: list[str] = []
    for line in lines:
        if _SECTION_ID_RE.match(line.strip()):
            if cur_heading is not None:
                chunks.append((cur_heading, "\n".join(cur_body).strip("\n")))
            cur_heading = line
            cur_body = []
        else:
            if cur_heading is None:
                # preamble before first section — ignore
                continue
            cur_body.append(line)
    if cur_heading is not None:
        chunks.append((cur_heading, "\n".join(cur_body).strip("\n")))
    return chunks


async def _write_section(
    section_id: str,
    heading: str,
    instruction: str,
    combined_data: str,
    n_competitors: int,
    writer_idx: int,
    sem: asyncio.Semaphore,
) -> tuple[str, str]:
    """Write one whitepaper section. Returns (section_id, markdown)."""
    system_prompt = (
        WHITEPAPER_COMMON_RULES
        + f"Section to produce:\n{heading}\n\n"
        + f"Section instruction:\n{instruction}\n"
    )
    user_prompt = (
        f"Total competitors: {n_competitors}\n\n"
        f"Structured competitor data:\n{combined_data}\n\n"
        f"Now produce section {heading}"
    )
    msgs = [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]
    writer = _SECTION_WRITERS[writer_idx % len(_SECTION_WRITERS)]

    async with sem:
        last_err = None
        for attempt in range(2):
            try:
                resp = await asyncio.wait_for(writer.ainvoke(msgs), timeout=240)
                content = _clean_section_output(resp.content or "", heading)
                return section_id, content
            except Exception as e:
                last_err = e
                print(f"[whitepaper] section {section_id} attempt {attempt+1} failed: {e}")
                await asyncio.sleep(2)
        return section_id, f"{heading}\n\n_（本节生成失败：{last_err}）_"


async def generate_whitepaper(state: WorkflowState, *, store: BaseStore | None = None) -> dict:
    scraped = state.get("scraped_competitors", [])
    n = len(scraped)
    print(f"[whitepaper] Generating whitepaper for {n} competitors...")

    # Retrieve memory once; thread it into every section writer.
    query = (state.get("distilled_spec", "") or "")[:1500]
    sem_mem = await search_memories(store, WHITEPAPER_SEMANTIC, query, limit=3)
    epi_mem = await search_memories(store, WHITEPAPER_EPISODIC, query, limit=2)
    memory_block = render_memories(sem_mem, epi_mem)
    if memory_block:
        print(f"[whitepaper] Injecting {len(sem_mem)} semantic + {len(epi_mem)} episodic memories.")

    # Map phase: extract structured JSON per competitor, concurrency 10.
    map_sem = asyncio.Semaphore(10)
    mapped_raw = await asyncio.gather(
        *[_map_one(s, i, map_sem) for i, s in enumerate(scraped)],
        return_exceptions=True,
    )
    mapped = [
        str(r) if not isinstance(r, Exception) else '{"error":"' + str(r) + '"}'
        for r in mapped_raw
    ]
    combined = "\n\n---\n\n".join(f"Competitor #{i+1}:\n{m}" for i, m in enumerate(mapped))
    combined = combined[:30000]
    if memory_block:
        combined = memory_block + "\n---\n\n" + combined
    print(f"[whitepaper] Map done ({n} competitors). Launching {len(WHITEPAPER_SECTIONS)} parallel section writers...")

    # Reduce phase: write 10 sections in parallel, each on its own LLM call.
    section_sem = asyncio.Semaphore(len(WHITEPAPER_SECTIONS))
    section_results = await asyncio.gather(
        *[
            _write_section(sid, heading, instr, combined, n, idx, section_sem)
            for idx, (sid, heading, instr) in enumerate(WHITEPAPER_SECTIONS)
        ],
        return_exceptions=False,
    )

    # Assemble in canonical 1..10 order regardless of completion order.
    by_id = {sid: content for sid, content in section_results}
    ordered = [by_id[sid] for sid, _h, _i in WHITEPAPER_SECTIONS]
    whitepaper = "\n\n".join(ordered)
    print("[whitepaper] Done (parallel).")
    return {"competitor_whitepaper": whitepaper, "current_node": "generate_whitepaper"}


async def reflect_whitepaper(state: WorkflowState, *, store: BaseStore | None = None) -> dict:
    """Called after whitepaper_human_review approves. Note: no separate draft/final
    fields exist for whitepaper, so we pass the approved text as both."""
    approved = state.get("competitor_whitepaper", "") or ""
    return await _reflect_generic(
        store=store,
        spec=state.get("distilled_spec", "") or "",
        draft=approved,  # whitepaper overwrites in place; use approved as both
        final=approved,
        feedback=state.get("market_review_1_feedback", "") or "",
        system_prompt=WHITEPAPER_REFLECT_SYSTEM,
        semantic_ns=WHITEPAPER_SEMANTIC,
        episodic_ns=WHITEPAPER_EPISODIC,
        tag="reflect_whitepaper",
    )


def whitepaper_human_review(state: WorkflowState) -> dict:
    print("[whitepaper_review] Waiting for whitepaper review...")
    rnd = state.get("market_review_round", 0) + 1
    current = state.get("competitor_whitepaper", "")
    feedback = ensure_str(interrupt({
        "type": "whitepaper_review",
        "title": f"Competitor Whitepaper Review (Round {rnd}/5)",
        "content": f"## Competitor Whitepaper\n\n{current}\n\n---\nPlease review. Click Approve or enter revision feedback.",
        "round": rnd,
        "actions": [
            {"id": "approve", "label": "Approve", "style": "primary"},
            {"id": "revise", "label": "Revise", "style": "default"},
        ],
    }))
    return {"market_review_1_feedback": feedback, "market_review_round": rnd, "current_node": "whitepaper_human_review"}


def route_whitepaper_review(state: WorkflowState) -> str:
    feedback = ensure_str(state.get("market_review_1_feedback", "")).strip().lower()
    rnd = state.get("market_review_round", 1)
    approve_kw = {"approve", "ok", "pass", "yes", "good", "done",
                  "\u901a\u8fc7", "\u6ca1\u95ee\u9898", "\u53ef\u4ee5", "\u786e\u8ba4", "\u597d\u7684"}
    if feedback in approve_kw or feedback.startswith("approve"):
        return "approved"
    if rnd >= 5:
        return "approved"
    return "revise"


async def revise_whitepaper(state: WorkflowState) -> dict:
    """Revise whitepaper by splitting feedback per section and rewriting sections in parallel.
    Falls back to whole-doc single call only if section splitting yields nothing."""
    rnd = state.get('market_review_round', 1)
    print(f"[whitepaper_revise] Revising whitepaper round {rnd} (parallel)...")
    current = state.get('competitor_whitepaper', '')
    feedback = state.get('market_review_1_feedback', '')

    current_sections = _split_sections(current)
    # Map heading id (e.g. "1") -> current body
    current_by_id = {}
    for heading, body in current_sections:
        sid = _extract_section_id(heading)
        if sid:
            current_by_id[sid] = (heading, body)

    async def revise_one(sid: str, heading: str, instr: str, writer_idx: int, sem: asyncio.Semaphore):
        existing_heading, existing_body = current_by_id.get(sid, (heading, ""))
        system_prompt = (
            WHITEPAPER_COMMON_RULES
            + f"You are revising ONE existing section of the whitepaper based on user feedback.\n"
            + f"Target section:\n{heading}\n\n"
            + f"Section instruction:\n{instr}\n\n"
            + "Rules for revision:\n"
            + "- Apply user feedback ONLY if it is relevant to this section.\n"
            + "- If feedback is not about this section, keep the current content as-is.\n"
            + "- Output the complete section (heading + body), nothing else."
        )
        user_prompt = (
            f"## Current Section\n{existing_heading}\n{existing_body}\n\n"
            f"## User Feedback (may or may not apply here)\n{feedback}"
        )
        msgs = [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]
        writer = _SECTION_WRITERS[writer_idx % len(_SECTION_WRITERS)]
        async with sem:
            last_err = None
            for attempt in range(2):
                try:
                    resp = await asyncio.wait_for(writer.ainvoke(msgs), timeout=240)
                    content = _clean_section_output(resp.content or "", heading)
                    return sid, content
                except Exception as e:
                    last_err = e
                    print(f"[whitepaper_revise] section {sid} attempt {attempt+1} failed: {e}")
                    await asyncio.sleep(2)
            # Fall back to original section on total failure
            fallback = f"{existing_heading}\n{existing_body}" if existing_body else heading
            print(f"[whitepaper_revise] section {sid} kept original due to failure: {last_err}")
            return sid, fallback

    sem = asyncio.Semaphore(len(WHITEPAPER_SECTIONS))
    results = await asyncio.gather(*[
        revise_one(sid, heading, instr, idx, sem)
        for idx, (sid, heading, instr) in enumerate(WHITEPAPER_SECTIONS)
    ])
    by_id = {sid: content for sid, content in results}
    ordered = [by_id[sid] for sid, _h, _i in WHITEPAPER_SECTIONS]
    revised = "\n\n".join(ordered)
    return {"competitor_whitepaper": revised, "current_node": "revise_whitepaper"}


# Strategy sections, parallelized the same way as whitepaper.
STRATEGY_COMMON_RULES = (
    "You are a senior Amazon product strategy analyst.\n"
    "Produce ONE SECTION of a Product Strategy Analysis in Chinese Markdown.\n"
    "STRICT Rules:\n"
    "1. Do NOT mention price range or pricing strategy.\n"
    "2. Do NOT suggest product improvements - product features are FIXED.\n"
    "3. Do NOT say our product should add or change any feature.\n"
    "4. Focus ONLY on positioning, differentiation, listing strategy, keyword strategy.\n"
    "5. Output ONLY the requested section starting with its heading.\n"
    "6. Do NOT include evidence, citation, source, or reference fields such as "
    "'证据依据', '证据', 'Evidence', '来源'.\n"
    "7. Do NOT emit any <think>, </think>, thinking tags, scratchpad, planning notes, "
    "preambles like 'Here is...', 'Let me...', 'I'll...', or meta commentary. "
    "Output must start directly with the section heading.\n"
    "8. Output in Chinese. Amazon US marketplace.\n\n"
)

STRATEGY_SECTIONS = [
    ("1", "## 1. 市场竞争格局分析",
     "Market structure, key players, competitive intensity based on the provided whitepaper. "
     "Short analysis with 3-5 bullet takeaways."),
    ("2", "## 2. 产品差异化定位",
     "Where does our product stand out vs competitors? Unique angles to emphasize. "
     "No product changes, no price. 3-5 differentiation points grounded in the competitor data."),
    ("3", "## 3. 目标用户匹配分析",
     "Which buyer personas from the whitepaper best match our product and why? "
     "Reference the persona cards from the whitepaper."),
    ("4", "## 4. 标题策略建议",
     "Title structure recommendations, must-include keywords, keyword order. "
     "Provide 2-3 title template examples."),
    ("5", "## 5. 五点描述策略建议",
     "For each of the 5 bullet points: angle, keywords to include, pain points to address. "
     "Output 5 subsections."),
    ("6", "## 6. 关键词优先级建议",
     "Prioritized keyword list: title vs bullets vs backend, with rationale. Table preferred."),
]


async def _write_strategy_section(
    sid: str,
    heading: str,
    instruction: str,
    spec: str,
    whitepaper: str,
    keyword_matrix: str,
    writer_idx: int,
    sem: asyncio.Semaphore,
) -> tuple[str, str]:
    system_prompt = (
        STRATEGY_COMMON_RULES
        + f"Section to produce:\n{heading}\n\n"
        + f"Section instruction:\n{instruction}\n"
    )
    user_prompt = (
        f"## Product Spec\n{spec}\n\n"
        f"## Competitor Whitepaper\n{whitepaper[:20000]}\n\n"
        f"## Keyword Matrix\n{keyword_matrix}\n\n"
        f"Now produce section {heading}"
    )
    msgs = [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]
    writer = _SECTION_WRITERS[writer_idx % len(_SECTION_WRITERS)]
    async with sem:
        last_err = None
        for attempt in range(2):
            try:
                resp = await asyncio.wait_for(writer.ainvoke(msgs), timeout=240)
                content = _clean_section_output(resp.content or "", heading)
                return sid, content
            except Exception as e:
                last_err = e
                print(f"[strategy] section {sid} attempt {attempt+1} failed: {e}")
                await asyncio.sleep(2)
        return sid, f"{heading}\n\n_（本节生成失败：{last_err}）_"


async def generate_product_strategy(state: WorkflowState, *, store: BaseStore | None = None) -> dict:
    print("[strategy] Generating product strategy analysis (parallel)...")
    spec = state.get('distilled_spec', '')
    whitepaper = state.get('competitor_whitepaper', '')
    keyword_matrix = state.get('keyword_matrix', '')

    # Retrieve memory + prepend to the whitepaper context slot.
    sem_mem = await search_memories(store, STRATEGY_SEMANTIC, spec[:1500], limit=3)
    epi_mem = await search_memories(store, STRATEGY_EPISODIC, spec[:1500], limit=2)
    memory_block = render_memories(sem_mem, epi_mem)
    if memory_block:
        print(f"[strategy] Injecting {len(sem_mem)} semantic + {len(epi_mem)} episodic memories.")
        whitepaper = memory_block + "\n---\n\n" + whitepaper

    sem = asyncio.Semaphore(len(STRATEGY_SECTIONS))
    results = await asyncio.gather(*[
        _write_strategy_section(sid, heading, instr, spec, whitepaper, keyword_matrix, idx, sem)
        for idx, (sid, heading, instr) in enumerate(STRATEGY_SECTIONS)
    ])
    by_id = {sid: content for sid, content in results}
    ordered = [by_id[sid] for sid, _h, _i in STRATEGY_SECTIONS]
    strategy = "\n\n".join(ordered)
    print("[strategy] Done (parallel).")
    return {
        "product_strategy_draft": strategy,
        "strategy_review_round": 0,
        "current_node": "generate_product_strategy",
    }


def strategy_human_review(state: WorkflowState) -> dict:
    print("[strategy_review] Waiting for strategy review...")
    rnd = state.get("strategy_review_round", 0) + 1
    current = state.get("product_strategy_draft", "")
    feedback = ensure_str(interrupt({
        "type": "strategy_review",
        "title": f"Product Strategy Analysis Review (Round {rnd}/5)",
        "content": f"## Product Strategy Analysis\n\n{current}\n\n---\nPlease review. Click Approve or enter revision feedback.",
        "round": rnd,
        "actions": [
            {"id": "approve", "label": "Approve", "style": "primary"},
            {"id": "revise", "label": "Revise", "style": "default"},
        ],
    }))
    return {"strategy_review_feedback": feedback, "strategy_review_round": rnd, "current_node": "strategy_human_review"}


def route_strategy_review(state: WorkflowState) -> str:
    feedback = ensure_str(state.get("strategy_review_feedback", "")).strip().lower()
    rnd = state.get("strategy_review_round", 1)
    approve_kw = {"approve", "ok", "pass", "yes", "good", "done",
                  "\u901a\u8fc7", "\u6ca1\u95ee\u9898", "\u53ef\u4ee5", "\u786e\u8ba4", "\u597d\u7684"}
    if feedback in approve_kw or feedback.startswith("approve"):
        return "approved"
    if rnd >= 5:
        return "approved"
    return "revise"


async def revise_product_strategy(state: WorkflowState) -> dict:
    rnd = state.get('strategy_review_round', 1)
    print(f"[strategy_revise] Revising strategy round {rnd} (parallel)...")
    current = state.get('product_strategy_draft', '')
    feedback = state.get('strategy_review_feedback', '')
    spec = state.get('distilled_spec', '')

    current_by_id: dict[str, tuple[str, str]] = {}
    for heading, body in _split_sections(current):
        sid = _extract_section_id(heading)
        if sid:
            current_by_id[sid] = (heading, body)

    async def revise_one(sid: str, heading: str, instr: str, writer_idx: int, sem: asyncio.Semaphore):
        existing_heading, existing_body = current_by_id.get(sid, (heading, ""))
        system_prompt = (
            STRATEGY_COMMON_RULES
            + f"You are revising ONE existing section of the product strategy analysis based on user feedback.\n"
            + f"Target section:\n{heading}\n\n"
            + f"Section instruction:\n{instr}\n\n"
            + "Rules for revision:\n"
            + "- Apply user feedback ONLY if relevant to this section.\n"
            + "- If feedback is not about this section, keep current content as-is.\n"
            + "- Output complete section (heading + body), nothing else.\n"
            + "- Do NOT suggest product improvements or price changes."
        )
        user_prompt = (
            f"## Product Spec\n{spec}\n\n"
            f"## Current Section\n{existing_heading}\n{existing_body}\n\n"
            f"## User Feedback (may or may not apply here)\n{feedback}"
        )
        msgs = [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]
        writer = _SECTION_WRITERS[writer_idx % len(_SECTION_WRITERS)]
        async with sem:
            last_err = None
            for attempt in range(2):
                try:
                    resp = await asyncio.wait_for(writer.ainvoke(msgs), timeout=240)
                    content = _clean_section_output(resp.content or "", heading)
                    return sid, content
                except Exception as e:
                    last_err = e
                    print(f"[strategy_revise] section {sid} attempt {attempt+1} failed: {e}")
                    await asyncio.sleep(2)
            fallback = f"{existing_heading}\n{existing_body}" if existing_body else heading
            print(f"[strategy_revise] section {sid} kept original due to failure: {last_err}")
            return sid, fallback

    sem = asyncio.Semaphore(len(STRATEGY_SECTIONS))
    results = await asyncio.gather(*[
        revise_one(sid, heading, instr, idx, sem)
        for idx, (sid, heading, instr) in enumerate(STRATEGY_SECTIONS)
    ])
    by_id = {sid: content for sid, content in results}
    ordered = [by_id[sid] for sid, _h, _i in STRATEGY_SECTIONS]
    revised = "\n\n".join(ordered)
    return {"product_strategy_draft": revised, "current_node": "revise_product_strategy"}


def finalize_strategy_approved(state: WorkflowState) -> dict:
    return {"product_strategy_final": state.get("product_strategy_draft", ""), "current_node": "finalize_strategy"}


async def reflect_strategy(state: WorkflowState, *, store: BaseStore | None = None) -> dict:
    return await _reflect_generic(
        store=store,
        spec=state.get("distilled_spec", "") or "",
        draft=state.get("product_strategy_draft", "") or "",
        final=state.get("product_strategy_final", "") or "",
        feedback=state.get("strategy_review_feedback", "") or "",
        system_prompt=STRATEGY_REFLECT_SYSTEM,
        semantic_ns=STRATEGY_SEMANTIC,
        episodic_ns=STRATEGY_EPISODIC,
        tag="reflect_strategy",
    )
