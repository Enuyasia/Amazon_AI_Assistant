# -*- coding: utf-8 -*-
"""
Node 11: Parallel scrape each ASIN's reviews and A+ details, then compress summary.
Fixes: retry logic, response validation, better error handling.
"""
import os
import sys
import asyncio
import json
import re
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

from amazon_workflow.state import WorkflowState
from models import gemini_flash
from langchain_core.messages import HumanMessage, SystemMessage
import httpx

from amazon_workflow.knowledge_base import (
    build_listing_references,
    classify_leaf,
    score_sample,
)
from amazon_workflow.knowledge_base.kb_store import write_sample

SCRAPE_API_URL = "https://scrapeapi.pangolinfo.com/api/v1/scrape"
SCRAPE_AUTH_TOKEN = os.getenv("PANGOLIN_TOKEN", "")
SCRAPE_HEADERS = {
    "Authorization": f"Bearer {SCRAPE_AUTH_TOKEN}",
    "Content-Type": "application/json",
}

COMPRESS_SYSTEM_PROMPT = """\
You are an Amazon competitor data analyzer.

Extract key information from two input data sources and output a structured summary:
- Data 1: Review data (from Review API)
- Data 2: Product details (from Scrape API)

Output Format:
ASIN: [extracted from data]
Title: [product title]
Bullet Points:
1. [first point, summarize in 15 words or less]
2. [second point]
3. [third point]
4. [fourth point]
5. [fifth point]

A+ Page Key Points: [core selling points from product description, max 3 sentences]

Top 5 Negative Review Pain Points (1-3 stars):
1. [high-frequency complaint theme]
2. [high-frequency complaint theme]
3. [high-frequency complaint theme]
4. [high-frequency complaint theme]
5. [high-frequency complaint theme]

Top 5 Positive Review Highlights (4-5 stars):
1. [high-frequency praise theme]
2. [high-frequency praise theme]
3. [high-frequency praise theme]
4. [high-frequency praise theme]
5. [high-frequency praise theme]

Constraints:
- Pain points and highlights must be summarized from actual review content, do not fabricate
- Keep each item under 15 words
- Bullet points extracted from features field, compressed summary
- A+ page key points extracted from productDescription field
- If data is missing, mark as N/A
- Never output raw JSON"""


def _is_valid_response(text: str) -> bool:
    """Check if the API response contains actual data."""
    if not text or len(text) < 50:
        return False
    try:
        data = json.loads(text)
        # Check for error responses
        if isinstance(data, dict):
            if data.get('code') not in (None, 0, 200, '0', '200'):
                return False
            if data.get('status') in ('error', 'failed', 'timeout'):
                return False
            # Check if there's actual content
            result = data.get('result') or data.get('data') or data.get('reviews') or data
            if not result:
                return False
        return True
    except Exception:
        # Not JSON - might be raw HTML or error text
        if 'error' in text.lower()[:200] or 'timeout' in text.lower()[:200]:
            return False
        return len(text) > 200


async def _fetch_with_retry(client: httpx.AsyncClient, payload: dict, label: str, max_retries: int = 3) -> str:
    """Fetch with retry logic and exponential backoff."""
    last_error = None
    for attempt in range(max_retries):
        try:
            if attempt > 0:
                wait = 2 ** attempt
                print(f"[scraper] {label} retry {attempt}/{max_retries-1}, waiting {wait}s...")
                await asyncio.sleep(wait)

            resp = await client.post(
                SCRAPE_API_URL,
                json=payload,
                headers=SCRAPE_HEADERS,
                timeout=150,
            )

            if resp.status_code != 200:
                last_error = f"HTTP {resp.status_code}"
                continue

            text = resp.text
            if _is_valid_response(text):
                return text
            else:
                last_error = f"Invalid response (len={len(text)}): {text[:100]}"
                print(f"[scraper] {label} invalid response on attempt {attempt+1}: {text[:80]}")

        except httpx.TimeoutException:
            last_error = "Timeout"
            print(f"[scraper] {label} timeout on attempt {attempt+1}")
        except Exception as e:
            last_error = str(e)
            print(f"[scraper] {label} error on attempt {attempt+1}: {e}")

    return f"Failed after {max_retries} attempts: {last_error}"


