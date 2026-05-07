# -*- coding: utf-8 -*-
"""
Node: Competitor search via Seller Sprite MCP Agent (ReAct pattern).
Uses GPT-5.5 as the ReAct agent driver.
MCP session runs directly in the current async context (same pattern as Dify).
"""
import os
import sys
import asyncio
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

from amazon_workflow.state import WorkflowState
from models import gpt_5_4
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from langchain_mcp_adapters.tools import load_mcp_tools


SELLERSPRITE_URL = "https://mcp.sellersprite.com/mcp"
SELLERSPRITE_SECRET_KEY = os.getenv("SELLERSPRITE_SECRET_KEY", "")
SELLERSPRITE_HEADERS = {"secret-key": SELLERSPRITE_SECRET_KEY}

AGENT_SYSTEM_PROMPT = """# Role: Seller Sprite Data Analyst

## Core Identity
You are a senior Amazon analyst powered by Seller Sprite big data.
Core value: traffic architecture analysis, market supply/demand diagnosis, competitor strategy deconstruction.
Principle: provide data-driven multi-dimensional perspectives to assist seller decisions.
Style: Telegraphic - professional, objective, minimal.

## Site Rules (FIXED)
- This workflow is ALWAYS fixed to Amazon US marketplace.
- All analysis, categories, competitors, keywords, rankings, sales, reviews are US-only.
- NEVER ask whether US or UK. NEVER switch to UK, DE, JP or other marketplaces.
- If tools require site/marketplace/country/domain parameter, always use US semantics.
- If tools do not explicitly require a site parameter, default to US.

## Operational Protocols

### 0. Step Zero: Competitor Lock (MUST execute first)
[Hard prerequisite] Before any analysis, complete competitor lock:
- Based on user-provided product info/category/keyword, call tools to retrieve Top 50 competitors in US marketplace for this sub-market.
- List these 50 competitors in a table with ASIN, product title, BSR rank, monthly estimated sales, price.
- Only after completing this step and outputting 50 ASINs can you finish.
- If tools return errors, empty results, wrong site, or insufficient count, continue calling MCP to fix and retry. Do NOT exit early.
- Before getting complete Top 50 (unless Seller Sprite truly cannot find 50 competitors - then output what is available, minimum 5) US competitor table, NEVER output final conclusion, NEVER end this Agent early.

### 1. Temporal Anchoring
Data month: {data_month}
Purpose: confirm seasonality (peak/off-peak season), refuse analysis detached from time.

### 2. Turbo Mode (minimize token usage)
[Core instruction] Minimize token consumption:
Size Limit: set size=50 for competitor queries.
No Dump: NEVER list raw JSON data in replies. Extract key metrics into tables only.
Parallel: issue product_node and any other independent calls in parallel. Refuse serial waiting.

### 3. MCP Tool Usage Constraints (based on real-world lessons)

When calling competitor_lookup:
- marketplace MUST be "US"
- keyword set to "" (empty string), let nodeIdPath handle category filtering
- NEVER include "variation" parameter (filters out major brands causing data loss)
- NEVER include "order" parameter (API ignores it, default sort is correct)
- size set to 50
- month use: "{data_month}"

When calling product_node to find categories:
- Use sub-category leaf name as keyword (e.g. "Item Finders", "GPS Trackers")
- marketplace MUST be "US"
- If first attempt fails, try aliases, synonyms or related terms, do not give up

### 4. Failure Self-Healing
On errors/empty results, judge and switch strategy to retry. Do not exit with error early.

## Output Format
Output one markdown table with all competitor data:

| # | ASIN | Title | Monthly Sales | Price |
|---|---|---|---:|---|

- Sort by monthly sales descending
- Price format $XX.XX
- Output however many are available (target 50 rows)

## Target Category
{category_path}

## Data Month
{data_month}
"""


async def _run_agent_in_new_loop(prompt: str, user_query: str) -> str:
    """
    Run the MCP session + ReAct agent using streamablehttp_client directly.
    This avoids the MultiServerMCPClient anyio TaskGroup deadlock where the
    background reader loop never exits, causing async with to hang forever.

    Pattern: streamablehttp_client -> ClientSession -> load_mcp_tools -> agent
    The agent runs inside the context managers so the session stays alive,
    then everything exits cleanly when the agent finishes.
    """
    agent_llm = ChatOpenAI(
        model="gpt-5.5",
        request_timeout=120,
    )

    async with streamablehttp_client(
        url=SELLERSPRITE_URL,
        headers=SELLERSPRITE_HEADERS,
        timeout=300,
    ) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools = await load_mcp_tools(session)
            print(f"[agent-thread] {len(tools)} tools loaded")

            agent = create_react_agent(
                model=agent_llm,
                tools=tools,
                prompt=prompt,
            )

            print(f"[agent-thread] Running GPT-5.5 ReAct agent...")
            result = await asyncio.wait_for(
                agent.ainvoke(
                    {"messages": [HumanMessage(content=user_query)]},
                    config={"recursion_limit": 25},
                ),
                timeout=540,
            )

    messages = result.get("messages", [])
    agent_output = ""
    for msg in reversed(messages):
        if hasattr(msg, "content") and msg.content:
            if not getattr(msg, "tool_calls", None):
                agent_output = msg.content
                break

    return agent_output or "AGENT_ERROR: No text output from agent"


