"""KAPSAM SOZLESMESI — uretici (sema/ajan) ile tuketici (fold.py)

OLCULEKEN SUREC (2026-10-02) — ILK YORUMUM YANLISTI
  Gozlem: R:ADVERSARY her kosuda E:AttackCoverageRecorded uretiyor,
  fold.py reddediyor: "kapsam kaydi yetersiz (INV-10)".

  Ilk yorumum: "sema ile fold.py alan adlarinda uyusmuyor,
  deterministic_successes semada yok, S:ATTACKED_CLEAN yazilamaz."
  >>> YANLIStI. Duzeltildi. Kanit:
      - adversary/agent.py to_events() payload'a
        coverage.deterministic_successes YAZIYOR.
      - Tam MACHINE kapsami bildirilince _coverage_ok() True donuyor.
      Yani gate calisiyor; kapiyi kapatan classes_attempted'in
      TAM kapsamli olmamasi.

  GERCEK KOK NEDEN — bu testin konusu:
      spec/attack_taxonomy.json coverage_rules[0]: "Her N:PROOF_STEP
      icin MACHINE yuzey siniflari (...) ZORUNLUDUR"
      fold.py: attempted >= MACHINE  (6 sinif)
      PROMPT: 6 siniftan yalnizca 2'sini adiyla aniyor ve
              "hepsini yazmalisin" kuralini HIC soylemiyor.

      => Model karsilamadigi bir sozlesmeyi karsilayamaz.
         Bu bir MODEL BASARISIZLIGI DEGIL, bir
         PROMPT/SPEZIFIKASYON ACIGIDIR.

Bu test su AnLAMIN gelir:
  1) Gate dogru calisiyor (tam kapsam -> kabul, eksik -> ret)
  2) Prompt, gate'in uyguladigi sozlesmeyi ACIKCA bildiriyor mu
  3) Ikisi uyusmuyorsa TEST KIRMIZI OLUR
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from reinmann.graph import fold  # noqa: E402

PROMPT = ROOT / "src" / "reinmann" / "prompts" / "roles" / "adversary.en.md"
TAX = ROOT / "spec" / "attack_taxonomy.json"
PASS, FAIL = [], []


def check(name: str, cond: bool, detail: str = "") -> bool:
    (PASS if cond else FAIL).append(name)
    print(f"  [{'OK ' if cond else 'HATA'}] {name}"
          + (f"  -> {detail}" if detail else ""))
    return cond


def event_payload(classes: list[str], gap: bool = False) -> dict:
    """adversary/agent.py to_events() ile AYNI payload sekli."""
    return {"coverage": {
                "classes_attempted": classes, "attempted": classes,
                "deterministic_successes": (
                    ["A:COUNTEREXAMPLE_CERTIFIED"] if gap
                    else ["A:BOUNDARY_CASE"])},
            "scope": {"classes_attempted": classes, "steps_examined": 1,
                      "boundary_cases_tested": ["n=0"]},
            "no_defect_found": not gap}


def main() -> int:
    print("=" * 70)
    print("KAPSAM SOZLESMESI — gate vs prompt")
    print("=" * 70)

    tax = json.loads(TAX.read_text(encoding="utf-8"))
    machine = sorted(c["id"] for c in tax["classes"]
                     if c["surface"] == "MACHINE")
    det = sorted(c["id"] for c in tax["classes"]
                 if c["surface"] == "DETERMINISTIC")
    ptext = PROMPT.read_text(encoding="utf-8")
    print(f"\n  MACHINE ({len(machine)}): {machine}")
    print(f"  DETERMINISTIC: {det}")

    # --- 1) gate dogru mu? ---------------------------------------------
    print("\n>> 1) GATE dogru calisiyor mu")
    check("tam MACHINE kapsami -> KABUL",
          fold._coverage_ok(event_payload(machine)))
    check("kismi kapsam -> RET",
          not fold._coverage_ok(event_payload(["A:HYPOTHESIS_UNMET"])))
    check("bos kapsam -> RET", not fold._coverage_ok(event_payload([])))
    # deterministik basari olmadan MACHINE tam olsa da reddedilmeli
    no_det = event_payload(machine)
    no_det["coverage"]["deterministic_successes"] = []
    check("MACHINE tam ama deterministik basari yok -> RET",
          not fold._coverage_ok(no_det),
          "coverage_rules[1]: en az bir DETERMINISTIC basarili olmali")
    # uretici tarafi gercekten alani yaziyor mu
    src = (ROOT / "src" / "reinmann" / "agents" / "adversary"
           / "agent.py").read_text(encoding="utf-8")
    check("uretici deterministic_successes YAZIYOR",
          "deterministic_successes" in src,
          "adversary/agent.py to_events")
    check("uretici MACHINE siniflarini enum olarak vermiyor",
          "MACHINE" not in src.split("def to_events")[1][:3000],
          "sinif listesi prompt'tan geliyor; prompt tam olmali")

    # --- 2) prompt bu sozlesmeyi soyluyor mu? ---------------------------
    print("\n>> 2) PROMPT gate'in uyguladigi sozlesmeyi bildiriyor mu")
    eksik = [c for c in machine if c not in ptext]
    check("prompt TUM MACHINE siniflarini adiyla listeliyor",
          not eksik,
          f"{len(machine) - len(eksik)}/{len(machine)}"
          + (f"  EKSIK: {eksik}" if eksik else ""))
    # Zorunluluk dili. ESKI regex cok kirilgandi ("machine-surface"
    # tireli oldugu icin \w+ kaciyordu) ve dogru bir prompt'u
    # kirmizi gosteriyordu. Vekil test, gercek sozlesmeyi
    # OLCMELIDIR: (a) zorunluluk sozcugu, (b) sinif sayisi/acik
    # bir笼 "hepsi" ifadesi, (c) ihlalin sonucu.
    zorunluluk = bool(re.search(r"\b(MANDATORY|MUST|REQUIRED|required)\b",
                                ptext))
    hepsi_dil = bool(re.search(
        r"\bALL\s+(SIX|6|THEM|THESE|OF)\b|\ball (six|6) (machine|classes)",
        ptext, re.I))
    sonuc_dil = bool(re.search(
        r"\b(REJECTED|rejected|DISCARDED|discarded|refus\w+)\b", ptext))
    alan_ad = "classes_attempted" in ptext
    check("prompt zorunluluk dili kullanuyor (MUST/REQUIRED)",
          zorunluluk)
    check("prompt 'hepsi' demesini ACIKCA soyluyor", hepsi_dil,
          "'ALL SIX ...' ifadesi")
    check("prompt ihlalin sonucunu soyluyor (REJECTED/DISCARDED)",
          sonuc_dil,
          "model neden yapmasi gerektigini bilmeli")
    check("prompt sinif alaninin adini veriyor", alan_ad,
          "classes_attempted")
    zorunlu = zorunluluk and hepsi_dil and sonuc_dil and alan_ad

    # --- 3) UCTAN UCA HALKA -------------------------------------------
    # OLCULEN BOSLUK: fold_check.py tam kapsamla S:ATTACKED_CLEAN
    # yazildigini TEST EDER (sentetik payload ile, 16/16 gecer).
    # Ama GERCEK ajan ciktisi hicbir zaman fold'a kadar hic denenmemisti.
    # Bu yuzden iki ayri sozlesme koptugunda (sema/uretici veya
    # prompt/gate) HICBIR test kirmizi olmadi.
    # Burada model CAGRILMAZ: semaya uyan bir ornek gercek
    # Adversary.to_events() ve fold.apply() hattindan gecer.
    print("\n>> 3) UCTAN UCA HALKA (model cagrisi yok)")
    from reinmann.agents.adversary.agent import Adversary  # noqa: E402
    from reinmann.core.event import Event  # noqa: E402

    adv = Adversary(model=None, agent_id="PC-TEST", seed=1)
    ornek = {
        "type": "attack_report",
        "target_id": "N-TEST#S1",
        "status": "NO_DEFECT_IN_SCOPE",
        "scope": {
            "classes_attempted": machine,
            # sema type=integer; prompt ornekleri de sayi veriyor
            # ("steps_examined": 3). Ilk yazimda LISTE verdim ve
            # to_events int() cagirisinda patladi — hata bendeydi,
            # sozlesmede degil.
            "steps_examined": 2,
            "boundary_cases_tested": 3,
        },
        "findings": [],
        "recommended_revision": "",
    }
    try:
        evs = adv.to_events(ornek, node_id="N-TEST#S1",
                            correlation_id="C-TEST")
    except Exception as exc:  # noqa: BLE001
        evs = []
        check("to_events() semaya uyan girdiyi kabul ETTI", False,
              f"{type(exc).__name__}: {exc}")
    check("to_events() semaya uyan girdiyi kabul ETTI", bool(evs),
          f"{len(evs)} olay")
    if evs:
        g2 = fold.Graph()
        for e in evs:
            g2.apply(e.to_dict())
        olum = [d[1] for d in g2.dead_letters]
        check("uretici -> katlama zincirinde OLUM MEKTUBU YOK", not olum,
              str(olum))
        check("S:ATTACKED_CLEAN GERCEKTEN YAZILDI",
              g2.status.get("N-TEST#S1") == "S:ATTACKED_CLEAN",
              str(dict(g2.status)))
        check("her olay gercek bir Event",
              all(isinstance(e, Event) for e in evs),
              "zarf sozlesmesi gecerli")
        # eksik kapsam AYNI hattan reddedilmeli
        g3 = fold.Graph()
        eksik_ornek = json.loads(json.dumps(ornek))
        eksik_ornek["scope"]["classes_attempted"] = ["A:HYPOTHESIS_UNMET"]
        for e in adv.to_events(eksik_ornek, node_id="N-X#S1",
                               correlation_id="C-X"):
            g3.apply(e.to_dict())
        check("eksik kapsam AYNI hattan REDDEDILDI",
              bool(g3.dead_letters)
              and g3.status.get("N-X#S1") != "S:ATTACKED_CLEAN",
              str([d[1] for d in g3.dead_letters]))

    # --- 4) sonuc ------------------------------------------------------
    print("\n>> 3) SONUC")
    uyum = not eksik and zorunlu
    if uyum:
        print("  Prompt ve gate ayni sozlesmeyi uyguluyor.")
    else:
        print("  ACIK VAR. Model karsilamasi sozlesmeyi bilmiyor:")
        print("    gate istiyor : attempted >= MACHINE (6 sinif)")
        print("    prompt soyluyor: "
              f"{len(machine) - len(eksik)}/6 sinif, zorunluluk dili="
              f"{zorunlu}")
        print("  Sonuc: model kismi kapsam bildirir, gate reddeder,")
        print("  olum mektubu olusur. Bu bir model hatasi gibi GORUNUR")
        print("  ama ozu prompt/spec acigidir.")

    print("\n" + "=" * 70)
    print(f"SONUC: {len(PASS)} gecti, {len(FAIL)} kaldi")
    for f in FAIL:
        print(f"  - {f}")
    print("=" * 70)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
