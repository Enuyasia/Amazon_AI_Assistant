# -*- coding: utf-8 -*-
from langgraph.graph import StateGraph, END, START
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.store.base import BaseStore

from amazon_workflow.state import WorkflowState
from amazon_workflow.nodes.extract import (
    extract_document, distill_spec, generate_category, generate_keyword,
    spec_human_review, route_spec_review, apply_spec_feedback,
)
from amazon_workflow.nodes.keyword_review import (
    keyword_human_review, keyword_modifier, route_keyword_review, finalize_keyword_approved,
)
from amazon_workflow.nodes.agent import run_sellersprite_agent, extract_top30
from amazon_workflow.nodes.competitor import (
    score_similarity, competitor_human_review, parse_competitor_selection,
    competitor_confirm_review, route_competitor_confirm,
)
from amazon_workflow.nodes.scraper import scrape_competitors
from amazon_workflow.nodes.report import (
    generate_whitepaper,
    whitepaper_human_review, route_whitepaper_review, revise_whitepaper, reflect_whitepaper,
    generate_product_strategy,
    strategy_human_review, route_strategy_review, revise_product_strategy, finalize_strategy_approved,
    reflect_strategy,
)
from amazon_workflow.nodes.listing import (
    generate_listing_draft, listing_self_critique, listing_self_revise, route_self_audit,
    listing_human_review, route_listing_review,
    revise_listing, finalize_listing_approved, reflect_listing, generate_listing_chinese,
)


