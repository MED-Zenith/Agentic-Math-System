"""
src/reinmann/agents/mathematician/agent.py — Matematikçi (Mathematician / Theoretical Core)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §2.6 & spec/roles.json):
  - Sistemin teorik çekirdeği ve ispat inşacısıdır (R:MATHEMATICIAN).
  - İspat Ağacı Kurgulama: Büyük problemleri alt problemlere ve bağımlı lemmalara böler (T -> L1, L2, L3).
  - Formal Geliştirme: Tanımlar, tümevarım, çelişki, değişken dönüşümü vb.
  - Deneyselci İletişimi: Sınır şartları için Deneyselci'ye özel hesaplama görevi verir.
  - Karşıtçı ile Çekişme: Tamamladığı ispat taslaklarını (PROOF V1) doğrudan Karşıtçı'nın saldırısına açar.
  - Zorunlu Ayrım: Çıktılarında KANITLANAN, KANITLANMAYAN ve ARAŞTIRMA FİKRİ katmanlarını kesinlikle ayırır.
  - YASAK: E:KernelCheckPassed, E:CounterexampleCertified, E:ClaimAccepted (INV-01/02).
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

from ...bus.events import Event as BusEvent, EventType
from ...core.event import Event as CoreEvent
from ..base import Agent

logger = logging.getLogger("reinmann.agents.mathematician")


class Mathematician(Agent):
    """Teorik Çekirdek ve İspat İnşa Ajanı (R:MATHEMATICIAN)."""

    ROLE_ID = "R:MATHEMATICIAN"
    PROMPT_NAME = "mathematician"
    SCHEMA_NAME = "proof_attempt"
    OUTPUT_EVENTS = (
        "E:ProofStepPublished",
        "E:AssumptionDeclared",
        "E:ProofSuperseded",
        "E:ExperimentRequested",
    )
    ALLOWED_INPUTS = (
        "E:SkepticVerdictIssued",
        "E:DefectReported",
        "E:ExperimentCompleted",
        "E:VerdictIssued",
    )
    AGENT_KIND = "llm"

    def __init__(
        self,
        agent_id: str = "A-0001",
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

    def propose_claim(
        self,
        proposed_claim: str | dict[str, Any],
        gate: Any = None,
    ) -> dict[str, Any]:
        """Özellik 1.4: Öneri-öncesi zorunlu bellek kapısı denetimiyle yeni iddia önerir."""
        from ...memory.institutional_memory import PreProposalGateError
        active_gate = gate if gate is not None else self._pre_proposal_gate
        if active_gate is None:
            raise PreProposalGateError(
                "INV-01: Öneri-öncesi bellek kapısı (PreProposalGate) olmadan yeni iddia önerilemez."
            )
        res = active_gate.check(proposed_claim)
        if res.action != "PROCEED":
            raise PreProposalGateError(
                f"PreProposalGate engelledi: action={res.action}, reason={res.reason}"
            )
        stmt = proposed_claim if isinstance(proposed_claim, str) else str(proposed_claim.get("statement") or proposed_claim.get("claim") or "")
        return {
            "id": f"CLM:{uuid.uuid4().hex[:8]}",
            "statement": stmt,
            "gate_action": res.action,
            "role": self.ROLE_ID,
        }

    # ------------------------------------------------------------ gorev insasi
    @staticmethod
    def build_task(
        claim: str,
        accepted: list[str] | None = None,
        failures: list[str] | None = None,
        assumptions: list[str] | None = None,
    ) -> str:
        """Dogal dil iddiayi kanitlama gorevi (INGILIZCE, INV-32)."""
        lines = [
            "Construct a rigorous, step-by-step proof attempt for the target claim.",
            "",
            f"TARGET CLAIM: {claim}",
        ]
        if assumptions:
            lines.append("\nDECLARED ASSUMPTIONS:")
            for a in assumptions:
                lines.append(f"  - {a}")
        if accepted:
            lines.append("\nESTABLISHED FACTS / LEMMAS:")
            for fact in accepted:
                lines.append(f"  - {fact}")
        if failures:
            lines.append("\nPREVIOUS REJECTED ATTEMPTS (DO NOT REPEAT):")
            for f in failures:
                lines.append(f"  - {f}")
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
        """proof_attempt JSON ciktisini anayasal olay zarflarina cevirir.

        KURAL (tools/fold_integration.py):
          - Varsayimlar ana dugumde (`base`) artan surumlerle (`start_version`..)
            `E:AssumptionDeclared` olarak yayinlanir.
          - Her adim kendi alt-dugumunde (`{base}#S{n}`) surum 1'den baslayarak
            `E:ProofStepPublished` olarak yayinlanir.
        """
        base = node_id or str(data.get("target_id") or "N-0001")
        corr = correlation_id or base
        events: list[CoreEvent] = []
        v = start_version

        raw_assumptions = list(data.get("assumptions") or [])
        if not raw_assumptions:
            raw_assumptions = ["Standard domain assumptions for the stated variables"]

        first_event_id: str | None = None
        for idx, asmp in enumerate(raw_assumptions, 1):
            ev_asmp = self._make_event(
                "E:AssumptionDeclared",
                base,
                payload={
                    "index": idx,
                    "assumption": str(asmp),
                    "claim": str(data.get("claim", "")),
                },
                version=v,
                causation_id=first_event_id,
                correlation_id=corr,
            )
            if first_event_id is None:
                first_event_id = ev_asmp.event_id
            events.append(ev_asmp)
            v += 1

        step_versions: dict[str, int] = {}
        for idx, st in enumerate(data.get("steps") or [], 1):
            step_num = st.get("n", idx)
            step_agg = f"{base}#S{step_num}"
            sv = step_versions.get(step_agg, 0) + 1
            step_versions[step_agg] = sv
            ev_step = self._make_event(
                "E:ProofStepPublished",
                step_agg,
                payload={
                    "step_id": step_agg,
                    "n": step_num,
                    # Semada alan adi `text`; eski `statement` geri uyum icin.
                    "statement": str(st.get("text") or st.get("statement") or ""),
                    "justification": str(st.get("justification", "")),
                    "claimed_status": str(st.get("status", "UNPROVED")),
                    "claim": str(data.get("claim", "")),
                },
                version=sv,
                causation_id=first_event_id,
                correlation_id=corr,
            )
            events.append(ev_step)

        return events

    # --------------------------------------------------- alan metotlari (BusEvent)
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
    ) -> BusEvent:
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

        return BusEvent(
            event_type=EventType.CLAIM_POSTED,
            emitter=self.role_id,
            payload=payload,
        )

    def request_experiment(self, expression: str, lower: int = 1, upper: int = 100) -> BusEvent:
        """Sınır şartlarından emin olamadığında Deneyselci'ye hesaplama görevi verir."""
        return BusEvent(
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
    ) -> BusEvent:
        """
        Faz 1 boru hattı: Deneyselci'den [lower, upper] t-aralığında sertifikalı kök
        sayımı (argüman prensibi şerit envanteri) + kritik doğru işaret taraması ister.
        Sayıyı taslakta varsaymaz; yalnızca sertifikalı kâhin üretir ve hash'lenir.
        """
        return BusEvent(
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

    def request_circuit_complexity_inventory(
        self,
        func_spec: str = "PARITY",
        n_vars: int = 4,
    ) -> BusEvent:
        """
        P vs NP boru hatti: Deneyselci'den Boolean fonksiyonun sertifikali Fourier spektrumu,
        derece (R/F2/F3), duyarlilik ve Karchmer-Wigderson derinlik analizini ister.
        """
        return BusEvent(
            event_type=EventType.EXPERIMENT_REQUESTED,
            emitter=self.role_id,
            payload={
                "caller": self.role_id,
                "task_type": "certified_circuit_analysis",
                "expression": f"circuit_analysis(func={func_spec}, n={n_vars})",
                "params": {"func_spec": func_spec, "n_vars": n_vars},
            },
        )

    def request_sat_resolution_audit(
        self,
        instance_spec: str = "PHP_2_3",
        n_vars: int = 0,
    ) -> BusEvent:
        """
        P vs NP ispat karmasikligi boru hatti: Deneyselci'den CNF / PHP uzerinde
        sertifikali SAT veya yapilandirici Resolution curutmesi ister.
        """
        return BusEvent(
            event_type=EventType.EXPERIMENT_REQUESTED,
            emitter=self.role_id,
            payload={
                "caller": self.role_id,
                "task_type": "certified_sat_resolution",
                "expression": f"sat_resolution(instance={instance_spec})",
                "params": {"instance": instance_spec, "n_vars": n_vars},
            },
        )
