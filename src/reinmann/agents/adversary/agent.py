"""
src/reinmann/agents/adversary/agent.py — Karşıtçı (Adversarial / Red Team)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §2.7):
  - Kırılma Noktası Arama: İspatın sonucuna değil, her çıkarım adımına (A => B) ayrı saldırır.
  - Sınır Durum ve Karşı Örnek: Sınır değerler (0, negatifler, sonsuz, dejenerik durumlar).
  - Karşı örnek için Deneyselci'ye hedefli tarama görevi verir.
  - Açık Bildirimi (GAP_FOUND): Hatanın yerini, ihlal edilen koşulu ve karşı örneği bildirir.
  - Hata Bulunamama Prensibi: Hata bulamadığında "İspat doğrudur" demez;
    "Mevcut saldırı kapsamında açık tespit edilemedi" der (VERIFIED veremez).
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

from ...bus.events import Event, EventType

logger = logging.getLogger("reinmann.agents.adversary")


class Adversary:
    """Aktif Saldırı ve Kırmızı Takım (Red Team) Ajanı."""

    def __init__(self) -> None:
        self.role_id = "R:ADVERSARY"

    def attack_inference_step(
        self,
        proof_payload: dict[str, Any],
        step_index: int = 0,
        tested_boundaries: list[str] | None = None,
        flaw_detected: dict[str, Any] | None = None,
    ) -> Event:
        """
        Matematikçinin çıkarım adımına saldırır.
        Hata bulunursa: GAP_FOUND
        Hata bulunamazsa: STEP_ATTACKED ('Mevcut saldırı kapsamında açık tespit edilemedi')
        """
        proof_id = proof_payload.get("proof_id", "")
        target_id = proof_payload.get("target_claim_id", "")
        boundaries = tested_boundaries or ["x=0", "x < 0", "dejenerik durumlar", "sonsuz sınırları"]

        if flaw_detected:
            # Açık Bildirimi (GAP_FOUND)
            logger.warning("Karşıtçı açık buldu! Hedef: %s, Adım: %s", target_id, step_index)
            return Event(
                event_type=EventType.GAP_FOUND,
                emitter=self.role_id,
                payload={
                    "target_id": target_id,
                    "proof_id": proof_id,
                    "step_index": step_index,
                    "reason": flaw_detected.get("reason", "Mantıksal çıkarım hatası"),
                    "violated_condition": flaw_detected.get("violated_condition", ""),
                    "counterexample": flaw_detected.get("counterexample"),
                    "tested_boundaries": boundaries,
                },
            )
        else:
            # Hata Bulunamama Prensibi: VERIFIED diyemez!
            logger.info("Karşıtçı saldırısı açık bulamadı (Hedef: %s)", target_id)
            return Event(
                event_type=EventType.STEP_ATTACKED,
                emitter=self.role_id,
                payload={
                    "target_id": target_id,
                    "proof_id": proof_id,
                    "step_index": step_index,
                    "verdict": "Mevcut saldırı kapsamında açık tespit edilemedi",
                    "can_verify": False,  # VERIFIED veremez
                    "tested_boundaries": boundaries,
                },
            )

    def request_counterexample_search(
        self,
        expression: str,
        lower: int = -100,
        upper: int = 100,
        counterexample_target: int | None = None,
    ) -> Event:
        """Karşı örnek bulmak için Deneyselci'ye doğrudan hedefli tarama görevi verir."""
        params: dict[str, Any] = {"lower": lower, "upper": upper}
        if counterexample_target is not None:
            params["counterexample_target"] = counterexample_target

        return Event(
            event_type=EventType.EXPERIMENT_REQUESTED,
            emitter=self.role_id,
            payload={
                "caller": self.role_id,
                "task_type": "counterexample_search",
                "expression": expression,
                "params": params,
            },
        )
