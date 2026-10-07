"""
src/reinmann/agents/mathematician/agent.py — Matematikçi (Mathematician / Theoretical Core)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §2.6):
  - Sistemin teorik çekirdeği ve ispat inşacısıdır.
  - İspat Ağacı Kurgulama: Büyük problemleri alt problemlere ve bağımlı lemmalara böler (T -> L1, L2, L3).
  - Formal Geliştirme: Tanımlar, tümevarım, çelişki, değişken dönüşümü vb.
  - Deneyselci İletişimi: Sınır şartları için Deneyselci'ye özel hesaplama görevi verir.
  - Karşıtçı ile Çekişme: Tamamladığı ispat taslaklarını (PROOF V1) doğrudan Karşıtçı'nın saldırısına açar.
  - Zorunlu Ayrım: Çıktılarında KANITLANAN, KANITLANMAYAN ve ARAŞTIRMA FİKRİ katmanlarını kesinlikle ayırır.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

from ...bus.events import Event, EventType

logger = logging.getLogger("reinmann.agents.mathematician")


class Mathematician:
    """Teorik Çekirdek ve İspat İnşa Ajanı."""

    def __init__(self) -> None:
        self.role_id = "R:MATHEMATICIAN"

    def lookup_lemma(self, query: str, limit: int = 4) -> str:
        """Katalogda önceden kanıtlanmış veya çürütülmüş lemmaları sorgular."""
        from ...catalog.lemma_catalog import get_catalog
        return get_catalog().format_query_for_llm(query, limit=limit)

    def decompose_problem(self, theorem_id: str, statement: str, sub_goals: list[str]) -> list[dict[str, Any]]:
        """
        Büyük problemi alt lemmalara böler (T -> L1, L2, L3).
        """
        lemmas = []
        for i, goal in enumerate(sub_goals, 1):
            lemmas.append({
                "id": f"{theorem_id}:L{i}",
                "parent_theorem": theorem_id,
                "statement": goal,
                "kind": "LEMMA",
                "status": "UNVERIFIED",
                "requires": [f"{theorem_id}:L{i-1}"] if i > 1 else [],
            })
        return lemmas

    def build_proof_draft(
        self,
        target_claim: dict[str, Any],
        proved_steps: list[str],
        unproved_steps: list[str],
        research_ideas: list[str],
        technique: str = "Tümevarım / Doğrudan Çıkarım",
    ) -> Event:
        """
        Zorunlu Ayrım: KANITLANAN, KANITLANMAYAN ve ARAŞTIRMA FİKRİ katmanlarını kesinlikle ayırır.
        PROOF V1 taslağını oluşturur ve doğrudan Karşıtçı'nın saldırısına açar.
        """
        proof_id = f"PROOF:{uuid.uuid4().hex[:8]}"

        payload = {
            "proof_id": proof_id,
            "target_claim_id": target_claim.get("id"),
            "target_statement": target_claim.get("statement"),
            "technique": technique,
            # Zorunlu Anayasal Katmanlar (§2.6)
            "proved": proved_steps,            # KANITLANAN
            "unproved": unproved_steps,        # KANITLANMAYAN
            "research_ideas": research_ideas,  # ARAŞTIRMA FİKRİ
            "version": "PROOF_V1",
            "ready_for_adversary": True,
        }

        logger.info("Matematikçi ispat taslağı üretti: %s (hedef: %s)", proof_id, target_claim.get("id"))

        return Event(
            event_type=EventType.CLAIM_POSTED,
            emitter=self.role_id,
            payload=payload,
        )

    def request_experiment(self, expression: str, lower: int = 1, upper: int = 100) -> Event:
        """Sınır şartlarından emin olamadığında Deneyselci'ye hesaplama görevi verir."""
        return Event(
            event_type=EventType.EXPERIMENT_REQUESTED,
            emitter=self.role_id,
            payload={
                "caller": self.role_id,
                "task_type": "symbolic_verification",
                "expression": expression,
                "params": {"lower": lower, "upper": upper},
            },
        )

    def request_zero_inventory(
        self,
        lower: float,
        upper: float,
        sigma_lo: str = "2/5",
        sigma_hi: str = "3/5",
        panel_height: float = 1.0,
    ) -> Event:
        """
        Faz 1 boru hattı: Deneyselci'den [lower, upper] t-aralığında sertifikalı kök
        sayımı (argüman prensibi şerit envanteri) + kritik doğru işaret taraması ister.
        Sayıyı taslakta varsaymaz; yalnızca sertifikalı kâhin üretir ve hash'lenir.
        """
        return Event(
            event_type=EventType.EXPERIMENT_REQUESTED,
            emitter=self.role_id,
            payload={
                "caller": self.role_id,
                "task_type": "certified_zero_count",
                "expression": f"strip_inventory(sigma in [{sigma_lo}, {sigma_hi}], t in [{lower}, {upper}])",
                "params": {
                    "a": lower,
                    "b": upper,
                    "sigma_lo": sigma_lo,
                    "sigma_hi": sigma_hi,
                    "panel_height": panel_height,
                },
            },
        )
