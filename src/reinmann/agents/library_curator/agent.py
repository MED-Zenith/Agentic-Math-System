"""library_curator/agent.py — R:LIBRARY_CURATOR (Knowledge & Training Curator).

Anayasal konum (spec/roles.json & spec/permissions.json):
  Girdi  : E:ClaimAccepted, E:KernelCheckPassed, E:CounterexampleCertified, E:DefectReported
  Cikti  : E:LemmaIndexed, E:TechniqueExtracted, E:FailurePatternRecorded,
           E:TrainingPairQueued, E:TrainingPairRejected
  YASAK  : E:KernelCheckPassed, E:CounterexampleCertified, E:ClaimAccepted
"""
from __future__ import annotations

from typing import Any

from ...core.event import Event
from ..base import Agent


class LibraryCurator(Agent):
    """Bilgi Kütüphanesi ve Eğitim Verisi Küratörü (R:LIBRARY_CURATOR)."""

    ROLE_ID = "R:LIBRARY_CURATOR"
    PROMPT_NAME = "library_curator"
    SCHEMA_NAME = "failure_pattern"
    OUTPUT_EVENTS = (
        "E:LemmaIndexed",
        "E:TechniqueExtracted",
        "E:FailurePatternRecorded",
        "E:TrainingPairQueued",
        "E:TrainingPairRejected",
    )
    ALLOWED_INPUTS = (
        "E:ClaimAccepted",
        "E:KernelCheckPassed",
        "E:CounterexampleCertified",
        "E:DefectReported",
    )
    AGENT_KIND = "llm"

    def __init__(self, agent_id: str = "LC-0001", seed: int = 41,
                 toolchain: str = "v1.0.0", model=None, model_family: str = "",
                 memory_store: Any = None) -> None:
        super().__init__(agent_id=agent_id, seed=seed, toolchain=toolchain,
                         model=model, model_family=model_family)
        self.role_id = self.ROLE_ID
        self._memory_store = memory_store

    def consolidate_memory(self, batch_size: int = 100, memory_store: Any = None) -> dict[str, Any]:
        """Özellik 1.7: Ham MEM-NEG girişlerini hata örüntülerine sıkıştırır ve düşük-değerli MEM-COST kayıtlarını arşivler."""
        from ...memory.institutional_memory import MemoryConsolidation
        store = memory_store or self._memory_store
        consolidator = MemoryConsolidation(memory=store) if store is not None else MemoryConsolidation()
        return consolidator.consolidate(batch_size=batch_size)

    @staticmethod
    def build_task(failures: list[str] | None = None,
                   established_results: list[str] | None = None) -> str:
        """Basarisizlik kayitlarindan ve kanitlanmis sonuclardan kurasyon gorevi uretir (INV-32)."""
        lines = [
            "Analyze the following research graph records to extract reusable failure patterns, "
            "reusable lemmas, and verified training pairs.",
            "",
            "FAILURE RECORDS:",
        ]
        for f in (failures or ["(none)"]):
            lines.append(f"  - {f}")
        lines.append("\nESTABLISHED RESULTS:")
        for r in (established_results or ["(none)"]):
            lines.append(f"  - {r}")
        lines.append("\nOutput the JSON object now.")
        return "\n".join(lines)

    def to_events(self, data: dict[str, Any], node_id: str = "",
                  correlation_id: str = "", start_version: int = 1
                  ) -> list[Event]:
        """failure_pattern semasini anayasal olaylara cevirir."""
        base = node_id or "PAT-0001"
        corr = correlation_id or base
        events: list[Event] = []
        v = start_version

        pattern = str(data.get("pattern", "")).strip()
        instances = [str(x) for x in (data.get("instances") or [])]
        prevention = data.get("prevention_check") or []
        if isinstance(prevention, str):
            prevention = [prevention]

        e_pat = self._make_event(
            "E:FailurePatternRecorded",
            base,
            payload={
                "pattern": pattern,
                "instances": instances,
                "count": int(data.get("count", len(instances))),
                "detector": str(data.get("detector", "")),
                "prevention_check": list(prevention),
            },
            version=v,
            causation_id=None,
            correlation_id=corr,
        )
        events.append(e_pat)
        v += 1

        technique = str(data.get("technique", "")).strip()
        if technique:
            events.append(self._make_event(
                "E:TechniqueExtracted",
                base,
                payload={"technique": technique, "source_pattern": base},
                version=v,
                causation_id=e_pat.event_id,
                correlation_id=corr,
            ))
            v += 1

        for idx, lem in enumerate(data.get("reusable_lemmas") or [], 1):
            events.append(self._make_event(
                "E:LemmaIndexed",
                f"{base}#L{idx}",
                payload={
                    "statement": str(lem.get("statement", "")),
                    "proof_id": str(lem.get("proof_id", "")),
                    "applies_to": [str(a) for a in (lem.get("applies_to") or [])],
                },
                version=1,
                causation_id=e_pat.event_id,
                correlation_id=corr,
            ))

        for idx, tp in enumerate(data.get("training_pairs_eligible") or [], 1):
            ev_kind = str(tp.get("evidence", "")).strip()
            verified = bool(tp.get("verified", False)) and ev_kind in ("kernel_checked", "human_verified")
            if verified:
                events.append(self._make_event(
                    "E:TrainingPairQueued",
                    f"{base}#TP{idx}",
                    payload=dict(tp),
                    version=1,
                    causation_id=e_pat.event_id,
                    correlation_id=corr,
                ))
            else:
                events.append(self._make_event(
                    "E:TrainingPairRejected",
                    f"{base}#TPR{idx}",
                    payload={
                        "question": str(tp.get("question", "")),
                        "reason": f"Unverified evidence ({ev_kind!r})",
                    },
                    version=1,
                    causation_id=e_pat.event_id,
                    correlation_id=corr,
                ))

        for idx, rtp in enumerate(data.get("rejected_training_pairs") or [], 1):
            events.append(self._make_event(
                "E:TrainingPairRejected",
                f"{base}#REJ{idx}",
                payload={
                    "question": str(rtp.get("question", "")),
                    "reason": str(rtp.get("reason", "")),
                },
                version=1,
                causation_id=e_pat.event_id,
                correlation_id=corr,
            ))

        return events
