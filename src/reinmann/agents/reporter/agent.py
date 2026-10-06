"""
src/reinmann/agents/reporter/agent.py — Raporcu (Research Progress Analyst)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §2.2):
  - Research Graph üzerinde salt okuma (read-only) yetkisiyle çalışır.
  - İlerleme Analizi: Çözülen lemmalar, açık adımlar, genel hedefe mesafe.
  - Durum Etiketleme: VERIFIED, STRONGLY_SUPPORTED, UNVERIFIED, QUESTIONABLE, FAILED, DISPROVED.
  - Kök Hata Analizi: (A -> B -> C -> Hata) analizi ve etkilenen yan dallar.
  - Duplicate Tespiti & Merge Package hazırlığı (kapatılacak ajanın birikimini devralana aktarır).
  - Doğrulayıcı Entegrasyonu: PARTIAL_RESULT entegrasyonu ve çalışma odağı tayini.
"""
from __future__ import annotations

import logging
from typing import Any

from ...bus.events import Event, EventType
from ...graph.model import NodeKind, NodeStatus
from ...graph.research_graph import ResearchGraph

logger = logging.getLogger("reinmann.agents.reporter")


class Reporter:
    """Araştırma İlerleme ve Durum Analisti (Salt Okunur)."""

    def __init__(self, graph: ResearchGraph) -> None:
        self.role_id = "R:REPORTER"
        self.graph = graph  # Salt okuma (read-only) referansı

    def analyze_progress(self, main_problem_id: str) -> dict[str, Any]:
        """Grafiği tarayarak ilerleme haritasını çıkarır."""
        all_nodes = self.graph.list_nodes(active_only=True)
        verified = [n for n in all_nodes if n.status == NodeStatus.VERIFIED]
        unverified = [n for n in all_nodes if n.status == NodeStatus.UNVERIFIED]
        partial = [n for n in all_nodes if n.status == NodeStatus.PARTIAL_RESULT]
        failed = [n for n in all_nodes if n.status in (NodeStatus.FAILED, NodeStatus.REFUTED, NodeStatus.DISPROVED)]

        total = len(all_nodes)
        progress_pct = (len(verified) / total * 100.0) if total > 0 else 0.0

        return {
            "main_problem_id": main_problem_id,
            "total_active_nodes": total,
            "verified_count": len(verified),
            "unverified_count": len(unverified),
            "partial_result_count": len(partial),
            "failed_count": len(failed),
            "progress_percentage": round(progress_pct, 2),
            "status": "IN_PROGRESS" if progress_pct < 100.0 else "COMPLETED",
        }

    def root_cause_analysis(self, failed_node_id: str) -> dict[str, Any]:
        """
        Kök Hata Analizi: A -> B -> C -> Hata zincirinde hatanın
        hangi varsayımdan kaynaklandığını ve etkilenen dalları çıkarır.
        """
        in_edges = self.graph.get_in_edges(failed_node_id)
        out_edges = self.graph.get_out_edges(failed_node_id)

        affected_branches = [e.target_id for e in out_edges]
        parent_dependencies = [e.source_id for e in in_edges]

        return {
            "failed_node": failed_node_id,
            "direct_dependencies": parent_dependencies,
            "affected_branches": affected_branches,
            "diagnosis": f"{failed_node_id} düğümündeki hata {len(affected_branches)} alt dalı etkiledi.",
        }

    def prepare_merge_package(self, closing_agent_id: str, surviving_agent_id: str, context: dict[str, Any]) -> dict[str, Any]:
        """
        Duplicate Ajan Kapatma Paketi (Merge Package):
        Kapatılacak ajanın ara adımlarını, başarısız denemelerini ve kaynaklarını paketler.
        """
        return {
            "closing_agent": closing_agent_id,
            "surviving_agent": surviving_agent_id,
            "intermediate_steps": context.get("steps", []),
            "failed_attempts": context.get("failed_attempts", []),
            "open_questions": context.get("open_questions", []),
            "package_ready": True,
        }

    def integrate_partial_result(self, partial_result_payload: dict[str, Any]) -> Event:
        """Doğrulayıcı'dan gelen PARTIAL_RESULT'ı tescil edip yeni çalışma odağını belirler."""
        lemma_id = partial_result_payload.get("lemma_id", "")
        statement = partial_result_payload.get("statement", "")

        logger.info("Raporcu kısmi sonucu entegre ediyor: %s", lemma_id)
        return Event(
            event_type=EventType.STATUS_UPDATED,
            emitter=self.role_id,
            payload={
                "target_id": lemma_id,
                "status": NodeStatus.PARTIAL_RESULT.value,
                "new_focus": f"{lemma_id} tescil edildi. Araştırma bu sağlam noktadan devam edecek: {statement}",
            },
        )
