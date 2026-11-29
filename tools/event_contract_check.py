"""event_contract_check.py — ALLOWED_EMITTERS ile spec ayni mi?

OLCULECEN HATA (2026-10-02)
  core/event.py icindeki ALLOWED_EMITTERS elle yazilmis bir sozluktu.
  spec/event_contract.json'da 68 olay, kodda 25. 43 olay
  "tanimsiz olay tipi" ile reddediliyordu:
      E:FormalizationFailed, E:TaskCreated, E:ProofStepRevised,
      E:CounterexampleProduced, E:TheoremUseDeclared, ...

  PROOF_ENGINEER yazilirken ortaya cikti: ajan dogru olayi
  uretiyordu, zarf reddediyordu. Hatayi ajanda aramak yerine
  sozlesmenin koptugunu fark etmek gerekti.

  Artik tablo tools/make_events.py ile spec'ten TURETILIR.
  Bu test, kaymanin GERI GELMESINI engeller.

  DIKKAT — uretim aracinin kendi tuzagi:
    Ilk uretimde "yalniz servislerden biri uretebilen olaylari
    tabloya yazma" filtresi kondu. Bu filtre
    E:KernelCheckPassed/Failed ve E:CounterexampleCertified
    olaylarini SILDILER (tek uretici PROOF_CHECKER = servis).
    INV-01'in kendisi bozuldu.
    Ders: uretim araci kaynak veriyi yorumlamaz, kopyalar.
    Bu test o yorumlamayi de karsilastirir.

Kullanim:  python tools/event_contract_check.py
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from reinmann.core.event import ALLOWED_EMITTERS, Event  # noqa: E402

SPEC = ROOT / "spec" / "event_contract.json"
PASS, FAIL = [], []


def check(name: str, cond: bool, detail: str = "") -> bool:
    (PASS if cond else FAIL).append(name)
    print(f"  [{'OK ' if cond else 'HATA'}] {name}"
          + (f"  -> {detail}" if detail else ""))
    return cond


def main() -> int:
    print("=" * 72)
    print("OLAY SOZLESMESI — spec vs kod")
    print("=" * 72)

    spec = {c["id"]: set(c["emits"])
            for c in json.loads(SPEC.read_text(encoding="utf-8"))["catalog"]}
    print(f"  spec : {len(spec)} olay")
    print(f"  kod  : {len(ALLOWED_EMITTERS)} olay")

    eksik = sorted(set(spec) - set(ALLOWED_EMITTERS))
    fazla = sorted(set(ALLOWED_EMITTERS) - set(spec))
    check("spec'teki HER olay kodda tanimli", not eksik,
          f"{len(eksik)} eksik: {eksik[:5]}" if eksik else "tam")
    check("kodda spec'te olmayan olay YOK", not fazla,
          f"{len(fazla)} fazla: {fazla[:5]}" if fazla else "temiz")

    # IZIN KAYNAKLARI birebir ayni olmali
    fark = [(e, sorted(spec[e]), sorted(ALLOWED_EMITTERS[e]))
            for e in sorted(set(spec) & set(ALLOWED_EMITTERS))
            if spec[e] != ALLOWED_EMITTERS[e]]
    check("izin kaynaklari BIREBIR ayni", not fark,
          "; ".join(f"{e}: spec={s} kod={k}" for e, s, k in fark[:3])
          if fark else "tam")

    # --- INV-01: cekirdek hatti ---------------------------------------
    print("\n>> INV-01 — cekirdek hatti")
    for e in ("E:KernelCheckPassed", "E:KernelCheckFailed",
              "E:CounterexampleCertified"):
        check(f"{e} yalnizca PROOF_CHECKER",
              ALLOWED_EMITTERS.get(e) == {"PROOF_CHECKER"},
              str(sorted(ALLOWED_EMITTERS.get(e, []))))
    base = dict(
        aggregate_id="X#S1", aggregate_version=1, actor_agent_id="A",
        model_family="m", sampling_seed=0, sampling_temperature=0.0,
        prompt_hash="0" * 16, toolchain="t", correlation_id="C",
        payload={})
    for role in ("R:MATHEMATICIAN", "R:PROOF_ENGINEER", "R:ADVERSARY",
                 "R:VERIFIER", "SKEPTIC"):
        try:
            Event(event_type="E:KernelCheckPassed", actor_role=role,
                  **base).validate()
            check(f"{role} Passed uretemEDI", False, "KABUL ETTI")
        except Exception:  # noqa: BLE001
            check(f"{role} Passed uretemEDI", True, "reddedildi")
    try:
        Event(event_type="E:KernelCheckPassed", actor_role="PROOF_CHECKER",
              **base).validate()
        check("PROOF_CHECKER uretebiliyor", True)
    except Exception as exc:  # noqa: BLE001
        check("PROOF_CHECKER uretebiliyor", False, str(exc)[:60])

    # --- uretim araci guncel mi? --------------------------------------
    print("\n>> uretim araci (make_events.py) guncel mi")
    r = subprocess.run([sys.executable,
                        str(ROOT / "tools" / "make_events.py")],
                       capture_output=True, text=True, timeout=180)
    check("uretilen blok kodla ayni",
          "degisiklik var mi: False" in (r.stdout or ""),
          (r.stdout or "").strip().splitlines()[-1] if r.stdout else "cikti yok")

    # --- roller de tanimli mi? ----------------------------------------
    print("\n>> roller")
    roller = {x["id"] for x in json.loads(
        (ROOT / "spec" / "roles.json").read_text(encoding="utf-8")
    )["agent_roles"]} | {s["id"] for s in json.loads(
        (ROOT / "spec" / "roles.json").read_text(encoding="utf-8")
    )["services"]}
    # R:* bir JOKER'dir, rol adi degil. Roller listesinde aranmaz.
    joker = {e for s in spec.values() for e in s if e.endswith("*")}
    gercek = {e for s in spec.values() for e in s if not e.endswith("*")}
    check("spec'te joker tanimi var", joker <= {"R:*", "*"},
          str(sorted(joker)))
    bilinmeyen = sorted(gercek - roller)
    check("spec'teki tum GERCEK roller roles.json'da tanimli",
          not bilinmeyen, str(bilinmeyen) if bilinmeyen else "tam")
    jokerli = [e for e, s in spec.items()
               if any(x.endswith("*") for x in s)]
    check("jokerli olay var (R:*)", bool(jokerli),
          f"{len(jokerli)} olay: {jokerli}")

    print("\n" + "=" * 72)
    print(f"SONUC: {len(PASS)} gecti, {len(FAIL)} kaldi")
    for f in FAIL:
        print(f"  - {f}")
    print("=" * 72)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
