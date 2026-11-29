"""
reinmann/knowledge — Extensible P vs NP & Computational Complexity Knowledge Base.

Manages the canonical research corpus gathered from frontier complexity theory,
live user-ingested notes/papers (via CLI `kb-add`, file ingest, or `inbox/pending`),
and Epistemic Firewall / barrier-profile enforcement (`INV-01`).
"""
from .default_corpus import DEFAULT_P_VS_NP_KNOWLEDGE_CORPUS
from .p_vs_np_kb import (
    VALID_KB_CATEGORIES,
    KnowledgeEntry,
    PvsNPKnowledgeBase,
    get_p_vs_np_kb,
)

__all__ = [
    "DEFAULT_P_VS_NP_KNOWLEDGE_CORPUS",
    "VALID_KB_CATEGORIES",
    "KnowledgeEntry",
    "PvsNPKnowledgeBase",
    "get_p_vs_np_kb",
]
