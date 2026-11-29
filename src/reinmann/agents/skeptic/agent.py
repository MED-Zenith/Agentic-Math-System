"""
src/reinmann/agents/skeptic/agent.py — Şüpheci (Skeptic / Epistemic Auditor)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §2.5 & spec/roles.json):
  - Temel Soru: "Bu iddia, kaynak veya deney gerçekten söylendiği kadar sağlam mı?" (R:SKEPTIC)
  - Örtük Varsayım Avı: "açıkça görülür", "kolayca çıkarılabilir" atlamalarını yakalar.
  - Kaynak Denetimi & Deneysel Veri Sınırı (ampirik veriyi ispat sanmayı engeller).
  - Durum Bildirimi: YANLIŞ, YETERSİZ DESTEKLENMİŞ, BELİRSİZ, ARAŞTIRILMAYA DEĞER, GÜÇLÜ ŞEKİLDE DESTEKLENMİŞ.
  - Kapı: ACCEPTED veya REVISION_REQUIRED üretir.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from ...bus.events import Event as BusEvent, EventType
from ...core.event import Event as CoreEvent
from ..base import Agent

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


class Skeptic(Agent):
    """Epistemik Kalite Kontrol ve Denetim Ajanı (R:SKEPTIC)."""

    ROLE_ID = "R:SKEPTIC"
    PROMPT_NAME = "skeptic"
    SCHEMA_NAME = "skeptic_review"
    OUTPUT_EVENTS = (
        "E:SkepticVerdictIssued",
        "E:ExperimentRequested",
        "E:SourceAccessRequested",
    )
    ALLOWED_INPUTS = (
        "E:HypothesisProposed",
        "E:HypothesisRevised",
        "E:ExperimentCompleted",
    )
    AGENT_KIND = "llm"

    def __init__(
        self,
        agent_id: str = "SK-0001",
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

    @staticmethod
    def build_task(
        target_id: str,
        claim: str,
        conditions: list[str] | None = None,
        assumptions: list[str] | None = None,
    ) -> str:
        """Aday hipotezi epistemik denetimden gecirme gorevi (INGILIZCE, INV-32)."""
        lines = [
            "Audit the following candidate hypothesis for missing assumptions, "
            "overgeneralization, source mismatch, or tautology.",
            "",
            f"TARGET ID: {target_id}",
            f"CLAIM: {claim}",
        ]
        if conditions:
            lines.append("\nCONDITIONS:")
            for c in conditions:
                lines.append(f"  - {c}")
        if assumptions:
            lines.append("\nASSUMPTIONS:")
            for a in assumptions:
                lines.append(f"  - {a}")
        lines.append("\nOutput the JSON object now.")
        return "\n".join(lines)

    def to_events(
        self,
        data: dict[str, Any],
        node_id: str = "",
        correlation_id: str = "",
        start_version: int = 1,
    ) -> list[CoreEvent]:
        """skeptic_review JSON ciktisini anayasal olay zarflarina cevirir."""
        base = node_id or str(data.get("target_id") or "HYP-0001")
        corr = correlation_id or base
        events: list[CoreEvent] = []
        v = start_version

        ev_verdict = self._make_event(
            "E:SkepticVerdictIssued",
            base,
            payload={
                "target_id": base,
                "status": str(data.get("status", "UNCERTAIN")),
                "supported_by": [str(x) for x in (data.get("supported_by") or [])],
                "problems": list(data.get("problems") or []),
                "next_action": str(data.get("next_action", "")),
            },
            version=v,
            causation_id=None,
            correlation_id=corr,
        )
        events.append(ev_verdict)
        v += 1

        src_chk = data.get("source_check")
        if isinstance(src_chk, dict) and src_chk.get("status") == "not_checked":
            events.append(
                self._make_event(
                    "E:SourceAccessRequested",
                    base,
                    payload={"target_id": base, "notes": str(src_chk.get("notes", ""))},
                    version=v,
                    causation_id=ev_verdict.event_id,
                    correlation_id=corr,
                )
            )

        return events

    def audit_hypothesis(self, hypothesis: dict[str, Any]) -> BusEvent:
        """
        Hipotez Üretici'den gelen hipotezi epistemik süzgeçten geçirir.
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

        return BusEvent(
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
