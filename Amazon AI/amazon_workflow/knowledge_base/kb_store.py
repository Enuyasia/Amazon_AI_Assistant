# -*- coding: utf-8 -*-
"""Filesystem store for KB samples. No DB, just JSON-per-ASIN + YAML category tree.

Conventions:
- samples/<leaf>/<ASIN>.json — one sample per file
- idempotent writes: if file exists and captured_at is within freshness_days, skip
- top_k queries load only metadata first, body loaded on demand
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterable, Optional

try:
    import yaml  # PyYAML usually available; fallback to hand parse
    _HAS_YAML = True
except ImportError:
    _HAS_YAML = False


KB_ROOT = Path(__file__).resolve().parent
SAMPLES_DIR = KB_ROOT / "samples"
CATEGORIES_FILE = KB_ROOT / "categories.yaml"


# ── category tree ─────────────────────────────────────────────────────────────

def load_category_tree() -> dict:
    """Load categories.yaml into {group: [leaf, ...]}. Safe without PyYAML."""
    text = CATEGORIES_FILE.read_text(encoding="utf-8")
    if _HAS_YAML:
        return yaml.safe_load(text) or {}
    tree: dict = {}
    current = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" ") and line.endswith(":"):
            current = line[:-1].strip()
            tree[current] = []
        elif line.lstrip().startswith("- ") and current:
            tree[current].append(line.lstrip()[2:].strip())
    return tree


def all_leaves() -> list[str]:
    return [leaf for leaves in load_category_tree().values() for leaf in leaves]


def add_leaf(parent_group: str, new_leaf: str) -> None:
    """Append a new leaf under an existing group. Creates its samples folder."""
    tree = load_category_tree()
    tree.setdefault(parent_group, [])
    if new_leaf in tree[parent_group]:
        return
    tree[parent_group].append(new_leaf)

    lines = []
    for group, leaves in tree.items():
        lines.append(f"{group}:")
        for leaf in leaves:
            lines.append(f"  - {leaf}")
        lines.append("")
    CATEGORIES_FILE.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    (SAMPLES_DIR / new_leaf).mkdir(parents=True, exist_ok=True)


# ── sample read/write ─────────────────────────────────────────────────────────

def sample_path(leaf: str, asin: str) -> Path:
    return SAMPLES_DIR / leaf / f"{asin}.json"


def write_sample(leaf: str, sample: dict, freshness_days: int = 14) -> Optional[Path]:
    """Idempotent write. Skip if same ASIN was captured within freshness window."""
    asin = sample.get("asin")
    if not asin:
        raise ValueError("sample.asin is required")
    target = sample_path(leaf, asin)
    target.parent.mkdir(parents=True, exist_ok=True)

    if target.exists():
        try:
            existing = json.loads(target.read_text(encoding="utf-8"))
            captured = datetime.fromisoformat(existing.get("captured_at", "1970-01-01"))
            if datetime.now() - captured < timedelta(days=freshness_days):
                return None
        except Exception:
            pass

    sample.setdefault("captured_at", datetime.now().strftime("%Y-%m-%d"))
    sample["category_leaf"] = leaf
    target.write_text(json.dumps(sample, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def read_sample(leaf: str, asin: str) -> Optional[dict]:
    p = sample_path(leaf, asin)
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def iter_samples(leaf: Optional[str] = None) -> Iterable[dict]:
    """Iterate all samples under a leaf (or all leaves if None)."""
    roots = [SAMPLES_DIR / leaf] if leaf else [SAMPLES_DIR / l for l in all_leaves()]
    for root in roots:
        if not root.exists():
            continue
        for f in sorted(root.glob("*.json")):
            try:
                yield json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue


# ── retrieval helpers ─────────────────────────────────────────────────────────

def top_k_by_score(
    leaf: str,
    label: str = "golden_sample",
    k: int = 3,
    min_score: float = 0.0,
) -> list[dict]:
    """Top-k samples under leaf filtered by label, sorted by quality_score desc."""
    pool = [
        s for s in iter_samples(leaf)
        if s.get("label") == label and float(s.get("quality_score", 0)) >= min_score
    ]
    pool.sort(key=lambda s: float(s.get("quality_score", 0)), reverse=True)
    return pool[:k]


def count_golden(leaf: str) -> int:
    return sum(1 for s in iter_samples(leaf) if s.get("label") == "golden_sample")