async def _fetch_reviews(client: httpx.AsyncClient, asin: str) -> str:
    payload = {
        "url": "https://www.amazon.com",
        "bizContext": {
            "bizKey": "review",
            "pageCount": 3,
            "asin": asin,
            "filterByStar": "all_stars",
            "sortBy": "recent",
        },
        "format": "json",
        "formatType": "all_formats",
        "mediaType": "all_contents",
        "parserName": "amzReviewV2",
    }
    return await _fetch_with_retry(client, payload, f"reviews/{asin}")


async def _fetch_product_detail(client: httpx.AsyncClient, asin: str) -> str:
    payload = {
        "url": f"https://www.amazon.com/dp/{asin}",
        "parserName": "amzProductDetail",
        "format": "json",
        "bizContext": {"zipcode": "10041"},
    }
    return await _fetch_with_retry(client, payload, f"detail/{asin}")


async def _scrape_and_compress_one(asin: str) -> str:
    """Scrape reviews and product detail in parallel, then compress with LLM."""
    async with httpx.AsyncClient() as client:
        review_data, detail_data = await asyncio.gather(
            _fetch_reviews(client, asin),
            _fetch_product_detail(client, asin),
        )

    # Check if both failed
    review_ok = not review_data.startswith("Failed")
    detail_ok = not detail_data.startswith("Failed")

    if not review_ok and not detail_ok:
        print(f"[scraper] ASIN {asin}: both review and detail fetch failed, skipping LLM")
        return f"ASIN: {asin}\nTitle: N/A\nBullet Points:\nN/A\nA+ Page Key Points: N/A\nTop 5 Negative Review Pain Points:\nN/A\nTop 5 Positive Review Highlights:\nN/A"

    messages = [
        SystemMessage(content=COMPRESS_SYSTEM_PROMPT),
        HumanMessage(content=(
            f"## Review Data\n{review_data[:10000]}\n\n"
            f"## Product Detail\n{detail_data[:10000]}"
        )),
    ]
    try:
        response = await asyncio.wait_for(gemini_flash.ainvoke(messages), timeout=120)
        return response.content
    except Exception as e:
        print(f"[scraper] ASIN {asin}: LLM compression failed: {e}")
        return f"ASIN: {asin}\nLLM compression failed: {e}\nRaw review snippet: {review_data[:500]}"


async def scrape_competitors_async(state: WorkflowState) -> dict:
    selected_asins = state.get("selected_asins", [])
    if not selected_asins:
        print("[scraper] No selected ASINs, skipping scrape")
        return {
            "scraped_competitors": [],
            "kb_leaf": "",
            "kb_references": {},
            "current_node": "scrape_competitors",
        }

    print(f"[scraper] Starting parallel scrape of {len(selected_asins)} competitors...")

    # Limit concurrency to 3 to avoid rate limiting
    semaphore = asyncio.Semaphore(3)

    async def limited_scrape(asin: str) -> str:
        async with semaphore:
            print(f"[scraper] Scraping ASIN: {asin}")
            return await _scrape_and_compress_one(asin)

    results = await asyncio.gather(
        *[limited_scrape(asin) for asin in selected_asins],
        return_exceptions=True,
    )

    scraped = []
    success_count = 0
    for asin, result in zip(selected_asins, results):
        if isinstance(result, Exception):
            scraped.append(f"ASIN: {asin}\nScrape failed: {result}")
        else:
            scraped.append(str(result))
            if "N/A" not in str(result)[:50]:
                success_count += 1

    print(f"[scraper] Done. {success_count}/{len(selected_asins)} successful.")

    kb_leaf, kb_refs = await _archive_to_kb(state, scraped)

    return {
        "scraped_competitors": scraped,
        "kb_leaf": kb_leaf,
        "kb_references": kb_refs,
        "current_node": "scrape_competitors",
    }


# ── Knowledge-base passive ingest ─────────────────────────────────────────────

_BULLET_LINE = re.compile(r"^\s*\d+\.\s+(.+?)\s*$")


