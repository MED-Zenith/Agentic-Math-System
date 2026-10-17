"""
src/reinmann/agents/researcher/agent.py — Araştırmacı (Researcher)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §2.3 & spec/roles.json):
  - Keşif motorudur; ham matematiksel malzeme toplar ve geliştirir (R:RESEARCHER).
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

from ...bus.events import Event as BusEvent, EventType
from ...core.event import Event as CoreEvent
from ..base import Agent

logger = logging.getLogger("reinmann.agents.researcher")


class Researcher(Agent):
    """Literatür, Örüntü ve Başarısızlık Madenciliği Ajanı (R:RESEARCHER)."""

    ROLE_ID = "R:RESEARCHER"
    PROMPT_NAME = "researcher"
    SCHEMA_NAME = "research_report"
    OUTPUT_EVENTS = (
        "E:LeadDiscovered",
        "E:FailurePatternRecorded",
        "E:ProgressSummarized",
    )
    ALLOWED_INPUTS = (
        "E:TaskAllocated",
        "E:ProofStepPublished",
        "E:DefectReported",
        "E:ExperimentCompleted",
        "E:VerifierAuditCompleted",
    )
    AGENT_KIND = "llm"

    def __init__(
        self,
        agent_id: str = "RES-0001",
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
        topic: str,
        sources: list[str] | None = None,
        known_failures: list[str] | None = None,
    ) -> str:
        """Literatur ve graf madenciligi gorevi uretir (INGILIZCE, INV-32)."""
        lines = [
            "Survey the following mathematical topic and existing graph records to "
            "extract actionable research leads, assumptions, and failure patterns.",
            "",
            f"TOPIC: {topic}",
        ]
        if sources:
            lines.append("\nAVAILABLE SOURCES / THEOREMS:")
            for s in sources:
                lines.append(f"  - {s}")
        if known_failures:
            lines.append("\nKNOWN FAILURES:")
            for f in known_failures:
                lines.append(f"  - {f}")
        lines.append("\nOutput the JSON object now.")
        return "\n".join(lines)

    def to_events(
        self,
        data: dict[str, Any],
        node_id: str = "",
        correlation_id: str = "",
        start_version: int = 1,
    ) -> list[CoreEvent]:
        """research_report JSON ciktisini anayasal olay zarflarina cevirir."""
        base = node_id or "LEAD-0001"
        corr = correlation_id or base
        events: list[CoreEvent] = []
        v = start_version

        ev_lead = self._make_event(
            "E:LeadDiscovered",
            base,
            payload={
                "finding": str(data.get("finding", "")),
                "basis": str(data.get("basis", "")),
                "sources": [str(x) for x in (data.get("sources") or [])],
                "related_to": [str(x) for x in (data.get("related_to") or [])],
                "new_direction": str(data.get("new_direction", "")),
                "assumptions": [str(x) for x in (data.get("assumptions") or [])],
                "uncertainties": [str(x) for x in (data.get("uncertainties") or [])],
                "experiment_suggestion": str(data.get("experiment_suggestion", "")),
            },
            version=v,
            causation_id=None,
            correlation_id=corr,
        )
        events.append(ev_lead)
        v += 1

        known_failures = [str(x) for x in (data.get("known_failures") or [])]
        if known_failures:
            events.append(
                self._make_event(
                    "E:FailurePatternRecorded",
                    base,
                    payload={"known_failures": known_failures},
                    version=v,
                    causation_id=ev_lead.event_id,
                    correlation_id=corr,
                )
            )
            v += 1

        progress = data.get("progress")
        if isinstance(progress, dict) and progress:
            events.append(
                self._make_event(
                    "E:ProgressSummarized",
                    base,
                    payload=dict(progress),
                    version=v,
                    causation_id=ev_lead.event_id,
                    correlation_id=corr,
                )
            )

        return events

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

    # Özellik 2.7: Literatürdeki standart tanım kayıtları (genişletilebilir sözlük)
    STANDARD_DEFINITIONS: dict[str, dict[str, Any]] = {
        "jensenPoly": {
            "source": "Griffin-Ono-Rolen-Zagier (2019), Jensen polynomials J^{d,n}",
            "required_tokens": ["Finset.range (d + 1)", "Nat.choose d j"],
            "forbidden_tokens": ["Finset.range d)"],
            "degree_bound": None,
        },
        "turanInequality": {
            "source": "Polya (1927) & Csordas-Norfolk-Varga (1986), Second Turan inequality",
            "required_tokens": ["gamma (n + 1)", "gamma n", "gamma (n + 2)"],
            "forbidden_tokens": [],
            "degree_bound": 2,
        },
        "robinInequality": {
            "source": "Robin (1984), Equivalence of RH to sigma(n) < e^gamma n log log n for n >= 5041",
            "required_tokens": ["5041", "log (Real.log"],
            "forbidden_tokens": ["n >= 1"],
            "degree_bound": None,
        },
        "lagariasInequality": {
            "source": "Lagarias (2002), An Elementary Problem Equivalent to the Riemann Hypothesis",
            "required_tokens": ["harmonic", "exp"],
            "forbidden_tokens": [],
            "degree_bound": None,
        },
        "hardyZ": {
            "source": "Hardy (1914), Hardy Z-function on the critical line",
            "required_tokens": ["1 / 2"],
            "forbidden_tokens": [],
            "degree_bound": None,
        },
        "deBruijnNewmanLambda": {
            "source": "de Bruijn (1950), Newman (1976), Rodgers-Tao (2020), Polymath15",
            "required_tokens": ["Lambda"],
            "forbidden_tokens": [],
            "degree_bound": None,
        },
    }

    @classmethod
    def register_standard_definition(cls, name: str, spec: dict[str, Any]) -> None:
        """Literatür kataloğuna yeni bir standart tanım şablonu ekler."""
        cls.STANDARD_DEFINITIONS[name.split(".")[-1]] = dict(spec)

    def find_standard_definition(self, name: str) -> dict[str, Any] | None:
        """Özellik 2.7: Yeni tanımın literatürdeki standart karşılığını döner (yoksa None)."""
        if not name:
            return None
        return self.STANDARD_DEFINITIONS.get(name.split(".")[-1])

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

    def emit_to_hypothesis_generator(self, discovery: dict[str, Any]) -> BusEvent:
        """İletişim Sınırı: Çıktı doğrudan Matematikçiye gidemez, Hipotez Üreticiye gider."""
        return BusEvent(
            event_type=EventType.TASK_CREATED,
            emitter=self.role_id,
            payload={
                "target_role": "R:HYPOTHESIS_GENERATOR",
                "action": "formulate",
                "discovery": discovery,
            },
        )
