"""
src/reinmann/agents/skeptic/agent.py — Şüpheci (Skeptic / Epistemic Auditor)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §2.5):
  - Temel Soru: "Bu iddia, kaynak veya deney gerçekten söylendiği kadar sağlam mı?"
  - Örtük Varsayım Avı: "açıkça görülür", "kolayca çıkarılabilir" atlamalarını yakalar.
  - Kaynak Denetimi & Deneysel Veri Sınırı (ampirik veriyi ispat sanmayı engeller).
  - Durum Bildirimi: YANLIŞ, YETERSİZ DESTEKLENMİŞ, BELİRSİZ, ARAŞTIRILMAYA DEĞER, GÜÇLÜ ŞEKİLDE DESTEKLENMİŞ.
  - Kapı: ACCEPTED veya REVISION_REQUIRED üretir.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from ...bus.events import Event, EventType

logger = logging.getLogger("reinmann.agents.skeptic")

FORBIDDEN_HEURISTICS = [
    "açıkça görülür",
    "clearly",
    "obviously",
    "kolayca çıkarılabilir",
    "trivially follows",
    "genellikle",
    "as is well known",
]


class Skeptic:
    """Epistemik Kalite Kontrol ve Denetim Ajanı."""

    def __init__(self) -> None:
        self.role_id = "R:SKEPTIC"

    def audit_hypothesis(self, hypothesis: dict[str, Any]) -> Event:
        """
        Hipotez Üretici'den gelen hipotezi epistemik süzgeçten geçirir.
        Girdi:
          - id: str
          - statement: str
          - conditions: list[str]
          - justifications: list[str]
          - empirical_evidence: dict | None
        """
        statement = hypothesis.get("statement", "")
        conditions = hypothesis.get("conditions", [])
        justifications = hypothesis.get("justifications", [])
        empirical = hypothesis.get("empirical_evidence", {})

        issues: list[str] = []

        # 1. Örtük varsayım ve el çabukluğu kontrolü
        full_text = f"{statement} {' '.join(justifications)}"
        for phrase in FORBIDDEN_HEURISTICS:
            if re.search(rf"\b{re.escape(phrase)}\b", full_text, re.IGNORECASE):
                issues.append(f"Gerekçelendirilmemiş mantıksal atlama tespit edildi: '{phrase}'")

        # 2. Sınır koşulu ve değişken kapsamı denetimi
        if not conditions:
            issues.append("Koşulsuz iddia: Geçerlilik aralığı (ör. n >= 1, x in C) belirtilmemiş.")

        # 3. Deneysel sonuç genelleme yanılgısı denetimi
        if empirical and not justifications:
            issues.append(
                "Ampirik veri tek başına kanıt değildir! Deneyselcinin karşı örnek bulamaması "
                "teoremin doğruluğunu garanti etmez; teorik gerekçe zorunludur."
            )

        # Karar verme ve durum belirleme
        if issues:
            verdict = "REVISION_REQUIRED"
            status_tag = "YETERSİZ DESTEKLENMİŞ" if len(issues) == 1 else "BELİRSİZ"
            event_type = EventType.REVISION_REQUIRED
        else:
            verdict = "ACCEPTED"
            status_tag = "ARAŞTIRILMAYA DEĞER"
            event_type = EventType.ACCEPTED

        return Event(
            event_type=event_type,
            emitter=self.role_id,
            payload={
                "target_id": hypothesis.get("id"),
                "statement": statement,
                "status_tag": status_tag,
                "verdict": verdict,
                "audit_issues": issues,
                "required_actions": [f"Koşulları daraltın veya gerekçe ekleyin: {i}" for i in issues],
            },
        )