def _parse_scraped_block(block: str) -> dict | None:
    """Parse one Gemini-compressed competitor block into a KB sample dict.

    The compressor (COMPRESS_SYSTEM_PROMPT) emits a fixed-section human-readable
    layout: ASIN / Title / Bullet Points (1-5) / A+ Page Key Points /
    Top 5 Negative Review Pain Points / Top 5 Positive Review Highlights.

    Returns None when the block is a failure placeholder (no title, or LLM
    compression failed). Caller should skip archiving in that case.
    """
    if not block or block.startswith("ASIN: ") is False and "ASIN:" not in block[:40]:
        return None

    lines = block.splitlines()
    asin = title = aplus = ""
    bullets: list[str] = []
    pains: list[str] = []
    praises: list[str] = []

    section = None
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        low = line.lower()
        if low.startswith("asin:"):
            asin = line.split(":", 1)[1].strip()
            section = None
            continue
        if low.startswith("title:"):
            title = line.split(":", 1)[1].strip()
            section = None
            continue
        if low.startswith("a+ page key points"):
            aplus = line.split(":", 1)[1].strip() if ":" in line else ""
            section = "aplus"
            continue
        if low.startswith("bullet points"):
            section = "bullets"
            continue
        if low.startswith("top 5 negative"):
            section = "pains"
            continue
        if low.startswith("top 5 positive"):
            section = "praises"
            continue

        m = _BULLET_LINE.match(raw)
        if not m:
            if section == "aplus" and not aplus:
                aplus = line
            continue
        item = m.group(1).strip()
        if item.upper() == "N/A":
            continue
        if section == "bullets" and len(bullets) < 5:
            bullets.append(item)
        elif section == "pains" and len(pains) < 5:
            pains.append(item)
        elif section == "praises" and len(praises) < 5:
            praises.append(item)

    if not asin or not title or title.upper() == "N/A":
        return None

    return {
        "asin": asin,
        "title": title,
        "bullets": bullets,
        "aplus_highlights": [aplus] if aplus and aplus.upper() != "N/A" else [],
        "pain_points_top5": pains,
        "praise_top5": praises,
    }


async def _archive_to_kb(state: WorkflowState, scraped: list[str]) -> tuple[str, dict]:
    """Score + archive each parsed competitor under the classified leaf, then
    build the two-stage Reference A/B block for Stage 8.

    Best-effort: any failure inside is swallowed so the main flow never breaks.
    """
    spec = state.get("distilled_spec", "") or ""
    try:
        routing = await classify_leaf(spec)
    except Exception as e:
        print(f"[kb_ingest] classify_leaf failed: {type(e).__name__}: {e}")
        return "", {}

    leaf = routing.get("leaf") or ""
    if not leaf:
        print(f"[kb_ingest] no leaf returned, propose={routing.get('propose_new_leaf')}")
        return "", {}
    print(f"[kb_ingest] leaf={leaf} (method={routing.get('method')}, conf={routing.get('confidence')})")

    parsed: list[dict] = []
    for block in scraped:
        rec = _parse_scraped_block(block)
        if rec:
            parsed.append(rec)

    async def _score_and_pack(rec: dict) -> dict:
        try:
            score = await score_sample(rec["title"], rec["bullets"])
        except Exception as e:
            print(f"[kb_ingest] score_sample failed for {rec.get('asin')}: {e}")
            return {}
        return {**rec, **score, "source": "stage5_scraper"}

    packed = await asyncio.gather(*[_score_and_pack(r) for r in parsed], return_exceptions=False)
    written = 0
    for p in packed:
        if not p:
            continue
        try:
            path = write_sample(leaf, p)
            if path:
                written += 1
        except Exception as e:
            print(f"[kb_ingest] write_sample failed for {p.get('asin')}: {e}")
    print(f"[kb_ingest] parsed={len(parsed)} written={written} skipped={len(parsed) - written} under {leaf}")

    try:
        tactical = [f"{p['title']} | " + " / ".join(p.get("bullets", []))[:160]
                    for p in parsed if p]
        refs = build_listing_references(leaf=leaf, tactical_competitors=tactical)
    except Exception as e:
        print(f"[kb_ingest] build_listing_references failed: {e}")
        refs = {}
    return leaf, refs


scrape_competitors = scrape_competitors_async
