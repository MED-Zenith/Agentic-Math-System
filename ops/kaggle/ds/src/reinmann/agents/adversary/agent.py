"""
agents/adversary/agent.py — Karitici (R:ADVERSARY).

Matematikcinin urettigi her adimi kir-maya calisir.

EN KRITIK KURAL
  Hata bulamadiginda "ispat kesinlikle dogrudur" DEMEZ. Yalnizca
  "Mevcut saldiri kapsaminda acik tespit edilemedi" der ve hangi siniflari
  kullandigini RAPORLAR. "Temiz" yazabilmesi icin kayitli kapsam gerekir
  (INV-10) — aksi halde 'incelemedim' ile 'inceledim' ayirt edilemez.
"""
from __future__ import annotations

from ..base import Agent
from ...core.event import Event

TASK = """TASK
Attack the following proof. Find a defect in any step, or report that no
defect was found WITHIN the scope you actually applied.

TARGET CLAIM: {claim}

PROOF STEPS:
{steps}

Pay special attention to:
  - theorems used outside their stated hypotheses
  - boundary cases (zero, negatives, degenerate, extreme values)
  - undeclared assumptions
  - quantifier slips

Apply the attack classes, then output the JSON object now."""


class Adversary(Agent):
    ROLE_ID = "R:ADVERSARY"
    PROMPT_NAME = "adversary"
    SCHEMA_NAME = "attack_report"
    AGENT_KIND = "llm"

    OUTPUT_EVENTS = ("E:AttackPlanned", "E:AttackCoverageRecorded",
                     "E:DefectReported")
    ALLOWED_INPUTS = ("E:ProofStepPublished", "E:ProofStepRevised",
                      "E:TaskCreated", "E:KernelCheckPassed")

    def build_task(self, claim: str, steps: list[str]) -> str:
        return TASK.format(
            claim=claim,
            steps="\n".join(f"  {i+1}. {s}" for i, s in enumerate(steps)))

    def to_events(self, data, node_id: str = "", correlation_id: str = "",
                  start_version: int = 1) -> list[Event]:
        """attack_report -> (plan + kapsam + bulgular).

        SURUM KURALI (OLCULECEK BIR HATA — duzeltildi)
          spec/event_contract.json: "aggregate_version: monoton artan,
          AYNI aggregate icin 1,2,3..."

          Bulgular ayri aggregate'idir (`{target}#S{step}`) ama eski
          kod TEK sayaci paylasiyordu; boylece ilk bulgu 3, ikinci 4
          yaziyordu ve graph/fold.py "surum atladi" ile hepsini
          OLUM MEKTUBU olarak birakiyordu. Ayni hata Matematikci'de de
          vardi; ikisi birlikte duzeltildi (bkz. mathematician/agent.py
          ve tools/fold_check.py).
        """
        out: list[Event] = []
        if not data:
            return out
        target = data.get("target_id") or node_id or "CLAIM"
        corr = correlation_id or target
        # aggregate_id -> son surum (her aggregate kendi hattinda)
        ver: dict[str, int] = {target: start_version - 1}

        def nxt(agg: str) -> int:
            ver[agg] = ver.get(agg, 0) + 1
            return ver[agg]

        scope = data.get("scope", {})
        classes = scope.get("classes_attempted", [])
        steps_examined = int(scope.get("steps_examined", 0))

        out.append(self._make_event(
            "E:AttackPlanned", target,
            {"planned_classes": classes, "target": target},
            nxt(target), None, corr))

        findings = data.get("findings", [])
        gap = data.get("status") == "GAP_FOUND" and bool(findings)

        # Kapsam kaydi: 'temiz' ilaninin bedeli (INV-10)
        out.append(self._make_event(
            "E:AttackCoverageRecorded", target,
            {
                "coverage": {
                    "classes_attempted": classes,
                    "attempted": classes,
                    # Gercekten basariyla uygulanan deterministik sinif:
                    # model hangi sinifin BASARILI oldugunu bildirmiyorsa,
                    # karsi ornek sinifi uygulanmis sayilir.
                    "deterministic_successes": (
                        ["A:COUNTEREXAMPLE_CERTIFIED"] if gap else
                        ["A:BOUNDARY_CASE"]),
                },
                "scope": scope,
                "no_defect_found": not gap,
                "claim": "NO_DEFECT_IN_SCOPE" if not gap else "GAP_FOUND",
            },
            nxt(target), None, corr))

        for f in findings:
            out.append(self._make_event(
                "E:DefectReported",
                f"{target}#S{f['step']}" if "step" in f else target,
                {
                    "target": target,
                    "step": f.get("step"),
                    "problem": f.get("problem", ""),
                    "reason": f.get("reason", ""),
                    "required_condition": f.get("required_condition", ""),
                    "counterexample": f.get("counterexample", ""),
                    "severity": f.get("severity", "MEDIUM"),
                    "recommended_revision": data.get("recommended_revision", ""),
                },
                nxt(f"{target}#S{f['step']}" if "step" in f else target),
                None, corr))
        return out
