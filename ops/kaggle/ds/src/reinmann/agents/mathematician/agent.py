"""
agents/mathematician/agent.py — Matematikçi (R:MATHEMATICIAN).

Sistemin teorik cekirdegi. Ispat adimlari uretir.

EN KRITIK KURAL
  Matematikçi HICBIR COSULDA  "VERIFIED" veya S:KERNEL_CHECKED
  YAZAMAZ. En yuksek ulastigi durum S:FORMALIZED'dir (PROOF_CHECKER'in
  isidir). Bu, onceki taslakta 8. maddede yazan "L1 = VERIFIED"
  cumlesinin DUZELTILMIS halidir (GAP / CTR-01).
"""
from __future__ import annotations

from ..base import Agent
from ...core.event import Event

TASK_HEADER = """TASK
Propose the next proof step for the claim below.

CLAIM: {claim}

ACCEPTED SO FAR ({n} steps, all attacked-clean or unexamined):
{accepted}

KNOWN FAILURES in this line of attack (do not repeat these):
{failures}

OPEN ASSUMPTIONS still unresolved:
{assumptions}

Produce the next proof step, declaring every assumption it uses.
Output the JSON object now."""


class Mathematician(Agent):
    ROLE_ID = "R:MATHEMATICIAN"
    PROMPT_NAME = "mathematician"
    SCHEMA_NAME = "proof_attempt"
    AGENT_KIND = "llm"

    OUTPUT_EVENTS = (
        "E:ProofStepPublished",
        "E:ProofAttemptOpened",
        "E:AssumptionDeclared",
    )
    ALLOWED_INPUTS = (
        "E:DefectReported",         # Karitici'dan gelen aciklar
        "E:AttackCoverageRecorded", # kapsam genislemeleri
        "E:CounterexampleCertified",
        "E:TaskCreated",
        "E:SkepticVerdictIssued",
    )

    def build_task(self, claim: str, accepted: list[str] | None = None,
                   failures: list[str] | None = None,
                   assumptions: list[str] | None = None) -> str:
        accepted = accepted or []
        return TASK_HEADER.format(
            claim=claim,
            n=len(accepted),
            accepted="\n".join(f"  {i+1}. {s}" for i, s in enumerate(accepted))
                      or "  (none)",
            failures="\n".join(f"  - {f}" for f in (failures or []))
                     or "  (none)",
            assumptions="\n".join(f"  - {a}" for a in (assumptions or []))
                         or "  (none)")

    def to_events(self, data, node_id: str = "", correlation_id: str = "",
                  start_version: int = 1) -> list[Event]:
        """proof_attempt -> (varsayim olaylari + adim olaylari).

        DIKKAT: cikti TEK bir olay DEGIL, bir dizidir. Onemli olan:
          - varsayimlar AYRI olay olarak yayinlanir, cunku politika
            onlari bagimlilik olarak sayar (X:ASSUMES kenarinin kaynagi)
          - her adim AYRI aggregate'idir, cunku adim adim gecerli kilinir
            (rollback bir adima doner)

        SURUM KURALI (OLCULECEK BIR HATA — duzeltildi)
          spec/event_contract.json: "aggregate_version: monoton artan,
          AYNI aggregate icin 1,2,3..."

          Eski kod TEK bir `ver` sayacini tum aggregate'lar arasinda
          paylasiyordu:
              varsayim 1  -> agg=N-0001     ver=1   ✓
              varsayim 2  -> agg=N-0001     ver=2   ✓
              adim 1      -> agg=N-0001#S1  ver=3   ✗ OLUM MEKTUBU
              adim 2      -> agg=N-0001#S2  ver=4   ✗
              adim 3      -> agg=N-0001#S3  ver=5   ✗
          graph/fold.py her aggregate icin AYRI surum dizisi tutar ve
          atlama varsa olumu mektubu yazar:
              "surum atladi: 3"
          Sonuc: ajan 5 olay uretir, graph 0 dugum gosterir.
          Bu, "olay uretiyor ama graph={}" belirtisinin KOK NEDENI.

          Duzeltme: surum aggregate basina tutulur. Yeni aggregate
          kendi hattindan baslar.
        """
        out: list[Event] = []
        if not data:
            return out
        claim_id = node_id or f"CLAIM-{data.get('claim', '')[:12]}"
        corr = correlation_id or claim_id

        # aggregate_id -> son kullanilan surum
        ver: dict[str, int] = {claim_id: start_version - 1}

        def nxt(agg: str) -> int:
            ver[agg] = ver.get(agg, 0) + 1
            return ver[agg]

        for a in data.get("assumptions", []):
            out.append(self._make_event(
                "E:AssumptionDeclared", claim_id,
                {"assumption": a, "declared_by": self.ROLE_ID},
                nxt(claim_id), None, corr))

        for step in data.get("steps", []):
            step_id = f"{claim_id}#S{step['n']}"
            out.append(self._make_event(
                "E:ProofStepPublished", step_id,
                {
                    "claim_id": claim_id,
                    "claim": data.get("claim", ""),
                    "role": self.ROLE_ID,
                    "n": step["n"],
                    "text": step["text"],
                    "justification": step["justification"],
                    "uses": step.get("uses", []),
                    "open_problem": step.get("open_problem", ""),
                    "status": "S:PROPOSED",
                    "kernel_checked": False,   # her zaman false (INV-01)
                },
                nxt(step_id), None, corr))
            self.bump(step_id)

        for p in data.get("open_problems", []):
            out.append(self._make_event(
                "E:AssumptionDeclared", claim_id,
                {"open_problem": p, "declared_by": self.ROLE_ID},
                nxt(claim_id), None, corr))

        return out
