"""
src/reinmann/flywheel/promotion_gate.py — Benchmark Terfi Kapısı

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §6):
  - Yeni model, belirlenen formal benchmark barajını (Minerva, Olympiad vb.) geçmeden üretime alınamaz.
  - TERFİ KAPISI İLKESİ: Model terfi ettiğinde Research Graph SIFIRLANMAZ;
    yeni model önceki modelin ürettiği grafiği ve açık lemmaları devralır.
"""
from __future__ import annotations

import logging
from typing import Any

from ..graph.research_graph import ResearchGraph

logger = logging.getLogger("reinmann.flywheel.promotion_gate")


class BenchmarkPromotionGate:
    """Aday Modellerin Üretime Alınma ve Terfi Kapısı."""

    def __init__(self, graph: ResearchGraph, passing_threshold: float = 0.80) -> None:
        self.graph = graph
        self.passing_threshold = passing_threshold
        self.active_model_version = "v1.0"

    def evaluate_candidate(
        self,
        candidate_model_id: str,
        benchmark_scores: dict[str, float],
    ) -> dict[str, Any]:
        """
        benchmark_scores:
          - 'formal_math': float
          - 'reasoning_suite': float
          - 'frontier_barrier': float
        """
        scores = list(benchmark_scores.values())
        avg_score = sum(scores) / len(scores) if scores else 0.0

        passed = avg_score >= self.passing_threshold

        if passed:
            logger.warning("Yeni model terfi etti: %s (Skor: %0.2f >= %0.2f)", candidate_model_id, avg_score, self.passing_threshold)
            prev_version = self.active_model_version
            self.active_model_version = candidate_model_id

            # TERFİ KAPISI İLKESİ: GRAPH SIFIRLANMAZ!
            active_nodes_count = len(self.graph.list_nodes(active_only=True))

            return {
                "promoted": True,
                "candidate": candidate_model_id,
                "previous_version": prev_version,
                "average_score": avg_score,
                "graph_preserved": True,
                "inherited_active_nodes": active_nodes_count,
                "message": f"Model {candidate_model_id} üretime alındı. Research Graph ({active_nodes_count} düğüm) korunarak yeni modele devredildi.",
            }
        else:
            logger.info("Aday model barajı geçemedi: %s (Skor: %0.2f < %0.2f). Ağırlıklar reddedildi.",
                        candidate_model_id, avg_score, self.passing_threshold)
            return {
                "promoted": False,
                "candidate": candidate_model_id,
                "average_score": avg_score,
                "message": "Aday model benchmark barajını geçemedi. Mevcut model ile devam ediliyor.",
            }
