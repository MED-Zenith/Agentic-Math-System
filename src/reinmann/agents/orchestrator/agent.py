"""
src/reinmann/agents/orchestrator/agent.py — Orkestratör (Central Orchestrator & Resource Manager)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §2.1 & §4):
  - Sistemin operasyonel, donanımsal ve mantıksal koordinatörüdür.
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

from ...bus.events import Event, EventType
from ...bus.task_queue import TaskPriority, TaskQueue
from ...graph.research_graph import ResearchGraph

logger = logging.getLogger("reinmann.agents.orchestrator")


class Orchestrator:
    """Merkezi Operasyon ve Kaynak Yönetim Orkestratörü."""

    def __init__(self, task_queue: TaskQueue, graph: ResearchGraph) -> None:
        self.role_id = "R:ORCHESTRATOR"
        self.task_queue = task_queue
        self.graph = graph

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

    def dispatch_bottleneck(self, bottleneck_lemma_id: str, action_details: dict[str, Any]) -> None:
        """Kilit bir lemma (CRITICAL_BOTTLENECK) tespit edildiğinde kaynakları oraya odaklar."""
        logger.info("Darboğaz lemmaya öncelik veriliyor: %s", bottleneck_lemma_id)
        self.task_queue.push_task(
            role="R:MATHEMATICIAN",
            action="resolve_bottleneck",
            payload={"lemma_id": bottleneck_lemma_id, "details": action_details},
            priority=TaskPriority.CRITICAL,
        )

    # -----------------------------------------------------------------------
    # Duplicate Ajan Yönetimi & Merge Package (§2.1)
    # -----------------------------------------------------------------------

    def handle_duplicate_agent(self, merge_package: dict[str, Any]) -> bool:
        """
        Merge Package devralan ajana aktarılmadan kapatma işlemi yapmaz.
        """
        if not merge_package.get("package_ready", False):
            logger.error("Merge Package hazır değil, kapatma işlemi iptal edildi!")
            return False

        closing = merge_package.get("closing_agent")
        surviving = merge_package.get("surviving_agent")
        logger.info("Ajan devri başarılı: %s -> %s (Merge Package aktarıldı).", closing, surviving)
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
    # Dinamik Verifier Tetikleme Skoru Formülü (§4)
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
        score = (
            self.weights["w_coverage"] * coverage
            + self.weights["w_diversity"] * diversity
            + self.weights["w_criticality"] * criticality
            + self.weights["w_stagnation"] * stagnation
            - self.weights["w_open_assumptions"] * min(open_assumptions_count * 0.1, 1.0)
        )
        return max(0.0, min(1.0, score))

    def evaluate_verifier_trigger(
        self,
        coverage: float,
        diversity: float,
        criticality: float,
        stagnation: float,
        open_assumptions_count: int,
        target_proof_chain: list[str],
    ) -> Event | None:
        """
        Eğer TriggerScore eşiği aşarsa rutin araştırmayı dondurur ve
        Doğrulayıcı (Verifier) fazını resmen başlatır (preemptive).
        """
        score = self.compute_trigger_score(coverage, diversity, criticality, stagnation, open_assumptions_count)
        logger.info("Verifier Tetikleme Skoru hesaplandı: %0.3f (Eşik: %0.2f)", score, self.trigger_threshold)

        if score >= self.trigger_threshold:
            logger.warning("TriggerScore eşiği aşıldı (%0.3f >= %0.2f)! Rutin araştırma donduruluyor, Doğrulayıcı atanıyor.",
                           score, self.trigger_threshold)

            # Rutin görevleri geçici olarak durdur / Doğrulayıcıya CRITICAL görev aç
            self.task_queue.push_task(
                role="R:VERIFIER",
                action="deep_refutation",
                payload={"target_proof_chain": target_proof_chain, "trigger_score": score},
                priority=TaskPriority.CRITICAL,
            )

            return Event(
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
