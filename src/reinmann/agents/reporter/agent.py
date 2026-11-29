"""
src/reinmann/agents/reporter/agent.py — Raporcu (Research Progress Analyst)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §2.2 & spec/roles.json):
  - Research Graph üzerinde salt okuma (read-only) yetkisiyle çalışır (R:REPORTER).
  - İlerleme Analizi: Çözülen lemmalar, açık adımlar, genel hedefe mesafe.
  - Durum Etiketleme: VERIFIED, STRONGLY_SUPPORTED, UNVERIFIED, QUESTIONABLE, FAILED, DISPROVED.
  - Kök Hata Analizi: (A -> B -> C -> Hata) analizi ve etkilenen yan dallar.
  - Duplicate Tespiti & Merge Package hazırlığı (kapatılacak ajanın birikimini devralana aktarır).
  - Doğrulayıcı Entegrasyonu: PARTIAL_RESULT entegrasyonu ve çalışma odağı tayini.
"""
from __future__ import annotations

import logging
from typing import Any

from ...bus.events import Event as BusEvent, EventType
from ...core.event import Event as CoreEvent
from ...graph.model import NodeStatus
from ...graph.research_graph import ResearchGraph
from ..base import Agent

logger = logging.getLogger("reinmann.agents.reporter")


class Reporter(Agent):
    """Araştırma İlerleme ve Durum Analisti (Salt Okunur, R:REPORTER)."""

    ROLE_ID = "R:REPORTER"
    PROMPT_NAME = "reporter"
    SCHEMA_NAME = "research_report"
    OUTPUT_EVENTS = (
        "E:ProgressSummarized",
        "E:FailurePatternRecorded",
        "E:SubproofsMerged",
        "E:PartialResultPackaged",
    )
    ALLOWED_INPUTS = (
        "E:ProofStepPublished",
        "E:DefectReported",
        "E:SkepticVerdictIssued",
        "E:ExperimentCompleted",
        "E:VerifierAuditCompleted",
        "E:KernelCheckPassed",
        "E:KernelCheckFailed",
    )
    AGENT_KIND = "llm"

    def __init__(
        self,
        graph: ResearchGraph | None = None,
        *,
        agent_id: str = "REP-0001",
        seed: int = 41,
        toolchain: str = "v1.0.0",
        model: Any = None,
        model_family: str = "",
    ) -> None:
        super().__init__(
            agent_id=agent_id,
            seed=seed,
            toolchain=toolchain,
            model=model,
            model_family=model_family,
        )
        self.role_id = self.ROLE_ID
        self.graph = graph if graph is not None else ResearchGraph()

    @staticmethod
    def build_task(
        solved: list[str] | None = None,
        open_nodes: list[str] | None = None,
        failures: list[str] | None = None,
    ) -> str:
        """Graf ilerleme ve birlestirme ozeti gorevi (INGILIZCE, INV-32)."""
        lines = [
            "Summarize current research graph progress, root-cause failure patterns, "
            "and mergeable subproofs.",
            "",
            "SOLVED NODES: " + (", ".join(solved) if solved else "(none)"),
            "OPEN NODES: " + (", ".join(open_nodes) if open_nodes else "(none)"),
            "FAILURES: " + (", ".join(failures) if failures else "(none)"),
        ]
        return "\n".join(lines)

    def to_events(
        self,
        data: dict[str, Any],
        node_id: str = "",
        correlation_id: str = "",
        start_version: int = 1,
    ) -> list[CoreEvent]:
        """Raporlayici ciktisini anayasal olay zarflarina cevirir."""
        base = node_id or str(data.get("target_id") or "REP-0001")
        corr = correlation_id or base
        events: list[CoreEvent] = []
        v = start_version

        ev_prog = self._make_event(
            "E:ProgressSummarized",
            base,
            payload=dict(data),
            version=v,
            causation_id=None,
            correlation_id=corr,
        )
        events.append(ev_prog)
        v += 1

        if data.get("merged_lemmas"):
            events.append(
                self._make_event(
                    "E:SubproofsMerged",
                    base,
                    payload={
                        "target_theorem_id": str(data.get("target_theorem_id", base)),
                        "merged_lemmas": list(data.get("merged_lemmas") or []),
                    },
                    version=v,
                    causation_id=ev_prog.event_id,
                    correlation_id=corr,
                )
            )
            v += 1

        if data.get("partial_result"):
            events.append(
                self._make_event(
                    "E:PartialResultPackaged",
                    base,
                    payload=dict(data["partial_result"]),
                    version=v,
                    causation_id=ev_prog.event_id,
                    correlation_id=corr,
                )
            )

        return events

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

    def prepare_merge_package(
        self,
        closing_agent_id: str,
        surviving_agent_id: str,
        context: dict[str, Any],
    ) -> dict[str, Any]:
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

    def integrate_partial_result(self, partial_result_payload: dict[str, Any]) -> BusEvent:
        """Doğrulayıcı'dan gelen PARTIAL_RESULT'ı tescil edip yeni çalışma odağını belirler."""
        lemma_id = partial_result_payload.get("lemma_id", "")
        statement = partial_result_payload.get("statement", "")

        logger.info("Raporcu kısmi sonucu entegre ediyor: %s", lemma_id)
        return BusEvent(
            event_type=EventType.STATUS_UPDATED,
            emitter=self.role_id,
            payload={
                "target_id": lemma_id,
                "status": NodeStatus.PARTIAL_RESULT.value,
                "new_focus": f"{lemma_id} tescil edildi. Araştırma bu sağlam noktadan devam edecek: {statement}",
            },
        )