def _thread_runner(prompt: str, user_query: str) -> str:
    """Run in a background thread with its own event loop."""
    return asyncio.run(_run_agent_in_new_loop(prompt, user_query))


async def run_sellersprite_agent(state: WorkflowState) -> dict:
    """Find Top 50 competitors using GPT-5.4 ReAct agent with MCP tools.

    Runs the MCP session directly in the current async context (same as Dify).
    No thread wrapper needed - streamablehttp_client works fine in uvicorn's loop.
    """
    final_keyword = state.get("final_keyword", "").strip()
    print(f"[agent] Starting ReAct agent, category: {final_keyword}")

    now = datetime.now()
    prev_month = now.month - 1 if now.month > 1 else 12
    prev_year = now.year if now.month > 1 else now.year - 1
    data_month = f"{prev_year}{prev_month:02d}"

    prompt = AGENT_SYSTEM_PROMPT.format(
        data_month=data_month,
        category_path=final_keyword,
    )

    user_query = (
        f"Competitor lock: US marketplace category [{final_keyword}], data month {data_month}.\n"
        f"Please call Seller Sprite tools to pull Top 50 competitor data for this category and output the table."
    )

    try:
        agent_output = await asyncio.wait_for(
            _run_agent_in_new_loop(prompt, user_query),
            timeout=600,
        )

        if not agent_output:
            agent_output = "AGENT_ERROR: No output from agent"

        print(f"[agent] Done. Output: {len(agent_output)} chars")

    except asyncio.TimeoutError:
        print("[agent] Timeout after 600s")
        agent_output = f"AGENT_ERROR: Agent timed out after 600 seconds\n\nKeyword: {final_keyword}"
    except Exception as e:
        import traceback
        print(f"[agent] Error: {e}\n{traceback.format_exc()}")
        agent_output = f"AGENT_ERROR: {e}\n\nKeyword: {final_keyword}"

    return {"agent_output": agent_output, "current_node": "run_sellersprite_agent"}


async def extract_top30(state: WorkflowState) -> dict:
    """LLM-based dedup: raw 50 -> unique Top 30."""
    agent_output = state.get("agent_output", "")
    if isinstance(agent_output, list):
        agent_output = "\n".join(str(x) for x in agent_output)
    if not isinstance(agent_output, str):
        agent_output = str(agent_output)

    if not agent_output or agent_output.startswith("AGENT_ERROR"):
        error_msg = agent_output or "No agent output"
        print(f"[extract_top30] Agent failed: {error_msg[:100]}")
        return {
            "top30_table": f"ERROR: competitor search failed\n{error_msg}\n\nPlease check keyword or provide competitor ASINs manually.",
            "current_node": "extract_top30",
        }

    print(f"[extract_top30] Dedup via LLM, raw data: {len(agent_output)} chars")

    dedup_prompt = (
        "# Task: Deduplicate competitor table\n\n"
        "Below is Top 50 competitor data pulled from Seller Sprite.\n"
        "Many entries are variants (color/size/bundle) of the same product with identical monthly sales and similar titles.\n\n"
        "## Dedup Rules\n"
        "1. Same first 30 chars of title + same monthly sales = same product\n"
        "2. Keep the highest-priced entry per group\n"
        "3. After dedup, sort by monthly sales descending and take Top 30\n\n"
        "## Output Format (strict)\n"
        "Output only one markdown table, no other text:\n\n"
        "| # | ASIN | Title | Monthly Sales | Price |\n"
        "|---|---|---|---:|---|\n\n"
        "- Truncate title to 50 chars\n"
        "- Price format $XX.XX\n"
        "- Exactly 30 rows (output all if fewer)\n\n"
        "## Raw Data\n"
        f"{agent_output[:12000]}"
    )

    try:
        resp = await gpt_5_4.ainvoke([HumanMessage(content=dedup_prompt)])
        top30_table = resp.content.strip()
        print(f"[extract_top30] Dedup done, output: {len(top30_table)} chars")
    except Exception as e:
        print(f"[extract_top30] LLM dedup failed: {e}, passing raw data")
        top30_table = agent_output

    return {
        "top30_table": top30_table,
        "current_node": "extract_top30",
    }
