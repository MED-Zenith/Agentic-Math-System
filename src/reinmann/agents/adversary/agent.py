"""
src/reinmann/agents/adversary/agent.py — Karşıtçı (Adversarial / Red Team)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §2.7 & spec/roles.json):
  - Kırılma Noktası Arama: İspatın sonucuna değil, her çıkarım adımına (A => B) ayrı saldırır.
  - Sınır Durum ve Karşı Örnek: Sınır değerler (0, negatifler, sonsuz, dejenerik durumlar).
  - Karşı örnek için Deneyselci'ye hedefli tarama görevi verir.
  - Açık Bildirimi (GAP_FOUND / E:DefectReported): Hatanın yerini, ihlal edilen koşulu ve karşı örneği bildirir.
  - Hata Bulunamama Prensibi: Hata bulamadığında "İspat doğrudur" demez;
    "Mevcut saldırı kapsamında açık tespit edilemedi" der (VERIFIED veremez).
"""
from __future__ import annotations

import logging
from typing import Any

from ...bus.events import Event as BusEvent, EventType
from ...core.event import Event as CoreEvent
from ...graph.fold import DETERMINISTIC
from ..base import Agent

logger = logging.getLogger("reinmann.agents.adversary")


class Adversary(Agent):
    """Aktif Saldırı ve Kırmızı Takım (Red Team) Ajanı (R:ADVERSARY)."""

    ROLE_ID = "R:ADVERSARY"
    PROMPT_NAME = "adversary"
    SCHEMA_NAME = "attack_report"
    OUTPUT_EVENTS = (
        "E:AttackPlanned",
        "E:AttackCoverageRecorded",
        "E:DefectReported",
        "E:ExperimentRequested",
    )
    ALLOWED_INPUTS = (
        "E:ProofStepPublished",
        "E:ExperimentCompleted",
    )
    AGENT_KIND = "llm"

    def __init__(
        self,
        agent_id: str = "A-0002",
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

    # ------------------------------------------------------------ gorev insasi
    @staticmethod
    def build_task(
        claim: str,
        steps: list[str] | None = None,
        target_id: str = "N-0001",
        assumptions: list[str] | None = None,
    ) -> str:
        """Verilen iddia ve adimlara saldiri gorevi (INGILIZCE, INV-32)."""
        lines = [
            "Attack the following proof attempt. Apply all six machine attack classes "
            "(A:SCOPE_MISMATCH, A:TYPE_MISMATCH, A:HYPOTHESIS_UNMET, A:DEFINITION_UNFOLD, "
            "A:LIBRARY_CONFLICT, A:ASSUMPTION_DEPENDENCY) and test boundary cases.",
            "",
            f"TARGET ID: {target_id}",
            f"TARGET CLAIM: {claim}",
        ]
        if assumptions:
            lines.append("\nDECLARED ASSUMPTIONS:")
            for a in assumptions:
                lines.append(f"  - {a}")
        lines.append("\nPROOF STEPS:")
        for i, s in enumerate(steps or ["(no steps provided)"], 1):
            lines.append(f"  {i}. {s}")
        lines.append("\nOutput the JSON object now.")
        return "\n".join(lines)

    # -------------------------------------------------------------- olay uretimi
    def to_events(
        self,
        data: dict[str, Any],
        node_id: str = "",
        correlation_id: str = "",
        start_version: int = 1,
    ) -> list[CoreEvent]:
        """attack_report JSON ciktisini anayasal olay zarflarina cevirir.

        KURAL (tools/fold_integration.py & tools/coverage_contract.py):
          - `base` dugumunde v=start_version ile `E:AttackPlanned`
          - Her bulgu icin `{base}#F{i}` alt-dugumunde v=1 ile `E:DefectReported`
          - `base` dugumunde v=start_version+1 ile `E:AttackCoverageRecorded`
          - Bulgu varsa `no_defect_found=False` yazilir (S:ATTACKED_CLEAN basilamaz).
        """
        base = node_id or str(data.get("target_id") or "N-0002")
        corr = correlation_id or base
        scope = dict(data.get("scope") or {})
        classes_attempted = [
            str(c) for c in (scope.get("classes_attempted") or scope.get("attempted") or [])
        ]
        steps_examined = int(scope.get("steps_examined", 0) or 0)
        raw_bc = scope.get("boundary_cases_tested", 0)
        boundary_cases = (
            len(raw_bc)
            if isinstance(raw_bc, (list, tuple, set))
            else int(raw_bc or 0)
        )

        findings = list(data.get("findings") or [])
        status = str(data.get("status") or ("GAP_FOUND" if findings else "NO_DEFECT_IN_SCOPE"))

        det_succ = [str(x) for x in (scope.get("deterministic_successes") or [])]
        if not det_succ:
            det_succ = [c for c in classes_attempted if c in DETERMINISTIC]
            if boundary_cases > 0 and "A:BOUNDARY_CASE" not in det_succ:
                det_succ.append("A:BOUNDARY_CASE")
            if (
                any(isinstance(f, dict) and f.get("counterexample") for f in findings)
                and "A:COUNTEREXAMPLE_CERTIFIED" not in det_succ
            ):
                det_succ.append("A:COUNTEREXAMPLE_CERTIFIED")
        coverage_ok = bool(classes_attempted) and bool(
            set(det_succ) & DETERMINISTIC)
        no_defect_found = (
            status == "NO_DEFECT_IN_SCOPE"
            and len(findings) == 0
            and coverage_ok
        )

        events: list[CoreEvent] = []
        v = start_version

        e_plan = self._make_event(
            "E:AttackPlanned",
            base,
            payload={
                "target_id": base,
                "planned_classes": classes_attempted,
            },
            version=v,
            causation_id=None,
            correlation_id=corr,
        )
        events.append(e_plan)
        v += 1

        for idx, f in enumerate(findings, 1):
            f_agg = f"{base}#F{idx}"
            f_payload = {"target_id": base, "step": f.get("step", idx), **dict(f)}
            events.append(
                self._make_event(
                    "E:DefectReported",
                    f_agg,
                    payload=f_payload,
                    version=1,
                    causation_id=e_plan.event_id,
                    correlation_id=corr,
                )
            )

        events.append(
            self._make_event(
                "E:AttackCoverageRecorded",
                base,
                payload={
                    "target_id": base,
                    "status": status,
                    "no_defect_found": no_defect_found,
                    "coverage": {
                        "classes_attempted": classes_attempted,
                        "attempted": classes_attempted,
                        "deterministic_successes": det_succ,
                        "steps_examined": steps_examined,
                        "boundary_cases_tested": boundary_cases,
                    },
                    "recommended_revision": str(data.get("recommended_revision", "")),
                },
                version=v,
                causation_id=e_plan.event_id,
                correlation_id=corr,
            )
        )
        return events

    # --------------------------------------------------- alan metotlari (BusEvent)
    def attack_inference_step(
        self,
        proof_payload: dict[str, Any],
        step_index: int = 0,
        tested_boundaries: list[str] | None = None,
        flaw_detected: dict[str, Any] | None = None,
    ) -> BusEvent:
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
            return BusEvent(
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
            return BusEvent(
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
    ) -> BusEvent:
        """Karşı örnek bulmak için Deneyselci'ye doğrudan hedefli tarama görevi verir."""
        params: dict[str, Any] = {"lower": lower, "upper": upper}
        if counterexample_target is not None:
            params["counterexample_target"] = counterexample_target

        return BusEvent(
            event_type=EventType.EXPERIMENT_REQUESTED,
            emitter=self.role_id,
            payload={
                "caller": self.role_id,
                "task_type": "counterexample_search",
                "expression": expression,
                "params": params,
            },
        )
