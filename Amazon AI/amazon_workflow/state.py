# -*- coding: utf-8 -*-
from typing import TypedDict, Optional


class WorkflowState(TypedDict):
    # Input
    file_path: str

    # Document extraction
    extracted_text: str
    distilled_spec: str
    spec_review_feedback: str
    spec_review_round: int

    # Keyword matrix
    raw_keyword: str
    keyword_matrix: str

    # BSR debate (category_taxonomist / ops_veteran / shopper_intent + judge)
    bsr_debate: dict

    # Keyword review
    keyword_review_feedback: str
    keyword_review_round: int
    final_keyword: str

    # Competitor search (Agent)
    agent_output: str
    top30_table: str

    # Competitor filtering
    similarity_table: str
    competitor_review_feedback: str
    selected_asins: list
    competitor_confirm_feedback: str
    competitor_confirm_round: int

    # Review and detail scraping
    scraped_competitors: list

    # Knowledge base (RAG)
    kb_leaf: str
    kb_references: dict

    # Competitor whitepaper
    competitor_whitepaper: str

    # Market research report (up to 5 revision rounds)
    market_research_draft: str
    market_review_1_feedback: str
    market_research_v2: str
    market_review_2_feedback: str
    market_research_v3: str
    market_review_3_feedback: str
    market_research_v4: str
    market_review_4_feedback: str
    market_research_v5: str
    market_review_5_feedback: str
    market_research_final: str
    market_review_round: int

    # Product strategy analysis
    product_strategy_draft: str
    strategy_review_feedback: str
    strategy_review_round: int
    product_strategy_final: str

    # Listing (up to 5 revision rounds)
    listing_draft: str
    listing_self_critique: str
    listing_self_audit_round: int
    listing_review_feedback: str
    listing_review_round: int
    listing_final: str
    listing_english: str
    listing_chinese: str

    # Flow control
    current_node: str
    error: Optional[str]
