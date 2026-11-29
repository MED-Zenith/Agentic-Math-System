"""
src/reinmann/agents/verifier/agent.py — Doğrulayıcı (Verifier / Preemptive & Terminal Auditor)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §2.9, §4, §5.3 & spec/roles.json):
  - Preemptive (Öncelikli) Hakem: Yalnızca ispat zinciri olgunlaştığında veya
    Orkestratör tetikleme skoru (S_trigger >= Theta_verify) aşıldığında devreye girer (R:VERIFIER).
  - Tüm zinciri baştan sona "nasıl çürütebilirim?" gözüyle tarar.
  - Doğrudan graf mutasyonu YAPMAZ (INV-04); yalnızca olay yayınlar.
  - Çıktıları:
    1. ROLLBACK_TRIGGERED: Kırılma noktasına geri sarma olayı üretir.
    2. PARTIAL_RESULT: Yan lemmaları kurtarır ve Raporlayıcı'ya gönderir.
    3. FULL_SOLUTION_CANDIDATE: YALNIZCA bu statüdeki adayları Lean 4 / Isabelle
       Formal Doğrulama Katmanına (FormalVerificationGate) yönlendirir!
"""
from __future__ import annotations

import logging
from typing import Any

from ...bus.events import Event as BusEvent, EventType
from ...core.event import Event as CoreEvent
from ...graph.research_graph import ResearchGraph
from ..base import Agent

logger = logging.getLogger("reinmann.agents.verifier")


