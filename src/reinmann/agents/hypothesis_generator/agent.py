"""
src/reinmann/agents/hypothesis_generator/agent.py — Hipotez Üretici (Hypothesis Generator)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §2.4 & spec/roles.json):
  - Araştırmacının bulgularını kesin matematiksel nesnelere dönüştürür (R:HYPOTHESIS_GENERATOR).
  - Şüpheci Kapısı: Ürettiği her hipotezi önce Şüpheci'ye gönderir.
    ACCEPTED onayı almayan hiçbir hipotezi Matematikçi'ye aktarmaz!
  - Revizyon: REVISION_REQUIRED gelirse koşulları daraltır veya geri çeker.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

from ...bus.events import Event as BusEvent, EventType
from ...core.event import Event as CoreEvent
from ..base import Agent

logger = logging.getLogger("reinmann.agents.hypothesis_generator")


class HypothesisGenerator(Agent):
    """Matematiksel Hipotez ve Önerme Formülatörü (R:HYPOTHESIS_GENERATOR)."""

    ROLE_ID = "R:HYPOTHESIS_GENERATOR"
    PROMPT_NAME = "hypothesis_generator"
    SCHEMA_NAME = "hypothesis"
    OUTPUT_EVENTS = (
        "E:HypothesisProposed",
        "E:HypothesisRevised",
        "E:HypothesisWithdrawn",
    )
    ALLOWED_INPUTS = (
        "E:LeadDiscovered",
        "E:SkepticVerdictIssued",
        "E:ExperimentCompleted",
    )
    AGENT_KIND = "llm"

    def __init__(
        self,
        agent_id: str = "HG-0001",
        seed: int = 41,
        toolchain: str = "v1.0.0",
        model: Any = None,
        model_family: str = "",
        pre_proposal_gate: Any = None,
    ) -> None:
        super().__init__(
            agent_id=agent_id,
            seed=seed,
            toolchain=toolchain,
            model=model,
            model_family=model_family,
        )
        self.role_id = self.ROLE_ID
        self._pre_proposal_gate = pre_proposal_gate

    @staticmethod
    def build_task(
        lead_summary: str,
        derived_from: list[str] | None = None,
        skeptic_feedback: str | None = None,
    ) -> str:
        """Ham arastirma ipucundan hipotez uretme gorevi (INGILIZCE, INV-32)."""
        lines = [
            "Formulate a mathematically precise, testable hypothesis with explicit "
            "domain conditions and assumptions from the following research lead.",
            "",
            f"RESEARCH LEAD: {lead_summary}",
        ]
        if derived_from:
            lines.append("\nDERIVED FROM:")
            for d in derived_from:
                lines.append(f"  - {d}")
        if skeptic_feedback:
            lines.append("\nSKEPTIC REVISION FEEDBACK:")
            lines.append(f"  {skeptic_feedback}")
        lines.append("\nOutput the JSON object now.")
        return "\n".join(lines)

    def to_events(
        self,
        data: dict[str, Any],
        node_id: str = "",
        correlation_id: str = "",
        start_version: int = 1,
    ) -> list[CoreEvent]:
        """hypothesis JSON ciktisini anayasal olay zarflarina cevirir."""
        base = node_id or "HYP-0001"
        corr = correlation_id or base
        status = str(data.get("status", "PENDING_SKEPTIC"))
        if status == "WITHDRAWN":
            etype = "E:HypothesisWithdrawn"
        elif status == "REVISION_REQUIRED" and start_version > 1:
            etype = "E:HypothesisRevised"
        else:
            etype = "E:HypothesisProposed"

        payload = {
            "claim": str(data.get("claim", "")),
            "conditions": [str(x) for x in (data.get("conditions") or [])],
            "assumptions": [str(x) for x in (data.get("assumptions") or [])],
            "derived_from": [str(x) for x in (data.get("derived_from") or [])],
            "possible_approach": [str(x) for x in (data.get("possible_approach") or [])],
            "uncertainties": [str(x) for x in (data.get("uncertainties") or [])],
            "testable_prediction": str(data.get("testable_prediction", "")),
            "status": status,
        }
        return [
            self._make_event(
                etype,
                base,
                payload=payload,
                version=start_version,
                causation_id=None,
                correlation_id=corr,
            )
        ]

    def formulate_hypothesis(
        self,
        raw_discovery: dict[str, Any],
        conditions: list[str] | None = None,
        justifications: list[str] | None = None,
        *,
        gate: Any = None,
        require_gate: bool = False,
    ) -> dict[str, Any]:
        """Araştırmacının bulgusunu matematiksel kesinlikte hipotez paketine çevirir."""
        from ...memory.institutional_memory import PreProposalGateError
        statement = raw_discovery.get("statement", "")
        active_gate = gate if gate is not None else self._pre_proposal_gate
        if require_gate and active_gate is None:
            raise PreProposalGateError(
                "INV-01: Öneri-öncesi bellek kapısı (PreProposalGate) olmadan hipotez üretilemez."
            )
        if active_gate is not None:
            gate_res = active_gate.check(statement)
            if gate_res.action != "PROCEED":
                raise PreProposalGateError(
                    f"PreProposalGate engelledi: action={gate_res.action}, reason={gate_res.reason}"
                )

        hyp_id = f"HYP:{uuid.uuid4().hex[:8]}"
        conds = conditions if conditions is not None else raw_discovery.get("suggested_conditions", [])
        justs = justifications if justifications is not None else raw_discovery.get("justifications", [])

        hypothesis = {
            "id": hyp_id,
            "statement": statement,
            "conditions": list(conds),
            "justifications": list(justs),
            "status": "PROPOSED",
            "source_discovery": raw_discovery.get("id", ""),
            "empirical_evidence": raw_discovery.get("empirical_data"),
        }
        return hypothesis

    def apply_revision(self, hypothesis: dict[str, Any], revision_feedback: dict[str, Any]) -> dict[str, Any]:
        """
        Şüpheci'den REVISION_REQUIRED geldiğinde geri bildirimdeki eksikleri analiz ederek
        koşulları somut biçimde daraltır ve varsa belirsiz ifadeleri temizler.
        """
        issues = revision_feedback.get("audit_issues", [])
        required_actions = revision_feedback.get("required_actions", [])
        revised = dict(hypothesis)
        revised_conditions = list(hypothesis.get("conditions", []))

        explicit_conds = revision_feedback.get("missing_conditions", [])
        for cond in explicit_conds:
            if cond not in revised_conditions:
                revised_conditions.append(str(cond))

        if not revised_conditions:
            if any("n >= 1" in str(i) or "x in C" in str(i) for i in issues):
                revised_conditions.append("s in C, 0 < Re(s) < 1 (Kritik şerit tanım kümesi)")
            else:
                revised_conditions.append("n >= 3 (Sınır koşulu Şüpheci talebiyle daraltıldı)")
        elif not explicit_conds:
            revised_conditions.append("Dejenerik sınır durumları (s = 1 kutbu) hariç tutuldu")

        revised["conditions"] = revised_conditions
        revised["status"] = "REVISED"
        revised["revision_count"] = int(revised.get("revision_count", 0)) + 1
        revised["revision_notes"] = (
            f"Şüpheci geri bildirimine göre revize edildi ({len(issues)} bulgu, "
            f"{len(required_actions)} eylem): {issues}"
        )
        return revised

    def promote_to_mathematician(
        self,
        hypothesis: dict[str, Any],
        skeptic_verdict: str = "ACCEPTED",
    ) -> BusEvent:
        """
        Şüpheci Kapısı: Sadece ACCEPTED onayı almış hipotezler Matematikçi'ye aktarılır.
        """
        if skeptic_verdict != "ACCEPTED":
            raise PermissionError(
                f"Şüpheci onayı ('ACCEPTED') olmayan hipotez Matematikçi'ye iletilemez! "
                f"Mevcut karar: {skeptic_verdict}"
            )

        return BusEvent(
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
