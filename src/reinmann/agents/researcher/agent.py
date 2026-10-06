"""
src/reinmann/agents/researcher/agent.py — Araştırmacı (Researcher)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §2.3):
  - Keşif motorudur; ham matematiksel malzeme toplar ve geliştirir.
  - Literatür taraması (Orkestratör onaylı Gate ile).
  - Disiplinlerarası bağlantılar ve Başarısızlık Madenciliği (elenmiş yaklaşımların analizi).
  - Deneyselci'ye parametrik test talebi iletebilir.
  - İletişim Sınırı: Bulgularını doğrudan Matematikçi'ye İLETEMEZ!
    Çıktısını Hipotez Üretici'ye, Şüpheci'ye ve Raporcu'ya sunar.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

from ...bus.events import Event, EventType

logger = logging.getLogger("reinmann.agents.researcher")


class Researcher:
    """Literatür, Örüntü ve Başarısızlık Madenciliği Ajanı."""

    def __init__(self) -> None:
        self.role_id = "R:RESEARCHER"

    def discover_lead(
        self,
        topic: str,
        gate_access: str = "ONAYLI",
        sources: list[dict[str, Any]] | None = None,
        analogies: list[str] | None = None,
    ) -> dict[str, Any]:
        """
        Keşif ve literatür taraması yapar.
        Gate Access: 'ONAYLI' veya 'SINIRLI' olmalıdır.
        """
        if gate_access not in ("ONAYLI", "SINIRLI"):
            raise PermissionError(
                f"Araştırmacı internet/kaynak kapısından onay almadan dış tarama yapamaz! Durum: {gate_access}"
            )

        lead_id = f"LEAD:{uuid.uuid4().hex[:8]}"
        discovery = {
            "id": lead_id,
            "topic": topic,
            "statement": f"{topic} üzerine disiplinlerarası bağıntı ve hipotez adayı",
            "sources": sources or [{"title": "Literatür taraması", "tier": "T1"}],
            "analogies": analogies or ["Analitik Sayılar Teorisi <-> Rastgele Matris Teorisi (GUE)"],
            "suggested_conditions": ["s in C", "Re(s) > 0"],
            "justifications": ["Rastgele matris özdeğer dağılımı ile zeta sıfırları arasındaki Montgomery-Odlyzko korelasyonu"],
            "created_by": self.role_id,
        }
        return discovery

    def mine_failures(self, failed_nodes: list[dict[str, Any]]) -> dict[str, Any]:
        """Başarısız yaklaşımlardan ders çıkarma (Failure Mining)."""
        lessons = []
        for fn in failed_nodes:
            lessons.append({
                "failed_node_id": fn.get("id"),
                "reason": fn.get("pruned_reason", "Bilinmeyen çöküş"),
                "alternative_direction": f"{fn.get('id')} yaklaşımındaki eksik varsayımı gevşeterek yeni formülasyon dene.",
            })

        return {
            "failure_mining_id": f"MINE:{uuid.uuid4().hex[:6]}",
            "lessons_learned": lessons,
            "count": len(lessons),
        }

    def emit_to_hypothesis_generator(self, discovery: dict[str, Any]) -> Event:
        """İletişim Sınırı: Çıktı doğrudan Matematikçiye gidemez, Hipotez Üreticiye gider."""
        return Event(
            event_type=EventType.TASK_CREATED,
            emitter=self.role_id,
            payload={
                "target_role": "R:HYPOTHESIS_GENERATOR",
                "action": "formulate",
                "discovery": discovery,
            },
        )
