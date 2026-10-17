"""
src/reinmann/agents/orchestrator/agent.py — Orkestratör (Central Orchestrator & Resource Manager)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §2.1 & §4, spec/roles.json):
  - Sistemin operasyonel, donanımsal ve mantıksal koordinatörüdür (R:ORCHESTRATOR).
  - Kaynak Yönetimi: 6x T4 VRAM havuzu (%95+ olunca kuyruğu dondurur).
  - Dinamik Ölçeklendirme & Darboğaz Çözümü (CRITICAL_BOTTLENECK noktasına odaklanma).
  - Duplicate Ajan Yönetimi: Merge Package aktarılmadan kapatma yapmaz.
  - Kilitlenme Müdahalesi: Mat/Karşıtçı sonsuz döngülerini çözme.
  - Source Access Gate: İnternet erişimini ONAYLI / SINIRLI / BEKLEMEDE / REDDEDİLDİ olarak yönetir.
  - Dinamik Verifier Tetikleme Skoru:
      TriggerScore = w1*Coverage + w2*Diversity + w3*Criticality + w4*Stagnation - w5*OpenAssumptions
  - Matematiksel doğruluğa KENDİSİ karar vermez!
"""
from __future__ import annotations

import logging
from typing import Any

from ...bus.events import Event as BusEvent, EventType
from ...bus.task_queue import TaskPriority, TaskQueue
from ...core.event import Event as CoreEvent
from ...graph.research_graph import ResearchGraph
from ..base import Agent

logger = logging.getLogger("reinmann.agents.orchestrator")


