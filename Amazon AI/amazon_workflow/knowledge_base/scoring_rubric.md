# Listing Sample Scoring Rubric (0-10)

Used by `kb_scorer.score_sample` to grade competitor listings for the RAG library.
Reuses the intent of `nodes/listing.py::LISTING_CRITIC_SYSTEM`, but adapted for
samples that already live on Amazon (no source-of-truth to check against).

## Hard compliance (any violation -> cap at 6.9, label=anti_pattern)
- Title length <= 200 chars
- No banned symbols: ! $ ? _ { } ^ ¬ ¦
- No emojis
- No warranty / refund / guarantee language (EN + ZH)
- Root-word repetition in title <= 2

## Quality dimensions (0-10)
- **market_insight (50%)** — scenario richness, persona clarity, pain-point coverage
- **product_feature (30%)** — specs translated into benefits (FABE); penalize raw parameter dumps
- **keyword_seo (20%)** — natural keyword embedding, no stuffing, title/bullet split correct

Weighted total -> `quality_score`.

## Labels
- `>= 9.0 AND compliance=Pass` -> `golden_sample`
- `<= 5.0 OR compliance=Fail` -> `anti_pattern`
- otherwise -> `neutral` (NOT indexed into retrieval pool)

## Calibration anchors (for human reference)
- 9.5 — iShare wireless CarPlay: Meeting / Church / Classroom multi-scenario, FABE bullets, zero stuffing
- 9.0 — Anker HDMI kit: clean compatibility anchor (iPhone 15 / iPad Pro), benefit-first bullets
- 7.0 — average factory listing: compliant but flat, spec-heavy
- 5.0 — vnilrgle-style parameter dump, comma-spliced keywords
- 3.0 — banned-symbol title, warranty language in bullets
