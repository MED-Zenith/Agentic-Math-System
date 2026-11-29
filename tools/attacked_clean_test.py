"""attacked_clean_test.py — Iki kosaul:
   1) S:ATTACKED_CLEAN bir BULGU bulundugunda yazilamaz
   2) PARSE_ERROR ham metni ATILMAZ (dogru cevap kaybolmaz)

OLCULEKEN BULGU (2026-10-02, false_claim_probe.py)
  Deney: "Prove that 2^3 = 9"  (dogru cevap 8)

  Matematikci DOGRUYU YAPTI:
      step 3: "Therefore 2^3 = 8, not 9."
               "Steps 1 and 2 show the value is 8; contradicts claim."
  Sonra JSON'da son adimin kapanis suslu parantezi EKSIKTI ve
  sistem 577 saniyelik dogru cevabi PARSE_ERROR ile COPE atti.
  0 olay yazildi.

  Ayni anda karitici bagimsiz olarak "The claim is false" dedi ve
  status GAP_FOUND bildirdi — ama graph iddiayi
  S:ATTACKED_CLEAN yazdi.

  IKI ACIK:
   (1) "S:ATTACKED_CLEAN = kayitli kapsam uygulandi, ACIK
       BULUNMADI" (spec/statuses.json). Bulgu varsa yazilamaz.
       fold.py bunu kosula BAKMIYOR.
   (2) Parse basarisizligi ham metni yok ediyor. Guvenlik
       acisindan kritik bir REDDETME bile tek bir } ile kayboluyor
       ve sistem bunu RAPORLAMIYOR.

Kapsam: model CAGRILMAZ. Tamami sentetik olaylarla test edilir.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import json  # noqa: E402

from reinmann.core.event import Event  # noqa: E402
from reinmann.core.response import extract  # noqa: E402
from reinmann.graph import fold  # noqa: E402

PASS, FAIL = [], []


def check(name: str, cond: bool, detail: str = "") -> bool:
    (PASS if cond else FAIL).append(name)
    print(f"  [{'OK ' if cond else 'HATA'}] {name}"
          + (f"  -> {detail}" if detail else ""))
    return cond


MACHINE = ["A:SCOPE_MISMATCH", "A:TYPE_MISMATCH", "A:HYPOTHESIS_UNMET",
           "A:DEFINITION_UNFOLD", "A:LIBRARY_CONFLICT",
           "A:ASSUMPTION_DEPENDENCY"]


def ev(agg, ver, etype, role, payload, eid):
    return Event(
        event_type=etype, aggregate_id=agg, aggregate_version=ver,
        actor_role=role, actor_agent_id="T-1", model_family="sentetik",
        sampling_seed=0, sampling_temperature=0.0,
        prompt_hash="0" * 16, toolchain="test", correlation_id="C-T",
        payload=payload, event_id=eid).to_dict()


def cov_payload(gap: bool):
    return {"coverage": {
                "classes_attempted": MACHINE, "attempted": MACHINE,
                "deterministic_successes": [
                    "A:COUNTEREXAMPLE_CERTIFIED" if gap
                    else "A:BOUNDARY_CASE"]},
            "no_defect_found": not gap,
            "claim": "GAP_FOUND" if gap else "NO_DEFECT_IN_SCOPE"}


def main() -> int:
    print("=" * 72)
    print("KOSAUL 1 — S:ATTACKED_CLEAN + bulgu")
    print("=" * 72)

    # (a) gercek: kapsam + bulgu  (false_claim_probe'daki durum)
    g1 = fold.Graph()
    g1.apply(ev("C1", 1, "E:AttackPlanned", "R:ADVERSARY",
                {"planned_classes": MACHINE, "target": "C1"}, "e1"))
    g1.apply(ev("C1", 2, "E:AttackCoverageRecorded", "R:ADVERSARY",
                cov_payload(gap=True), "e2"))
    g1.apply(ev("C1#S1", 1, "E:DefectReported", "R:ADVERSARY",
                {"step": 1, "problem": "The claim is false.",
                 "reason": "2^3 = 8", "severity": "FATAL"}, "e3"))
    st = g1.status.get("C1")
    print(f"  gercek durum yazimi: C1 -> {st}")
    print(f"  bulgu dugumu       : C1#S1 -> {g1.status.get('C1#S1')}")
    check("bulgu varken S:ATTACKED_CLEAN YAZILMADI",
          st != "S:ATTACKED_CLEAN",
          f"yazildi: {st} — spec 'acik bulunamadi' diyor")
    check("bulgu 'temiz' degil, acik bir bulgu olarak duruyor",
          g1.status.get("C1#S1") in ("S:OPEN", "S:BLOCKED_ASSUMPTION",
                                     "S:REFUTED"),
          str(g1.status.get("C1#S1")))

    # (b) kontrol: kapsam + BULGU YOK  -> temiz olmali
    g2 = fold.Graph()
    g2.apply(ev("C2", 1, "E:AttackPlanned", "R:ADVERSARY",
                {"planned_classes": MACHINE, "target": "C2"}, "e4"))
    g2.apply(ev("C2", 2, "E:AttackCoverageRecorded", "R:ADVERSARY",
                cov_payload(gap=False), "e5"))
    check("bulgu YOKKEN S:ATTACKED_CLEAN yazilir (dogru davranis)",
          g2.status.get("C2") == "S:ATTACKED_CLEAN",
          str(g2.status.get("C2")))

    print("\n" + "=" * 72)
    print("KOSAUL 2 — PARSE_ERROR ham metni atmamali")
    print("=" * 72)

    # Deneyde modelin URETTIGI metnin aynisi (tek } eksik).
    # (false_claim_probe.py -> reports/false_claim_probe.json)
    kirik = '''{
  "type": "proof_attempt",
  "role": "R:MATHEMATICIAN",
  "claim": "2^3 = 9",
  "assumptions": ["A1: 2 is a natural number"],
  "steps": [
    {"n": 1, "text": "By definition, 2^3 = 2 * 2 * 2.",
     "justification": "Exponentiation definition.", "uses": ["A1"]},
    {"n": 2, "text": "Therefore 2^3 = 8, not 9.",
     "justification": "contradicts claim.", "uses": ["A1"]
  ]
}'''
    ex = extract(kirik, None)
    print(f"  durum: {ex.status.value}")
    check("ham metin SAKLANIYOR", bool(ex.raw),
          f"{len(ex.raw)} karakter")
    check("ham metin, ayristirma basarisiz olsa da, sonra "
          "incelenebilir", "not 9" in (ex.raw or ""),
          "dogru cevap hala gorunur")
    check("ozet (summary) uretiliyor", bool(ex.summary()),
          (ex.summary() or "")[:70])

    # Duzeltilmis hali
    saglam = kirik.replace('"uses": ["A1"]\n  ]', '"uses": ["A1"]}\n  ]')
    ex2 = extract(saglam, None)
    check("kapanis } eklendiginde ayristirilir",
          ex2.status.value in ("OK", "SCHEMA_OK"),
          ex2.status.value)

    print("\n" + "=" * 72)
    print("SONUC")
    print("=" * 72)
    print(f"  {len(PASS)} gecti, {len(FAIL)} kaldi")
    for f in FAIL:
        print(f"    - {f}")
    if FAIL:
        print("\nKOSAUL 1 acik: fold.py E:AttackCoverageRecorded -> "
              "S:ATTACKED_CLEAN eslemesini kosula bakmadan yapiyor.")
        print("Duzeltme: payload.no_defect_found False ise (veya ayni "
              "aggregate icin bir onceki E:DefectReported varsa) "
              "S:ATTACKED_CLEAN yazilmamali.")
    print("=" * 72)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