class Orchestrator(Agent):
    """Merkezi Operasyon ve Kaynak Yönetim Orkestratörü (R:ORCHESTRATOR)."""

    ROLE_ID = "R:ORCHESTRATOR"
    PROMPT_NAME = "orchestrator"
    SCHEMA_NAME = None
    OUTPUT_EVENTS = (
        "E:TaskAllocated",
        "E:PriorityChanged",
        "E:BranchThrottled",
        "E:BranchResumed",
        "E:VerifierTriggered",
    )
    ALLOWED_INPUTS = (
        "E:ProgressSummarized",
        "E:AttackCoverageRecorded",
        "E:FailurePatternRecorded",
        "E:VerifierAuditCompleted",
        "E:DefectReported",
    )
    AGENT_KIND = "compute"

    def __init__(
        self,
        task_queue: TaskQueue | None = None,
        graph: ResearchGraph | None = None,
        *,
        pre_proposal_gate: Any = None,
        thread_claims: Any = None,
        agent_id: str = "ORC-0001",
        seed: int = 41,
        toolchain: str = "v1.0.0",
        model: Any = None,
        model_family: str = "deterministic-scheduler",
    ) -> None:
        super().__init__(
            agent_id=agent_id,
            seed=seed,
            toolchain=toolchain,
            model=model,
            model_family=model_family or "deterministic-scheduler",
        )
        self.role_id = self.ROLE_ID
        self.task_queue = task_queue if task_queue is not None else TaskQueue()
        self.graph = graph if graph is not None else ResearchGraph()
        self._pre_proposal_gate = pre_proposal_gate
        self._thread_claims = thread_claims

        # 6x T4 VRAM Havuzu (6 x 16 GB = 96 GB toplam)
        self.total_vram_gb = 96.0
        self.used_vram_gb = 10.0
        self.vram_threshold_pct = 95.0

        # Tetikleme Ağırlıkları (§4)
        self.weights = {
            "w_coverage": 0.30,
            "w_diversity": 0.25,
            "w_criticality": 0.25,
            "w_stagnation": 0.20,
            "w_open_assumptions": 0.15,
        }
        self.trigger_threshold = 0.70

    @property
    def pre_proposal_gate(self) -> Any:
        if self._pre_proposal_gate is None:
            from ...memory.institutional_memory import PreProposalGate
            self._pre_proposal_gate = PreProposalGate()
        return self._pre_proposal_gate

    @property
    def thread_claims(self) -> Any:
        if self._thread_claims is None:
            from ...memory.institutional_memory import ThreadClaimManager
            self._thread_claims = ThreadClaimManager()
        return self._thread_claims

    def check_pre_proposal_gate(self, proposed_claim: str | dict[str, Any]) -> Any:
        """Özellik 1.4: Her R:MATHEMATICIAN veya R:HYPOTHESIS_GENERATOR önerisi öncesi zorunlu bellek sorgusu."""
        return self.pre_proposal_gate.check(proposed_claim)

    def force_release_stale_locks(self, now: Any = None) -> int:
        """Özellik 1.8: LOCK_TIMEOUT aşan kilitleri temizle (R:ORCHESTRATOR periyodik çağırır)."""
        return self.thread_claims.force_release_stale(now=now)

    @staticmethod
    def build_task(
        target_id: str = "N-0001",
        action: str = "evaluate_trigger",
    ) -> str:
        """Orkestrator gorev tanimi (INGILIZCE, INV-32)."""
        return f"Execute orchestrator action '{action}' on target '{target_id}'."

    def to_events(
        self,
        data: dict[str, Any],
        node_id: str = "",
        correlation_id: str = "",
        start_version: int = 1,
    ) -> list[CoreEvent]:
        """Orkestrator kararlarini anayasal olay zarflarina cevirir."""
        base = node_id or str(data.get("target_id") or "ORC-NODE")
        corr = correlation_id or base
        event_type = str(data.get("event_type") or "E:TaskAllocated")
        if event_type not in self.OUTPUT_EVENTS:
            event_type = "E:TaskAllocated"
        return [
            self._make_event(
                event_type,
                base,
                payload=dict(data),
                version=start_version,
                causation_id=None,
                correlation_id=corr,
            )
        ]

    # -----------------------------------------------------------------------
    # Kaynak Yönetimi ve Dinamik Ölçeklendirme (§2.1)
    # -----------------------------------------------------------------------
    def update_vram_usage(self, used_gb: float) -> bool:
        """
        VRAM kullanımını günceller.
        VRAM kritik seviyeye (%95+) ulaştığında kuyruğu dondurur.
        Yük düştüğünde kuyruğu çözer.
        """
        self.used_vram_gb = used_gb
        pct = (self.used_vram_gb / self.total_vram_gb) * 100.0

        if pct >= self.vram_threshold_pct:
            logger.warning("VRAM kritik seviyede (%%%0.1f)! Kuyruk donduruluyor.", pct)
            self.task_queue.freeze_queue()
            return False
        else:
            self.task_queue.unfreeze_queue()
            return True

    # -----------------------------------------------------------------------
    # Source Access Gate (İnternet / Dış Kaynak Kapısı) (§2.1)
    # -----------------------------------------------------------------------
    def evaluate_gate_access(self, requesting_role: str, target_domain: str) -> str:
        """
        Araştırmacı ve Şüpheci'nin internet erişim taleplerini teknik ve güvenlik
        süzgecinden geçirerek yönetir: ONAYLI, SINIRLI, BEKLEMEDE, REDDEDİLDİ.
        """
        if requesting_role not in ("R:RESEARCHER", "R:SKEPTIC"):
            logger.warning("Yetkisiz internet talebi: %s", requesting_role)
            return "REDDEDİLDİ"

        trusted_academic_domains = ["arxiv.org", "mathscinet.ams.org", "jstor.org", "springer.com", "eudml.org"]
        for domain in trusted_academic_domains:
            if domain in target_domain:
                return "ONAYLI"

        return "SINIRLI"

    # -----------------------------------------------------------------------
    # Dinamik Verifier Tetikleme Skoru (§4)
    # -----------------------------------------------------------------------
    def compute_trigger_score(
        self,
        coverage: float,
        diversity: float,
        criticality: float,
        stagnation: float,
        open_assumptions_count: int,
    ) -> float:
        """
        TriggerScore = w1*Coverage + w2*Diversity + w3*Criticality + w4*Stagnation - w5*OpenAssumptions
        """
        open_penalty = min(1.0, open_assumptions_count * 0.25)
        score = (
            self.weights["w_coverage"] * coverage
            + self.weights["w_diversity"] * diversity
            + self.weights["w_criticality"] * criticality
            + self.weights["w_stagnation"] * stagnation
            - self.weights["w_open_assumptions"] * open_penalty
        )
        return round(max(0.0, min(1.0, score)), 4)

    def evaluate_verifier_trigger(
        self,
        coverage: float,
        diversity: float,
        criticality: float,
        stagnation: float,
        open_assumptions_count: int,
        target_proof_chain: list[str],
    ) -> BusEvent | None:
        """
        Tetikleme skoru eşik değeri (Theta_verify) aştığında Doğrulayıcı'yı (Verifier)
        en yüksek öncelikle (Preemptive) devreye sokar.
        """
        score = self.compute_trigger_score(
            coverage=coverage,
            diversity=diversity,
            criticality=criticality,
            stagnation=stagnation,
            open_assumptions_count=open_assumptions_count,
        )

        logger.info("Verifier Tetikleme Skoru hesaplandı: %0.3f (Eşik: %0.2f)", score, self.trigger_threshold)

        if score >= self.trigger_threshold:
            logger.warning(
                "TriggerScore eşiği aşıldı (%0.3f >= %0.2f)! Rutin araştırma donduruluyor, Doğrulayıcı atanıyor.",
                score,
                self.trigger_threshold,
            )

            self.task_queue.push_task(
                role="R:VERIFIER",
                action="deep_refutation",
                payload={"target_proof_chain": target_proof_chain, "trigger_score": score},
                priority=TaskPriority.CRITICAL,
            )

            return BusEvent(
                event_type=EventType.TASK_CREATED,
                emitter=self.role_id,
                payload={
                    "assigned_role": "R:VERIFIER",
                    "action": "deep_refutation",
                    "trigger_score": score,
                    "target_proof_chain": target_proof_chain,
                    "preemptive_allocation": True,
                },
            )

        return None