def build_graph(
    checkpointer: BaseCheckpointSaver | None = None,
    store: BaseStore | None = None,
) -> StateGraph:
    builder = StateGraph(WorkflowState)

    # Stage 1: document processing
    builder.add_node("extract_document", extract_document)
    builder.add_node("distill_spec", distill_spec)
    builder.add_node("spec_human_review", spec_human_review)
    builder.add_node("apply_spec_feedback", apply_spec_feedback)
    builder.add_node("generate_category", generate_category)

    # Stage 2: keyword review
    builder.add_node("keyword_human_review", keyword_human_review)
    builder.add_node("keyword_modifier", keyword_modifier)
    builder.add_node("finalize_keyword_approved", finalize_keyword_approved)

    # Stage 3: competitor search
    builder.add_node("run_sellersprite_agent", run_sellersprite_agent)
    builder.add_node("extract_top30", extract_top30)

    # Stage 4: competitor filtering
    builder.add_node("score_similarity", score_similarity)
    builder.add_node("competitor_human_review", competitor_human_review)
    builder.add_node("parse_competitor_selection", parse_competitor_selection)
    builder.add_node("competitor_confirm_review", competitor_confirm_review)

    # Stage 5: data scraping
    builder.add_node("scrape_competitors", scrape_competitors)

    # Stage 6: whitepaper generation + review (up to 5 rounds)
    builder.add_node("generate_whitepaper", generate_whitepaper)
    builder.add_node("whitepaper_human_review", whitepaper_human_review)
    builder.add_node("revise_whitepaper", revise_whitepaper)
    builder.add_node("reflect_whitepaper", reflect_whitepaper)

    # Stage 7: product strategy analysis + review (up to 5 rounds)
    builder.add_node("generate_keyword", generate_keyword)
    builder.add_node("generate_product_strategy", generate_product_strategy)
    builder.add_node("strategy_human_review", strategy_human_review)
    builder.add_node("revise_product_strategy", revise_product_strategy)
    builder.add_node("finalize_strategy_approved", finalize_strategy_approved)
    builder.add_node("reflect_strategy", reflect_strategy)

    # Stage 8: listing generation + LLM self-audit + review (up to 5 rounds)
    builder.add_node("generate_listing_draft", generate_listing_draft)
    builder.add_node("listing_self_critique", listing_self_critique)
    builder.add_node("listing_self_revise", listing_self_revise)
    builder.add_node("listing_human_review", listing_human_review)
    builder.add_node("revise_listing", revise_listing)
    builder.add_node("finalize_listing_approved", finalize_listing_approved)
    builder.add_node("reflect_listing", reflect_listing)
    builder.add_node("generate_listing_chinese", generate_listing_chinese)

    # ── Edges ──────────────────────────────────────────────────────────────────

    # Stage 1
    builder.add_edge(START, "extract_document")
    builder.add_edge("extract_document", "distill_spec")
    builder.add_edge("distill_spec", "spec_human_review")
    builder.add_conditional_edges("spec_human_review", route_spec_review,
                                  {"approved": "generate_category", "revise": "apply_spec_feedback"})
    builder.add_edge("apply_spec_feedback", "spec_human_review")

    # Stage 2: generate category -> human review (loop until approved) -> finalize
    builder.add_edge("generate_category", "keyword_human_review")
    builder.add_conditional_edges("keyword_human_review", route_keyword_review,
                                  {"approved": "finalize_keyword_approved", "revise": "keyword_modifier"})
    builder.add_edge("keyword_modifier", "keyword_human_review")

    # Stage 3
    builder.add_edge("finalize_keyword_approved", "run_sellersprite_agent")
    builder.add_edge("run_sellersprite_agent", "extract_top30")

    # Stage 4: score -> review -> parse -> confirm (loop until user confirms parsed selection)
    builder.add_edge("extract_top30", "score_similarity")
    builder.add_edge("score_similarity", "competitor_human_review")
    builder.add_edge("competitor_human_review", "parse_competitor_selection")
    builder.add_edge("parse_competitor_selection", "competitor_confirm_review")
    builder.add_conditional_edges("competitor_confirm_review", route_competitor_confirm,
                                  {"approved": "scrape_competitors", "revise": "competitor_human_review"})

    # Stage 5
    # (scrape_competitors entered via competitor_confirm_review approved branch)

    # Stage 6: whitepaper -> review loop -> reflect -> next stage
    builder.add_edge("scrape_competitors", "generate_whitepaper")
    builder.add_edge("generate_whitepaper", "whitepaper_human_review")
    builder.add_conditional_edges("whitepaper_human_review", route_whitepaper_review,
                                  {"approved": "reflect_whitepaper", "revise": "revise_whitepaper"})
    builder.add_edge("revise_whitepaper", "whitepaper_human_review")
    builder.add_edge("reflect_whitepaper", "generate_keyword")

    # Stage 7: keyword -> strategy -> review loop -> reflect -> next stage
    builder.add_edge("generate_keyword", "generate_product_strategy")
    builder.add_edge("generate_product_strategy", "strategy_human_review")
    builder.add_conditional_edges("strategy_human_review", route_strategy_review,
                                  {"approved": "finalize_strategy_approved", "revise": "revise_product_strategy"})
    builder.add_edge("revise_product_strategy", "strategy_human_review")
    builder.add_edge("finalize_strategy_approved", "reflect_strategy")
    builder.add_edge("reflect_strategy", "generate_listing_draft")

    # Stage 8: listing -> self-critique <-> self-revise loop (up to 2 revises) -> human review loop
    builder.add_edge("generate_listing_draft", "listing_self_critique")
    builder.add_conditional_edges("listing_self_critique", route_self_audit,
                                  {"approved": "listing_human_review", "revise": "listing_self_revise"})
    builder.add_edge("listing_self_revise", "listing_self_critique")
    builder.add_conditional_edges("listing_human_review", route_listing_review,
                                  {"approved": "finalize_listing_approved", "revise": "revise_listing"})
    builder.add_edge("revise_listing", "listing_human_review")
    builder.add_edge("finalize_listing_approved", "reflect_listing")
    builder.add_edge("reflect_listing", "generate_listing_chinese")
    builder.add_edge("generate_listing_chinese", END)

    if checkpointer is None:
        checkpointer = MemorySaver()
    return builder.compile(checkpointer=checkpointer, store=store)


workflow_app = build_graph()
