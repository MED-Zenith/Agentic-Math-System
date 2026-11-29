"""proof_engineer/agent.py — R:PROOF_ENGINEER (dogal dil -> Lean 4).

Anayasal konum (docs/20 §4.10):
  Girdi  : E:ProofStepPublished, E:AttackCoverageRecorded, E:KernelCheckFailed
  Cikti  : E:FormalizationRequested, E:KernelCheckRequested, E:DefectReported
  YASAK  : E:KernelCheckPassed, E:CounterexampleCertified, E:ClaimAccepted
           (INV-01 — S:KERNEL_CHECKED yalnizca PROOF_CHECKER'dan cikar)

ZINCIRDEKI YERI
  MATHEMATICIAN (dogal dil kanit)
      |
      v
  PROOF_ENGINEER (bu dosya) -> Lean 4 kodu uretir
      |
      +-- E:FormalizationRequested  (N:PROOF -> S:OPEN)
      +-- E:KernelCheckRequested    (N:PROOF -> S:FORMALIZED)
              |
              v
      PROOF_CHECKER (gercek lake env lean) -> S:KERNEL_CHECKED veya S:REFUTED
"""
from __future__ import annotations

import re
from typing import Any

from ...core.event import Event
from ..base import Agent


def clean_lean_code(raw: str) -> str:
    """Modelin `code` alanina koydugu metni derlenebilir Lean dosyasina cevir.

    Prompt 'markdown fence KOYMA' der ama modeller ara sira ```lean ... ```
    koyar. Cikarilmazsa Lean ilk satirda sozdizim hatasi verir.
    """
    text = (raw or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    # Literal "\\n" dizisi JSON icinde cift kacirilmis olabilir.
    if "\\n" in text and "\n" not in text:
        text = text.replace("\\n", "\n")
    return text + ("\n" if text and not text.endswith("\n") else "")


class ProofEngineer(Agent):
    """Doğal dil taslağını Lean 4 sözdizimine dönüştürür.
    Mathlib'de bulunmayan nesneleri, Mathlib ilkellerinden sıfırdan tanımlayabilir (NOVEL-2).
    Tanımlarını `namespace Reinmann.Novel` altında izole eder.
    """

    ROLE_ID = "R:PROOF_ENGINEER"
    PROMPT_NAME = "proof_engineer"
    SCHEMA_NAME = "lean_package"
    NOVEL_NAMESPACE = "Reinmann.Novel"
    OUTPUT_EVENTS = (
        "E:FormalizationRequested",
        "E:KernelCheckRequested",
        "E:DefectReported",
    )
    ALLOWED_INPUTS = (
        "E:ProofStepPublished",
        "E:AttackCoverageRecorded",
        "E:KernelCheckFailed",
    )
    AGENT_KIND = "llm"

    def __init__(self, agent_id: str = "PE-0001", seed: int = 41,
                 toolchain: str = "v1.0.0", model=None, model_family: str = "") -> None:
        super().__init__(agent_id=agent_id, seed=seed, toolchain=toolchain,
                         model=model, model_family=model_family)
        self.role_id = self.ROLE_ID

    @staticmethod
    def isolate_novel_definitions(lean_code: str) -> str:
        """Özellik 2.3: NOVEL-2 tanımlarını `namespace Reinmann.Novel` altında izole eder."""
        from ...verify.novel_math import wrap_in_novel_namespace
        return wrap_in_novel_namespace(lean_code)

    @staticmethod
    def classify_novelty(lean_code: str) -> str:
        """Özellik 2.2: Lean kodunun yenilik katmanını (NOVEL-1, NOVEL-2, NOVEL-3) döner."""
        from ...verify.novel_math import classify_novelty_tier
        return classify_novelty_tier(lean_code)

    # ------------------------------------------------------------ gorev insasi
    @staticmethod
    def build_task(claim: str, steps: list[str] | None = None,
                   target_id: str = "N-0001",
                   prior_error: str | None = None,
                   allow_novel_definitions: bool = False) -> str:
        """Dogal dil iddiayi + adimlari Lean 4'e cevirme gorevi (INGILIZCE, INV-32).

        prior_error verilirse: onceki Lean ciktisi modele geri verilir
        (geri bildirimli yeniden deneme — E:KernelCheckFailed girdisi).
        """
        lines = [
            "Translate the following claim and proof steps into a self-contained "
            "Lean 4 file that compiles cleanly with `lake env lean` against Mathlib.",
            "",
            f"TARGET ID: {target_id}",
            f"CLAIM: {claim}",
        ]
        if steps:
            lines.append("\nINFORMAL PROOF STEPS:")
            for i, s in enumerate(steps, 1):
                lines.append(f"  {i}. {s}")
        if allow_novel_definitions:
            lines += [
                "",
                "NOVEL-2 POLICY:",
                "  - You may define objects missing from Mathlib from Mathlib primitives.",
                "  - Isolate all novel definitions inside `namespace Reinmann.Novel ... end Reinmann.Novel`.",
            ]
        if prior_error:
            lines += [
                "",
                "PREVIOUS LEAN KERNEL ERROR (fix this; do not repeat the same code):",
                prior_error.strip()[:600],
            ]
        lines += [
            "",
            "Hard requirements:",
            "  - `sorry` and `admit` are FORBIDDEN. If you cannot finish the proof,",
            '    set `"sorry_free": false` and `"ready_for_kernel": false`.',
            "  - `theorem_name` MUST match the theorem declared in `lean_code`.",
            "  - Do NOT wrap `code` in markdown fences.",
            "  - Output the JSON object now.",
        ]
        return "\n".join(lines)

    @staticmethod
    def lean_code_of(data: dict[str, Any] | None) -> str:
        """lean_package nesnesinden derlenebilir Lean 4 kodunu cikarir."""
        if not isinstance(data, dict):
            return ""
        raw = str(data.get("lean_code") or data.get("code") or "")
        return clean_lean_code(raw)

    @classmethod
    def theorem_name_of(cls, data: dict[str, Any] | None) -> str:
        """Sema alani yoksa Lean kodundaki `theorem` adini kullan.

        `#print axioms <name>` bu adi aradigi icin `claim` gibi bir varsayilan
        ad kullanmak axioma denetimini sessizce basarisiz kilardi.
        """
        if not isinstance(data, dict):
            return "claim"
        name = str(data.get("theorem_name") or "").strip()
        if name:
            return name
        code = cls.lean_code_of(data)
        match = re.search(r"(?m)^\s*(?:theorem|lemma)\s+([A-Za-z_][\w'.]*)", code)
        return match.group(1) if match else "claim"

    # -------------------------------------------------------------- olay uretimi
    def to_events(self, data: dict[str, Any], node_id: str = "",
                  correlation_id: str = "", start_version: int = 1
                  ) -> list[Event]:
        """lean_package JSON'unu olaylara cevirir.

        DUGUM KIMLIGI SOZLESMESI:
          Katlama (fold.py) E:FormalizationRequested, E:KernelCheckRequested
          ve E:KernelCheckPassed'in AYNI dugum kimliginde artan surumlerle
          gelmesini bekler:
              v=1  E:FormalizationRequested -> S:OPEN / S:FORMALIZING
              v=2  E:KernelCheckRequested   -> S:FORMALIZED
              v=3  E:KernelCheckPassed      -> S:KERNEL_CHECKED  (PROOF_CHECKER)
          Bu yuzden her iki olay da ayni `agg` kimligini kullanir.

        KURAL:
          - Kodda `sorry` veya `admit` varsa (model `sorry_free: true` dese
            bile!) E:KernelCheckRequested YAZILMAZ; bunun yerine
            E:DefectReported yazilir. Model kendi bayragiyla kapidan GECEMEZ.
        """
        base = node_id or str(data.get("target_id") or "N-UNKNOWN")
        agg = base if base.endswith("#LEAN") else f"{base}#LEAN"
        corr = correlation_id or base

        code = self.lean_code_of(data)
        thm = self.theorem_name_of(data)
        stmt = str(data.get("statement_lean") or data.get("statement") or "").strip()
        imports = [str(x) for x in (data.get("imports") or [])]

        # Modelin sozune GUVENILMEZ: kodun kendisinde sorry/admit araniyor.
        low = code.lower()
        gercekten_temiz = (
            bool(code.strip())
            and "sorry" not in low
            and "admit" not in low
            and "axiom " not in low
        )
        # Yokluk = hazir DEGIL. Model `ready_for_kernel` alanini atlarsa
        # kodun kernel denetimine gitmesi icin bir gerekce yoktur.
        ready_flag = data.get("ready_for_kernel") is True
        hazir = ready_flag and gercekten_temiz

        events: list[Event] = []
        # `start_version` Agent.run tarafindan `node_id` (base) icin hesaplanir.
        # Bu ajan ise `base#LEAN` aggregate'ine yazar; base'in surumunu buraya
        # tasimak `surum atladi` dead-letter'i uretir. Alt-aggregate'in kendi
        # surumunu kullan.
        v = self._next_version(agg) if agg != base else start_version

        # 1) Her zaman: formalizasyon denemesi kaydedilir -> S:OPEN
        e1 = self._make_event(
            "E:FormalizationRequested", agg,
            payload={
                "target_id": base,
                "theorem_name": thm,
                "statement_lean": stmt,
                "imports": imports,
                "code": code,
                "model_claimed_sorry_free": bool(data.get("sorry_free")),
                "actually_sorry_free": gercekten_temiz,
            },
            version=v, causation_id=None, correlation_id=corr,
        )
        events.append(e1)
        v += 1

        # 2) Kod gercekten sorry-free ve hazirsa -> E:KernelCheckRequested
        if hazir:
            events.append(self._make_event(
                "E:KernelCheckRequested", agg,
                payload={
                    "target_id": base,
                    "theorem_name": thm,
                    "code": code,
                },
                version=v, causation_id=e1.event_id, correlation_id=corr,
            ))
        else:
            # Sorry/admit var veya bos kod -> S:FORMALIZED'a gecemez; kusur yaz.
            neden = ("code contains sorry/admit/axiom"
                     if not gercekten_temiz else "ready_for_kernel=false")
            events.append(self._make_event(
                "E:DefectReported", f"{agg}#F1",
                payload={
                    "target_id": base,
                    "class": "A:HYPOTHESIS_UNMET",
                    "severity": "MAJOR",
                    "description": f"Formalization incomplete: {neden}",
                },
                version=1, causation_id=e1.event_id, correlation_id=corr,
            ))

        return events