class Verifier(Agent):
    """Preemptive ve Nihai Denetçi (Verifier) Ajanı (R:VERIFIER)."""

    ROLE_ID = "R:VERIFIER"
    PROMPT_NAME = "verifier"
    SCHEMA_NAME = "verifier_package"
    OUTPUT_EVENTS = (
        "E:VerdictIssued",
        "E:PartialResultPublished",
        "E:ExperimentRequested",
    )
    ALLOWED_INPUTS = (
        "E:VerifierTriggered",
        "E:ProofStepPublished",
        "E:AttackCoverageRecorded",
        "E:DefectReported",
        "E:ExperimentCompleted",
    )
    AGENT_KIND = "llm"

    def __init__(
        self,
        graph: ResearchGraph | None = None,
        *,
        agent_id: str = "VER-0001",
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
        self.graph = graph if graph is not None else ResearchGraph()

    @staticmethod
    def build_task(
        target_id: str,
        proof_chain: list[str] | None = None,
        attacks_summary: list[str] | None = None,
        claim: str = "",
        assumptions: list[str] | None = None,
    ) -> str:
        """Olgunlasmis ispat zincirini bastan sona denetleme gorevi (INGILIZCE, INV-32)."""
        lines = [
            "Perform a preemptive deep audit of the following proof chain and "
            "attack coverage ledger.",
            "",
            f"TARGET ID: {target_id}",
        ]
        if claim:
            lines.append(f"CLAIM UNDER AUDIT: {claim}")
        if assumptions:
            lines.append("\nDECLARED ASSUMPTIONS:")
            for a in assumptions:
                lines.append(f"  - {a}")
        if proof_chain:
            lines.append("\nPROOF CHAIN:")
            for idx, step in enumerate(proof_chain, 1):
                lines.append(f"  {idx}. {step}")
        if attacks_summary:
            lines.append("\nATTACKS PERFORMED:")
            for a in attacks_summary:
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
        """verifier_package JSON ciktisini anayasal olay zarflarina cevirir."""
        base = node_id or str(data.get("target_id") or "N-0001")
        corr = correlation_id or base
        verdict = str(data.get("verdict", "UNRESOLVED")).strip().upper()
        surviving = list(data.get("surviving_claims") or [])
        refuted = list(data.get("refuted_claims") or [])
        verdict_original = verdict
        verdict_adjustment = ""

        # Deterministik kapi: model FULL_SOLUTION_CANDIDATE dese bile,
        # hedef iddia refuted_claims icindeyse verdict REFUTED olmalidir.
        # Kernel kaniti olmayan "surviving" iddialar tam cozum sayilamaz.
        if verdict == "FULL_SOLUTION_CANDIDATE":
            target_refuted = any(
                isinstance(c, dict) and str(c.get("id", "")) == base
                for c in refuted
            )
            lacks_kernel = any(
                not isinstance(c, dict)
                or str(c.get("status", "")) != "kernel_checked"
                for c in surviving
            )
            if target_refuted:
                verdict = "REFUTED"
                verdict_adjustment = "target claim appears in refuted_claims"
            elif not surviving:
                verdict = "UNRESOLVED"
                verdict_adjustment = "no surviving claims"
            elif lacks_kernel:
                verdict = "PARTIAL_RESULT"
                verdict_adjustment = "surviving claim lacks kernel evidence"

        events: list[CoreEvent] = []
        v = start_version

        # Sozlesme karsiligi: E:VerifierAuditCompleted -> E:VerdictIssued.
        # Paketleme olaylari ayri tur degil, ayni verdict'in tasiyicisidir;
        # bu yuzden yalnizca PARTIAL_RESULT icin E:PartialResultPublished yazilir.
        ev_audit = self._make_event(
            "E:VerdictIssued",
            base,
            payload={
                "target_id": base,
                "verdict": verdict,
                "verdict_original": verdict_original,
                "verdict_adjustment": verdict_adjustment,
                "coverage_ledger": dict(data.get("coverage_ledger") or {}),
                "surviving_claims": surviving,
                "refuted_claims": refuted,
                "critical_assumptions": [str(x) for x in (data.get("critical_assumptions") or [])],
            },
            version=v,
            causation_id=None,
            correlation_id=corr,
        )
        events.append(ev_audit)
        v += 1

        if verdict == "PARTIAL_RESULT":
            events.append(
                self._make_event(
                    "E:PartialResultPublished",
                    base,
                    payload={"target_id": base,
                             "new_lemmas": [str(x) for x in (data.get("new_lemmas") or [])]},
                    version=v,
                    causation_id=ev_audit.event_id,
                    correlation_id=corr,
                )
            )

        return events

    # --------------------------------------------------- alan metotlari (BusEvent)
    def run_deep_audit(
        self,
        target_proof_chain: list[str],
        discovered_flaw_at: str | None = None,
        rollback_target: str | None = None,
        partial_lemma: dict[str, Any] | None = None,
        formal_lean_code: str | None = None,
    ) -> BusEvent:
        """
        Preemptive derin denetimi yürütür.
        INV-04 UYUMU: Ajan doğrudan graf düğümlerini değiştirmez; durumu değiştirecek
        olayı (ROLLBACK_TRIGGERED / PARTIAL_RESULT / FULL_SOLUTION_CANDIDATE) yayınlar.
        """
        # 1. Hata bulunduysa -> Geri Sarma (Rollback)
        if discovered_flaw_at and rollback_target:
            pruned_nodes = [n for n in target_proof_chain if n != rollback_target]
            logger.warning(
                "Doğrulayıcı derin denetimde kırılma buldu (%s)! %s düğümüne geri sarma öneriliyor.",
                discovered_flaw_at,
                rollback_target,
            )
            return BusEvent(
                event_type=EventType.ROLLBACK_TRIGGERED,
                emitter=self.role_id,
                payload={
                    "flaw_node": discovered_flaw_at,
                    "rollback_to": rollback_target,
                    "pruned_nodes": pruned_nodes,
                    "reason": f"{discovered_flaw_at} adımında derin yapısal tutarsızlık tespit edildi.",
                },
            )

        # 2. Ana hedef çözülmedi ama değerli yan sonuç çıktı -> PARTIAL_RESULT
        if partial_lemma:
            logger.info("Doğrulayıcı kısmi sonuç (Partial Result) kurtardı: %s", partial_lemma.get("id"))
            return BusEvent(
                event_type=EventType.PARTIAL_RESULT,
                emitter=self.role_id,
                payload={
                    "lemma_id": partial_lemma.get("id"),
                    "statement": partial_lemma.get("statement"),
                    "proof_chain": target_proof_chain,
                    "forward_to": "R:REPORTER",
                },
            )

        # 3. Zincir tüm saldırılardan sağ çıktı -> FULL_SOLUTION_CANDIDATE (Lean 4 Kapısına!)
        logger.info(
            "Doğrulayıcı tam çözüm adayını onayladı (%d adım). Lean 4 Formal Katmanına gönderiliyor!",
            len(target_proof_chain),
        )
        return BusEvent(
            event_type=EventType.FULL_SOLUTION_CANDIDATE,
            emitter=self.role_id,
            payload={
                "proof_chain": target_proof_chain,
                "formal_code": formal_lean_code or "",
                "trigger_formal_gate": True,
                "ready_for_formal_verification": True,
            },
        )

    def audit_novel_definition(
        self,
        novel_def: Any,
        researcher: Any = None,
        experimentalist: Any = None,
    ) -> Any:
        """Özellik 2.7: NOVEL-2 tanımlarının literatür ve sayısal çapraz-kontrol sadakat denetimi."""
        from ...verify.novel_math import DefinitionalFidelityAudit
        auditor = DefinitionalFidelityAudit(researcher=researcher, experimentalist=experimentalist)
        return auditor.audit(novel_def)

    def check_novelty_budget(self, proof_attempt: Any) -> Any:
        """Özellik 2.8: Lemma başına yeni tanım ve Mathlib'siz derinlik bütçesi denetimi."""
        from ...verify.novel_math import NoveltyBudgetGuard
        guard = NoveltyBudgetGuard()
        return guard.check(proof_attempt)

