"""
src/reinmann/agents/hypothesis_generator/agent.py — Hipotez Üretici (Hypothesis Generator)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §2.4):
  - Araştırmacının bulgularını kesin matematiksel nesnelere dönüştürür.
  - Şüpheci Kapısı: Ürettiği her hipotezi önce Şüpheci'ye gönderir.
    ACCEPTED onayı almayan hiçbir hipotezi Matematikçi'ye aktarmaz!
  - Revizyon: REVISION_REQUIRED gelirse koşulları daraltır veya geri çeker.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

from ...bus.events import Event, EventType

logger = logging.getLogger("reinmann.agents.hypothesis_generator")


class HypothesisGenerator:
    """Matematiksel Hipotez ve Önerme Formülatörü."""

    def __init__(self) -> None:
        self.role_id = "R:HYPOTHESIS_GENERATOR"

    def formulate_hypothesis(
        self,
        raw_discovery: dict[str, Any],
        conditions: list[str] | None = None,
        justifications: list[str] | None = None,
    ) -> dict[str, Any]:
        """Araştırmacının bulgusunu matematiksel kesinlikte hipotez paketine çevirir."""
        hyp_id = f"HYP:{uuid.uuid4().hex[:8]}"
        statement = raw_discovery.get("statement", "")
        conds = conditions or raw_discovery.get("suggested_conditions", [])
        justs = justifications or raw_discovery.get("justifications", [])

        hypothesis = {
            "id": hyp_id,
            "statement": statement,
            "conditions": conds,
            "justifications": justs,
            "status": "PROPOSED",
            "source_discovery": raw_discovery.get("id", ""),
            "empirical_evidence": raw_discovery.get("empirical_data"),
        }
        return hypothesis

    def apply_revision(self, hypothesis: dict[str, Any], revision_feedback: dict[str, Any]) -> dict[str, Any]:
        """
        Şüpheci'den REVISION_REQUIRED geldiğinde koşulları daraltır.
        Örnek: n >= 1 iddiasını n >= 3 olarak kısıtlar.
        """
        issues = revision_feedback.get("audit_issues", [])
        revised = dict(hypothesis)
        revised_conditions = list(hypothesis.get("conditions", []))

        # Basit daraltma kuralı
        if not revised_conditions:
            revised_conditions.append("n >= 3 (Sınır koşulu Şüpheci talebiyle daraltıldı)")
        else:
            revised_conditions.append("Dejenerik durumlar hariç tutuldu")

        revised["conditions"] = revised_conditions
        revised["status"] = "REVISED"
        revised["revision_notes"] = f"Şüpheci geri bildirimine göre revize edildi: {issues}"
        return revised

    def promote_to_mathematician(self, hypothesis: dict[str, Any], skeptic_verdict: str) -> Event:
        """
        Şüpheci Kapısı: Sadece ACCEPTED onayı almış hipotezler Matematikçi'ye aktarılır.
        """
        if skeptic_verdict != "ACCEPTED":
            raise PermissionError(
                f"Şüpheci onayı ('ACCEPTED') olmayan hipotez Matematikçi'ye iletilemez! "
                f"Mevcut karar: {skeptic_verdict}"
            )

        return Event(
            event_type=EventType.CLAIM_POSTED,
            emitter=self.role_id,
            payload={
                "id": hypothesis["id"],
                "statement": hypothesis["statement"],
                "kind": "CLAIM",
                "status": "ACCEPTED",
                "conditions": hypothesis.get("conditions", []),
                "justifications": hypothesis.get("justifications", []),
                "ready_for_mathematician": True,
            },
        )
