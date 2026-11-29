"""
agents/proof_engineer/agent.py — Kanıt Mühendisi (R:PROOF_ENGINEER).

NEDEN BU DOSYA KRITIK
  Bu olmadan proje vaadi bos kalir. Vaat su:
      "uretilen iddia Lean'e cevrilir ve cekirdekten gecirilir."
  Kanit Muhendisi olmadan:
      Matematikci -> dogal dil adimlar  ->  (HIC BIR YER)
  PROOF_CHECKER'in dogruladigi sey yalnizca elle yazilmis canary
  iddialariydi. Yani sistem kendi iddiasini DEGIL, kanitlayan kodu
  kanitliyordu. Bu, docs/70 v1'in olcumledigi seyden farklidir.

ZINCIR (spec/event_contract.json ve status_transitions.json'dan)
  1) E:FormalizationRequested  (bu ajan)  -> S:FORMALIZING
  2) E:KernelCheckRequested    (bu ajan)  -> S:FORMALIZED
  3) E:KernelCheckPassed       (PROOF_CHECKER) -> S:KERNEL_CHECKED
     E:KernelCheckFailed       (PROOF_CHECKER) -> S:KERNEL_FAILED

  2. ve 3. ADIMLARI AYRI AJANLARDIR. Bu ajan cekirdegi calistirmaz,
  yalnizca calistirilacak kodu ve istegi yayinlar. Boylece:
    - "derlenmedi" -> bicimles(t)irme hatasi
    - "derlendi"    -> iddia hatasi
  ayrimi korunur. Ikisini ayni ajan yapsaydi hata ayrimi kaybolurdu
  (bkz. docs/43: reddedilen bir iddiayi "dogrulanmis" sayma tuzagi).

ASIL KURAL
  Bu ajan S:KERNEL_CHECKED YAZAMAZ. En yuksek ulastigi durum
  S:FORMALIZED'dir. Zarf semasi zaten reddeder (INV-01); burada
  yazmak, "ben derledim" demek ile "derlendi" demek arasindaki
  farki silmek olurdu.

DIL
  Istem ve Lean kodu INGLILIZCE/ASCII (INV-32 ve Lean parser'i).
"""
from __future__ import annotations

from ..base import Agent
from ...core.event import Event

TASK = """TASK
Translate the mathematical claim below into Lean 4 code.

CLAIM: {claim}

PROOF SKETCH (natural language, from the mathematician):
{steps}

Produce a complete Lean 4 file that compiles. State the theorem with
explicit type annotations on every binder. Pick the most common tactic
that works (ring, norm_num, simp, omega, decide, linarith).

If the sketch contains a mathematical error, you MUST NOT paper over
it. Emit code that states the CORRECT theorem and put the discrepancy
in "repair_note". A package that silently "fixes" the claim would be
worse than a package that fails.

Output the JSON object now."""


class ProofEngineer(Agent):
    ROLE_ID = "R:PROOF_ENGINEER"
    PROMPT_NAME = "proof_engineer"
    SCHEMA_NAME = "lean_package"
    AGENT_KIND = "llm"

    # Bu ajan SADECE istek ve basarisizlik yayinlar. Cekirdek
    # sonucunu YAYINLAMAZ — o PROOF_CHECKER'in tek hattidir (INV-01).
    OUTPUT_EVENTS = ("E:FormalizationRequested", "E:FormalizationFailed",
                     "E:KernelCheckRequested")
    ALLOWED_INPUTS = ("E:ProofStepPublished", "E:DefectReported",
                      "E:TaskCreated", "E:CounterexampleCertified")

    def build_task(self, claim: str, steps: list[str] | None = None) -> str:
        return TASK.format(
            claim=claim,
            steps="\n".join(f"  {i+1}. {s}"
                            for i, s in enumerate(steps or [])) or "  (none)")

    # ------------------------------------------------------------------
    def to_events(self, data, node_id: str = "", correlation_id: str = "",
                  start_version: int = 1) -> list[Event]:
        """lean_package -> (FormalizationRequested | Failed) + KernelCheckRequested.

        SURUM KURALI (onceki iki ajanda ayni hata vardi)
          Tek sayac tum aggregate'lar arasinda paylasilirsa ilk adim 3,
          ikinci 4 olur ve fold.py her ikisini de OLUM MEKTUBU yazar.
          Burada TEK aggregate var, yine de acikca tutulur.
        """
        out: list[Event] = []
        if not data:
            return out

        claim_id = node_id or data.get("target_id") or "CLAIM-UNK"
        corr = correlation_id or claim_id
        ver = start_version - 1

        def nxt() -> int:
            nonlocal ver
            ver += 1
            return ver

        code = data.get("lean_code", "")
        if not code.strip():
            # Kod yoksa bu bicimles(t)irme BASARISIZLIGI'dir ve
            # ACITCA yazilir. Bos kod "dogrulanmis" sayilmaz.
            out.append(self._make_event(
                "E:FormalizationFailed", claim_id,
                {"reason": "lean_code bos", "statement":
                    data.get("statement", ""), "declared_by": self.ROLE_ID,
                 "claim_id": claim_id},
                nxt(), None, corr))
            return out

        out.append(self._make_event(
            "E:FormalizationRequested", claim_id,
            {"claim_id": claim_id,
             "statement": data.get("statement", ""),
             "imports": data.get("imports", []),
             "declared_by": self.ROLE_ID},
            nxt(), None, corr))

        # Kod hazirsa cekirdege ISTEK gonder. Sonucu bu ajan YAZMAZ.
        # "kernel_status" alanina model ne yazarsa yazsin dikkat
        # edilmez: modelin kendi beyani kanit DEGILDIR.
        out.append(self._make_event(
            "E:KernelCheckRequested", claim_id,
            {"claim_id": claim_id,
             "lean_code": code,
             "axioms_used": data.get("axioms_used", []),
             "model_claimed_status": data.get("kernel_status", "unchecked"),
             "_model_beyani_kanit_degil": True,
             "repair_note": data.get("repair_note", ""),
             "source": "R:PROOF_ENGINEER"},
            nxt(), None, corr))
        return out

    # ------------------------------------------------------------------
    @staticmethod
    def lean_code_of(data: dict) -> str:
        """Paketten Lean kodunu cikar. Yoksa bos string."""
        return (data or {}).get("lean_code", "") or ""
