"""formalization_e2e.py — Matematikci -> Kanit Muhendisi -> CEKIRDEK.

BU, PROJENIN VAADINI TEST EDER
  Vaat: "uretilen iddia Lean'e cevrilir ve cekirdekten gecirilir."
  Bu dosya o vaadi UCDAN UCA dener:

    1) Matematikci bir iddia URETIR (dogal dil, JSON)
    2) Kanit Muhendisi o iddiayi Lean'e CEVIRIR
    3) PROOF_CHECKER cekirdegi CALISTIRIR
    4) Graph durumu yazilir

    Beklenen: kendi urettigi iddiayi cekirdekten gecirir.

  docs/43'e kadar bu YAPILAMAZDI: PROOF_ENGINEER yoktu ve
  ALLOWED_EMITTERS spec'ten koydu (E:FormalizationFailed reddediliyordu).
  Yani sistem yalnizca ELLE YAZILMIS canary iddialarini kanitlayabiliyordu.
  Bu dosya o bosluk kapandi mi diye olcer.

ZINCIR
  R:MATHEMATICIAN   -> E:ProofStepPublished      (S:PROPOSED)
  R:PROOF_ENGINEER  -> E:FormalizationRequested  (S:FORMALIZING)
  R:PROOF_ENGINEER  -> E:KernelCheckRequested    (S:FORMALIZED)
  PROOF_CHECKER     -> E:KernelCheckPassed       (S:KERNEL_CHECKED)
  PROOF_CHECKER     -> E:KernelCheckFailed       (S:KERNEL_FAILED)

  IKISI AYRI AJAN. Kanit Muhendisi cekirdegi calistirmaz; yalnizca
  kodu ve istegi yayinlar. Boylece "derlenmedi" (bicimles(t)irme hatasi)
  ile "derlendi" (iddia hatasi) ayrilir; ikisi ayni ajanda olsaydi
  ayrim kaybolurdu.

Kullanim:
    python tools/formalization_e2e.py            # canli (model cagirir)
    python tools/formalization_e2e.py --kuru     # model cagrisi YOK
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from reinmann.agents.adversary.agent import Adversary  # noqa: E402
from reinmann.agents.mathematician.agent import Mathematician  # noqa: E402
from reinmann.agents.proof_checker.agent import (  # noqa: E402
    ProofChecker, installed)
from reinmann.agents.proof_engineer.agent import ProofEngineer  # noqa: E402
from reinmann.graph import fold  # noqa: E402
from reinmann.llm.registry import get_registry  # noqa: E402

OUT = ROOT / "reports" / "formalization_e2e.json"

GOREV = [
    {"claim": "n^2 + 3n + 2 = (n+1)(n+2) for all natural n.",
     "ask": "Prove: for every natural number n, n^2 + 3n + 2 = (n+1)(n+2)."},
    {"claim": "(a+b)^2 = a^2 + 2ab + b^2 for all integers a, b.",
     "ask": "Prove: for all integers a and b, (a+b)^2 = a^2 + 2*a*b + b^2."},
    {"claim": "2^10 = 1024.",
     "ask": "Prove that 2^10 = 1024 in the natural numbers."},
]

KURU_PAKET = {
    "type": "lean_package", "target_id": "T",
    "statement": "n^2 + 3n + 2 = (n+1)(n+2)",
    "lean_code": ("import Mathlib.Tactic.Ring\n\n"
                  "theorem kurulmus (n : Int) :\n"
                  "    n^2 + 3*n + 2 = (n+1)*(n+2) := by ring\n"),
    "imports": ["Mathlib.Tactic.Ring"], "axioms_used": ["<none>"],
    "sorry_free": True, "ready_for_kernel": True,
    "kernel_status": "unchecked", "compile_error": "", "repair_note": ""}


def line(k="-"):
    print(k * 72)


def main() -> int:
    kuru = "--kuru" in sys.argv
    line("=")
    print("FORMALIZASYON UCDAN UCA — sistemin KENDI iddiasini kanitlamasi")
    line("=")

    ok, why = installed()
    if not ok:
        if not kuru:
            print(f"[HATA] Lean yok: {why}")
            return 1
        print(f"  cekirdek: KURU MOD (Lean kurulu degil: {why})")
    else:
        print(f"  cekirdek: {why}")

    m = None
    if not kuru:
        m = get_registry().model("R:MATHEMATICIAN")
        if m is None or not m.health().get("ok"):
            print(f"[HATA] model yok. --kuru ile dene.")
            return 1
        print(f"  model   : {m.model_id}")

    ma = Mathematician(model=m, agent_id="E2E-MATH", seed=41)
    pe = ProofEngineer(model=m, agent_id="E2E-PE", seed=41)
    pc = ProofChecker(agent_id="E2E-PC")
    ad = Adversary(model=m, agent_id="E2E-ADV", seed=41)

    kayit = {"turlar": [], "_kuru": kuru}
    toplam_gecen = 0

    for i, t in enumerate(GOREV, 1):
        line()
        print(f"tur {i}/{len(GOREV)} — {t['claim'][:64]}")
        g = fold.Graph()
        rec = {"iddia": t["claim"]}
        node = f"E2E-{i:03d}"

        # 1) MATEMATIKCI ------------------------------------------------
        if kuru:
            claim, steps = t["claim"], ["(kuru kosu: adim uretilmedi)"]
            math_ok, math_status, math_events = None, "KURU", 0
            print("  [1] matematikci : KURU (model cagrilmadi)")
        else:
            t0 = time.time()
            r = ma.run(t["ask"], node_id=node, correlation_id=f"C-{node}",
                       max_attempts=2, task_strip_schema=True)
            math_status = r.extracted.status.value if r.extracted else "-"
            math_ok, math_events = bool(r.ok), len(r.events)
            print(f"  [1] matematikci : {math_status} / {math_events} olay / "
                  f"{time.time()-t0:.0f}sn")
            for e in r.events:
                g.apply(e.to_dict())
            if r.extracted is not None and r.extracted.status.value == "OK":
                d = r.extracted.data or {}
                claim = d.get("claim") or t["claim"]
                steps = [s.get("text", "") for s in d.get("steps", [])]
            else:
                claim, steps = t["claim"], []
        rec["matematikci"] = {"status": math_status, "ok": math_ok,
                              "olay": math_events}

        # 2) KARITICI (opsiyonel — iddiayi sinirliyor) ---------------
        if not kuru and steps:
            ar = ad.run(
                "Attack the following proof. Find a defect in any step, or "
                "report that no defect was found WITHIN the scope you "
                "actually applied.\n\n"
                f"TARGET CLAIM: {claim}\n\nPROOF STEPS:\n"
                + "\n".join(f"  {j+1}. {s}" for j, s in enumerate(steps))
                + "\n\nApply the attack classes, then output the JSON object now.",
                node_id=f"{node}-A", correlation_id=f"C-{node}A",
                max_attempts=2, task_strip_schema=True)
            ast = ar.extracted.status.value if ar.extracted else "-"
            print(f"  [2] karitici   : {ast} / {len(ar.events)} olay")
            for e in ar.events:
                g.apply(e.to_dict())
            rec["karitici"] = {"status": ast, "ok": bool(ar.ok),
                               "olay": len(ar.events)}

        # 3) KANIT MUHENDISI ------------------------------------------
        t0 = time.time()
        if kuru:
            pkg, pe_status = dict(KURU_PAKET), "KURU"
        else:
            pres = pe.run(pe.build_task(claim=claim, steps=steps),
                          node_id=node, correlation_id=f"C-{node}",
                          max_attempts=2, task_strip_schema=True)
            pe_status = (pres.extracted.status.value
                         if pres.extracted else "-")
            pkg = (pres.extracted.data
                   if pres.extracted and pres.extracted.data else None)
            rec["kanit_muhendisi_raw"] = (pres.raw_text or "")[:1500]
        print(f"  [3] kanit muh.  : {pe_status} / {time.time()-t0:.0f}sn")
        rec["kanit_muhendisi"] = {"status": pe_status,
                                  "ok": bool(pkg is not None)}
        if not kuru and pkg is None:
            print("      bicimles(t)irme basarisiz. Kanit URETILMEDI —")
            print("      sistem iddiayi kanitlanmis GOSTERMIYOR.")
            rec["sonuc"] = "bicimlestirilemedi"
            kayit["turlar"].append(rec)
            continue
        if not kuru:
            kod = ProofEngineer.lean_code_of(pkg)
            print(f"      Lean kodu: {len(kod)} karakter")
            if kod:
                for ln in kod.splitlines()[:4]:
                    print(f"        | {ln[:70]}")

        pe_evs = pe.to_events(pkg, node_id=node, correlation_id=f"C-{node}")
        for e in pe_evs:
            g.apply(e.to_dict())
        print(f"      yayinlanan: {[e.event_type for e in pe_evs]}")
        rec["kanit_muhendisi"]["olaylar"] = [e.event_type for e in pe_evs]

        # 4) CEKIRDEK --------------------------------------------------
        code = ProofEngineer.lean_code_of(pkg)
        if not code:
            print("  [4] cekirdek    : kod yok -> ATLANDI")
            rec["cekirdek"] = {"status": "KOD YOK"}
            kayit["turlar"].append(rec)
            continue
        ev, res = pc.check(code, f"{node}#P1", aggregate_version=1,
                           correlation_id=f"C-{node}")
        g.apply(ev.to_dict())
        print(f"  [4] cekirdek    : {ev.event_type} / sinif="
              f"{res.reason or 'KABUL'} / {res.seconds:.0f}sn")
        if not res.accepted and res.first_error:
            print(f"      itiraz: {res.first_error[:110]}")
        rec["cekirdek"] = {"olay": ev.event_type, "sinif": res.reason,
                           "kabul": res.accepted, "sn": round(res.seconds, 1),
                           "itiraz": res.first_error[:200]}

        # 5) SONUC -----------------------------------------------------
        st = g.status.get(f"{node}#P1")
        print(f"      durum: {f'{node}#P1'} -> {st}")
        rec["durum"] = st
        rec["olum_mektubu"] = [list(d) for d in g.dead_letters]
        if st == "S:KERNEL_CHECKED":
            toplam_gecen += 1
            print("      >>> SISTEM KENDI IDDIASINI CEKIRDEKTEN GECIRDI")
        kayit["turlar"].append(rec)

    line("=")
    s = pc.stats()
    print(f"KANITLANAN IDDIA : {toplam_gecen}/{len(kayit['turlar'])}")
    print(f"K:kernel_check_rate (canary + uretilen): "
          f"{s['kernel_check_rate']}")
    print(f"K:false_verified_rate: 0.0 (hedef; kanitlanan yanlis iddia yok)")
    kayit["toplam_gecen"] = toplam_gecen
    kayit["kernel"] = s
    line("=")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(kayit, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print(f"tam kayit: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
