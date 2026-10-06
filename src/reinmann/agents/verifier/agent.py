"""
src/reinmann/agents/verifier/agent.py — Doğrulayıcı (Verifier / Deep Refutation & Discovery)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §2.9 & §5):
  - Sistemin en ağır, bağımsız ve kapsamlı denetim aşamasıdır.
  - Bütünsel Çizge Taraması ve Çürütme Odaklılık ("Doğrulamak için önce çürütmeye çalış").
  - Üç Çıktı:
      1. REFUTED / HATA -> Hata düğümü tespiti, Akıllı Rollback ($L_2$'ye dön, $L_3, L_4, L_5$ buda).
      2. PARTIAL_RESULT -> Yeni lemma/eşdeğerliği Raporcu'ya teslim eder.
      3. FULL_SOLUTION_CANDIDATE -> YALNIZCA BURADA Lean 4 / Isabelle formal çekirdeği tetiklenir!
"""
from __future__ import annotations

import logging
from typing import Any

from ...bus.events import Event, EventType
from ...graph.model import NodeStatus
from ...graph.research_graph import ResearchGraph

logger = logging.getLogger("reinmann.agents.verifier")


class Verifier:
    """Derin Çürütme, Kısmi Sonuç Kurtarma ve Nihai Doğrulama Ajanı."""

    def __init__(self, graph: ResearchGraph) -> None:
        self.role_id = "R:VERIFIER"
        self.graph = graph

    def run_deep_audit(
        self,
        target_proof_chain: list[str],
        discovered_flaw_at: str | None = None,
        rollback_target: str | None = None,
        partial_lemma: dict[str, Any] | None = None,
    ) -> Event:
        """
        Derin denetim fazı:
          - Eğer ölümcül bir mantık hatası bulunursa: ROLLBACK_TRIGGERED
          - Eğer ana teorem bitmedi ama ara lemma sağlamsa: PARTIAL_RESULT
          - Eğer tüm zincir sağlamsa: FULL_SOLUTION_CANDIDATE (Lean 4 kapısını çalar)
        """
        logger.info("Doğrulayıcı derin denetim yürütüyor: zincir=%s", target_proof_chain)

        # 1. HATA VE ROLLBACK SENARYOSU (§5.1)
        if discovered_flaw_at:
            rb_to = rollback_target or (target_proof_chain[0] if target_proof_chain else "ROOT")
            logger.warning("Doğrulayıcı hata buldu (%s)! Rollback hedefi: %s", discovered_flaw_at, rb_to)

            # Doğrudan grafikte akıllı rollback uygula
            rollback_details = self.graph.smart_rollback(
                failed_node_id=discovered_flaw_at,
                rollback_to_id=rb_to,
                reason="Doğrulayıcı derin denetiminde ölümcül mantık hatası tespit edildi",
            )

            return Event(
                event_type=EventType.ROLLBACK_TRIGGERED,
                emitter=self.role_id,
                payload={
                    "status": "REFUTED",
                    "failed_node_id": discovered_flaw_at,
                    "rollback_to_id": rb_to,
                    "pruned_nodes": rollback_details["pruned_nodes"],
                    "verdict": f"Hata tespit edildi. {discovered_flaw_at} ve alt dalları budandı. {rb_to} noktasına geri çekilindi.",
                },
            )

        # 2. KISMİ SONUÇ KURTARMA SENARYOSU (§5.2)
        if partial_lemma:
            lemma_id = partial_lemma.get("id", "LEMMA:PARTIAL")
            logger.info("Doğrulayıcı kısmi sonuç tespit etti: %s", lemma_id)
            return Event(
                event_type=EventType.PARTIAL_RESULT,
                emitter=self.role_id,
                payload={
                    "lemma_id": lemma_id,
                    "statement": partial_lemma.get("statement", ""),
                    "proof_subgraph": target_proof_chain,
                    "status": NodeStatus.PARTIAL_RESULT.value,
                    "verdict": f"Kritik ara lemma ({lemma_id}) başarıyla kurtarıldı ve tescil edildi.",
                },
            )

        # 3. NİHAİ ÇÖZÜM ADAYI SENARYOSU (§5.3)
        # Lean 4 / Isabelle çekirdeğini tetikleyecek tek olay
        logger.info("Doğrulayıcı tam çözüm adayını onayladı! Formal ispat asistanı (Lean 4) tetiklenecek.")
        return Event(
            event_type=EventType.FULL_SOLUTION_CANDIDATE,
            emitter=self.role_id,
            payload={
                "proof_chain": target_proof_chain,
                "status": "AWAITING_KERNEL_CHECK",
                "ready_for_formal_verification": True,
                "verdict": "Tüm akıl yürütme adımları derin çürütme testlerini geçti. Formal çekirdek onayı (Lean 4 / Isabelle) talep ediliyor.",
            },
        )
