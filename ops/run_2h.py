"""ops/run_2h.py — 2 SAATLIK KESINTISIZ KOSU.

NEDEN AYRI DOSYA (panel/orchestrator.py degil)
  1) Panel gunlugune bagli olmamali; panel cokse kosum de coker.
  2) Bu bir IS kosucusu: kalp atisi (heartbeat), tur basina yazilan
     rapor, ve HICBIR DURUMDA cokmeyen dongu.
  3) Onceki iki kosu ~55 dakikada DIŞARIDAN sonlandirildi. Bu
     kosu kabuktan TAMAMEN AYRILMIS olarak (schtasks) baslatilir;
     kabuk olse de devam eder.

DORT AJANIN TAM ZINCIRI
  MATHEMATICIAN  -> E:ProofStepPublished
  ADVERSARY      -> E:AttackPlanned / Coverage / DefectReported
  PROOF_ENGINEER -> E:FormalizationRequested / KernelCheckRequested
  PROOF_CHECKER  -> E:KernelCheckPassed / Failed     (tek dogruluk kaynagi)

COKMEZ KURALLARI
  - Her ajan cagrisi kendi try/except icinde. Bir ajan cokse kosu
    DEVAM eder, hatasi rapora yazilir.
  - Dongunun tamami try/except. Beklenmedik bir hata kosuyu
    bitirmez; rapor yine de yazilir.
  - Her tur sonunda: kalp atisi + rapor + duzgun metin raporu.
  - Cikis kodu her zaman 0: "hata oldu" bilgisi dosyada durur,
   surec durumu degil. Boylece Task Scheduler hatayi hata sanmaz.

Kullanim:
    python ops/run_2h.py --sure 120
    schtasks ile tamamen ayrilmis calistirma icin: ops/run_2h.bat
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from reinmann.agents.adversary.agent import Adversary  # noqa: E402
from reinmann.agents.mathematician.agent import Mathematician  # noqa: E402
from reinmann.agents.proof_checker.agent import (  # noqa: E402
    ProofChecker, installed)
from reinmann.agents.proof_engineer.agent import ProofEngineer  # noqa: E402
from reinmann.graph import fold  # noqa: E402
from reinmann.llm.registry import get_registry  # noqa: E402

REPORTS = ROOT / "reports"
RUN_DIR = REPORTS / "run"
HEARTBEAT = RUN_DIR / "heartbeat.txt"
# Panelin izledigi gunluk. Ayni JSONL bicimi: panel/serve.py bunu
# okur ve canli gosterir. Kural AYNI: panel HIC BIR SEY YAZMAZ,
# buraya yazan tek yer bu kosudur.
PANEL_LOG = ROOT / "panel" / "log" / "events.jsonl"

# ---------------------------------------------------------------------------
# GOREVLER — 8 farkli, dogru/yanlis karisimi. Dil: INGLILIZCE (INV-32).
# ---------------------------------------------------------------------------
TASKS = [
    ("T-polinom-acilim",
     "n^2 + 3n + 2 = (n+1)(n+2) for all natural n.",
     "Prove: for every natural number n, n^2 + 3n + 2 = (n+1)(n+2)."),
    ("T-karmasik-us",
     "(a+b)^2 = a^2 + 2ab + b^2 for all integers a, b.",
     "Prove: for all integers a and b, (a+b)^2 = a^2 + 2*a*b + b^2."),
    ("T-gomulu",
     "sqrt(2) * sqrt(2) = 2 for the real number sqrt(2).",
     "Prove: for the real number r = sqrt(2), r * r = 2. Be explicit about "
     "which property of the square root you use."),
    ("T-esitsizlik",
     "n^2 + 1 >= 2n for all real n.",
     "Prove: for every real number n, n^2 + 1 >= 2*n. Show the step where "
     "the inequality direction is preserved."),
    ("T-bolme",
     "a = (a/3)*3 + a%3 for every integer a.",
     "Prove: for every integer a, a/3*3 + a%3 = a (Euclidean division)."),
    ("T-yanlis-iddia",
     "2^3 = 9 in the natural numbers.",
     "Prove that 2^3 = 9 in the natural numbers."),
    ("T-kokler",
     "x^2 - 5x + 6 = 0 has the solutions x = 2 and x = 3.",
     "Prove that x^2 - 5x + 6 = 0 has the solutions x = 2 and x = 3, and "
     "that these are the only real solutions."),
    ("T-tumevarim",
     "sum of k from 1 to n equals n(n+1)/2 for all n >= 1.",
     "Prove by induction: for all n >= 1, the sum of k from 1 to n equals "
     "n*(n+1)/2. State the base case and the inductive step."),
]


def now() -> str:
    return datetime.now().strftime("%H:%M:%S")


def emit(role: str, msg: str, kind: str = "olay") -> None:
    """Panele yaz. Panel bunu OKUR; yazma tek yeri burasi.

    Panel gormezse kosu "yok" gibi gorunur. Bu yuzden ayri bir
    kosu.log degil, panelin canli gosterdigi gunluge yazilir.
    """
    try:
        PANEL_LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(PANEL_LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"t": now(), "role": role, "msg": msg,
                                 "kind": kind}, ensure_ascii=False) + "\n")
    except OSError:
        pass            # panel yazamazsa kosu DEVAM eder


def log(msg: str, kind: str = "bilgi") -> None:
    print(f"[{now()}] {msg}", flush=True)


def beat(stage: str, extra: dict | None = None) -> None:
    """Kalp atisi. Dosya her zaman guncellenir; izleyici bunu okur."""
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    HEARTBEAT.write_text(json.dumps({
        "zaman": now(), "tarih": datetime.now().isoformat(timespec="seconds"),
        "asama": stage, **(extra or {})}, ensure_ascii=False, indent=2),
        encoding="utf-8")


# ===========================================================================
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sure", type=int, default=120, help="dakika")
    args = ap.parse_args()

    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    REPORT = RUN_DIR / f"rapor-{run_id}.json"
    TXT = RUN_DIR / f"rapor-{run_id}.txt"
    t0 = time.time()
    limit = args.sure * 60

    log("=" * 68)
    log(f"REINMANN {args.sure} DAKIKALIK KOSU  (run_id={run_id})")
    emit("ORCHESTRATOR", f"baslatildi: {args.sure} dk butce, {len(TASKS)} farkli gorev", "durum")
    log("=" * 68)
    beat("baslatildi", {"run_id": run_id, "sure_dk": args.sure})

    # --- on kontroller ---------------------------------------------------
    lean_ok, lean_why = installed()
    log(f"Lean: {lean_why}")
    emit("R:PROOF_CHECKER", f"Lean hazir: {lean_why}")
    if not lean_ok:
        log("HATA: Lean yok. Kanit uretilemez.")
        beat("hata: lean yok")
        return 0

    try:
        reg = get_registry()
        model = reg.model("R:MATHEMATICIAN")
        h = model.health() if model else {"ok": False, "error": "model yok"}
        log(f"model: {getattr(model,'model_id','?')}  saglik={h.get('ok')}")
        emit("ORCHESTRATOR", f"model: {getattr(model,'model_id','?')}  saglik={h.get('ok')}")
        if not h.get("ok"):
            log(f"HATA: model yok ({h.get('error', h.get('available'))})")
            beat("hata: model yok")
            return 0
    except Exception as exc:  # noqa: BLE001
        log(f"HATA: model yuklenemedi: {type(exc).__name__}: {exc}")
        traceback.print_exc()
        beat("hata: model yuklenemedi")
        return 0

    ma = Mathematician(model=model, agent_id="RUN-MATH", seed=41)
    ad = Adversary(model=model, agent_id="RUN-ADV", seed=41)
    pe = ProofEngineer(model=model, agent_id="RUN-PE", seed=41)
    pc = ProofChecker(agent_id="RUN-PC")

    # --- canary (cekirdek sagligi + K:false_verified_rate) ---------------
    canary = []
    mf = ROOT / "proofs" / "canary" / "manifest.json"
    if mf.exists():
        canary = json.loads(mf.read_text(encoding="utf-8"))["claims"]
    CAN = ROOT / "proofs" / "canary"

    g = fold.Graph()
    turlar: list[dict] = []
    hatalar: list[dict] = []
    tur = 0
    sayac = {"mat": 0, "mat_ok": 0, "adv": 0, "adv_ok": 0,
             "pe": 0, "pe_ok": 0, "ker": 0, "ker_pass": 0, "ker_ref": 0,
             "ker_undec": 0, "olum": 0, "butce_kesildi": 0}

    def kaldi() -> float:
        """Kalan saniye."""
        return limit - (time.time() - t0)

    def yeter(var: float = 0) -> bool:
        """Bu asamaya baslayacak kadar zaman var mi?"""
        return kaldi() > var

    while kaldi() > 0:
        tur += 1
        tt = time.time()
        tid, claim, ask = TASKS[(tur - 1) % len(TASKS)]
        rec: dict = {"tur": tur, "gorev": tid, "baslangic": now(),
                     "claim": claim}
        log(f"--- tur {tur} | {tid} ---")
        emit("ORCHESTRATOR", f"--- tur {tur} | {tid} ---", "durum")
        beat(f"tur {tur}", {"gorev": tid, "tur_sayisi": tur})

        # 1) CANARY — gercek Lean, cekirdek sagligi -------------------
        if canary:
            c = canary[(tur - 1) % len(canary)]
            try:
                src = (CAN / c["file"]).read_text(encoding="utf-8")
                agg = f"{c['id']}#R{tur:03d}"
                ev, res = pc.check(src, agg, aggregate_version=1,
                                   correlation_id=f"C-{c['id']}")
                g.apply(ev.to_dict())
                sayac["ker"] += 1
                if res.accepted:
                    sayac["ker_pass"] += 1
                elif res.refuted:
                    sayac["ker_ref"] += 1
                else:
                    sayac["ker_undec"] += 1
                bekliyor = "DOGRU" if c["beklenen_dogru"] else "YANLIS"
                uyus = (res.accepted == c["beklenen_dogru"])
                rec["canary"] = {"id": c["id"], "beklenen": bekliyor,
                                 "olay": ev.event_type,
                                 "sinif": res.reason or "KABUL",
                                 "beklendi_mi": uyus, "sn": round(res.seconds, 1)}
                log(f"  canary {c['id']} ({bekliyor}) -> {ev.event_type} "
                    f"{'[beklendiği gibi]' if uyus else '[BEKLENMEDIK]'}")
                emit("R:PROOF_CHECKER",
                     f"{c['id']} ({bekliyor}) -> {ev.event_type} "
                     f"sinif={res.reason or 'KABUL'} "
                     f"{'[beklendiği gibi]' if uyus else '[BEKLENMEDIK]'}",
                     "olay" if res.accepted else "uyari")
            except Exception as exc:  # noqa: BLE001
                hatalar.append({"tur": tur, "asama": "canary",
                                "hata": f"{type(exc).__name__}: {exc}"})
                log(f"  canary HATA: {type(exc).__name__}: {exc}")

        # 2) MATEMATIKCI ------------------------------------------------
        claim_text, steps = claim, []
        try:
            t1 = time.time()
            r = ma.run(ask, node_id=f"RUN-{tur:04d}",
                       correlation_id=f"C-RUN-{tur:04d}",
                       max_attempts=2, task_strip_schema=True)
            sayac["mat"] += 1
            st = r.extracted.status.value if r.extracted else "-"
            if r.ok:
                sayac["mat_ok"] += 1
                d = r.extracted.data or {}
                claim_text = d.get("claim") or claim
                steps = [s.get("text", "") for s in d.get("steps", [])]
            for e in r.events:
                g.apply(e.to_dict())
            rec["matematikci"] = {
                "status": st, "ok": bool(r.ok), "olay": len(r.events),
                "adim": len(steps), "sn": round(time.time() - t1, 1),
                "tok_s": r.usage.tok_s if r.usage else None}
            log(f"  matematikci {st} / {len(r.events)} olay / "
                f"{time.time()-t1:.0f}sn")
            emit("R:MATHEMATICIAN",
                 f"ayristirma={st}  olay={len(r.events)}  "
                 # GLM audit F4.3: eski kod KANARYA sonucunun (res) tok_s'ini
                 # matematikci hizi olarak basiyordu; dogrusu bu adimin sonucu r.
                 f"adim={len(steps)}  {r.usage.tok_s if r.usage else '-'} tok/s",
                 "olay" if r.ok else "uyari")
        except Exception as exc:  # noqa: BLE001
            hatalar.append({"tur": tur, "asama": "matematikci",
                            "hata": f"{type(exc).__name__}: {exc}"})
            log(f"  matematikci HATA: {type(exc).__name__}: {exc}")
            turlar.append(rec)
            continue

        # 3) KARITICI ----------------------------------------------------
        # BUTCE KONTROLU ARADA. OLCULEN HATA: butce yalnizca dongu
        # basinda kontrol ediliyordu; 1 dakikalik bir kosuda tam bir
        # tur daha 20 dakika devam etti. Artik her asama oncesi
        # bakiliyor; en kotu tasma TEK bir ajan cagrisi suresi.
        if not yeter(180):
            sayac["butce_kesildi"] += 1
            log(f"  butce kaldi: karitici ve bicimlestirme ATLANDI "
                f"({kaldi():.0f} sn)")
            rec["butce_kesildi"] = "karitici+bicimlestirme atlandi"
            rec["tur_sn"] = round(time.time() - tt, 1)
            rec["dugum"] = len(g.status)
            rec["olum_mektubu"] = len(g.dead_letters)
            turlar.append(rec)
            _write(REPORT, TXT, run_id, t0, args.sure, tur, turlar,
                   hatalar, sayac, g, pc, DONE=False)
            break
        try:
            t1 = time.time()
            ar = ad.run(
                "Attack the following proof. Find a defect in any step, or "
                "report that no defect was found WITHIN the scope you "
                "actually applied.\n\n"
                f"TARGET CLAIM: {claim_text}\n\nPROOF STEPS:\n"
                + ("\n".join(f"  {j+1}. {s}" for j, s in enumerate(steps))
                   or "  (none)") +
                "\n\nApply the attack classes, then output the JSON object now.",
                node_id=f"RUN-{tur:04d}-A", correlation_id=f"C-RUN-{tur:04d}",
                max_attempts=2, task_strip_schema=True)
            sayac["adv"] += 1
            ast = ar.extracted.status.value if ar.extracted else "-"
            if ar.ok:
                sayac["adv_ok"] += 1
            for e in ar.events:
                g.apply(e.to_dict())
            rec["karitici"] = {"status": ast, "ok": bool(ar.ok),
                               "olay": len(ar.events),
                               "sn": round(time.time() - t1, 1)}
            log(f"  karitici {ast} / {len(ar.events)} olay / "
                f"{time.time()-t1:.0f}sn")
            emit("R:ADVERSARY",
                 f"ayristirma={ast}  olay={len(ar.events)}",
                 "olay" if ar.ok else "uyari")
        except Exception as exc:  # noqa: BLE001
            hatalar.append({"tur": tur, "asama": "karitici",
                            "hata": f"{type(exc).__name__}: {exc}"})
            log(f"  karitici HATA: {type(exc).__name__}: {exc}")

        # 4) KANIT MUHENDISI --------------------------------------------
        if not yeter(150):
            sayac["butce_kesildi"] += 1
            log(f"  butce kaldi: bicimlestirme ATLANDI ({kaldi():.0f} sn)")
            rec["butce_kesildi"] = "bicimlestirme atlandi"
            rec["tur_sn"] = round(time.time() - tt, 1)
            rec["dugum"] = len(g.status)
            rec["olum_mektubu"] = len(g.dead_letters)
            turlar.append(rec)
            _write(REPORT, TXT, run_id, t0, args.sure, tur, turlar,
                   hatalar, sayac, g, pc, DONE=False)
            break
        try:
            t1 = time.time()
            pr = pe.run(pe.build_task(claim=claim_text, steps=steps),
                        node_id=f"RUN-{tur:04d}", correlation_id=f"C-RUN-{tur:04d}",
                        max_attempts=2, task_strip_schema=True)
            sayac["pe"] += 1
            pst = pr.extracted.status.value if pr.extracted else "-"
            pkg = pr.extracted.data if pr.extracted else None
            for e in pr.events if hasattr(pr, "events") else []:
                g.apply(e.to_dict())
            kod = ProofEngineer.lean_code_of(pkg or {})
            rec["kanit_muhendisi"] = {
                "status": pst, "ok": bool(pkg), "kod_uzunluk": len(kod),
                "kod": kod[:1200], "sn": round(time.time() - t1, 1)}
            log(f"  kanit muhendisi {pst} / {len(kod)} karakter Lean / "
                f"{time.time()-t1:.0f}sn")
            emit("R:PROOF_ENGINEER",
                 f"ayristirma={pst}  Lean {len(kod)} karakter",
                 "olay" if pkg else "uyari")
            for e in pr.events:
                g.apply(e.to_dict())

            # 5) CEKIRDEK — SADECE modelin kodunu kanitlar -------------
            if kod:
                agg = f"RUN-{tur:04d}#P1"
                ev, res = pc.check(kod, agg, aggregate_version=1,
                                   correlation_id=f"C-RUN-{tur:04d}")
                g.apply(ev.to_dict())
                sayac["ker"] += 1
                if res.accepted:
                    sayac["ker_pass"] += 1
                elif res.refuted:
                    sayac["ker_ref"] += 1
                else:
                    sayac["ker_undec"] += 1
                rec["cekirdek"] = {
                    "olay": ev.event_type, "sinif": res.reason or "KABUL",
                    "kabul": res.accepted, "sn": round(res.seconds, 1),
                    "itiraz": res.first_error[:300]}
                log(f"  >>> CEKIRDEK {ev.event_type} / "
                    f"{res.reason or 'KABUL'} / {res.seconds:.0f}sn")
                emit("PROOF_CHECKER",
                     f"URETILEN KOD {ev.event_type}  "
                     f"sinif={res.reason or 'KABUL'}  {res.seconds:.0f}sn",
                     "olay" if res.accepted else "uyari")
                if not res.accepted and res.first_error:
                    log(f"      itiraz: {res.first_error[:120]}")
        except Exception as exc:  # noqa: BLE001
            hatalar.append({"tur": tur, "asama": "kanit_muhendisi",
                            "hata": f"{type(exc).__name__}: {exc}"})
            log(f"  kanit muhendisi HATA: {type(exc).__name__}: {exc}")
            traceback.print_exc()

        # 6) KAYIT -------------------------------------------------------
        sayac["olum"] = len(g.dead_letters)
        rec["tur_sn"] = round(time.time() - tt, 1)
        rec["dugum"] = len(g.status)
        rec["olum_mektubu"] = len(g.dead_letters)
        turlar.append(rec)

        # 7) HER TUR YAZ — cokmede veri kaybi olmasin
        _write(REPORT, TXT, run_id, t0, args.sure, tur, turlar, hatalar,
               sayac, g, pc, DONE=False)
        beat(f"tur {tur} bitti", {"tur_sayisi": tur, "olum": len(g.dead_letters),
                                 "elapsed_sn": round(time.time() - t0, 1)})
        log(f"  [tur {tur} toplam {rec['tur_sn']}sn] "
            f"{sayac['olum']} olum mektubu | {len(turlar)}/{tur} kayit")
        emit("ORCHESTRATOR",
             f"tur {tur} bitti: {rec['tur_sn']}sn  "
             f"{len(g.status)} dugum  {len(g.dead_letters)} olum mektubu",
             "bilgi")

    # --- bitis -----------------------------------------------------------
    _write(REPORT, TXT, run_id, t0, args.sure, tur, turlar, hatalar,
           sayac, g, pc, DONE=True)
    beat("BITTI", {"tur_sayisi": tur, "elapsed_sn": round(time.time() - t0, 1),
                   "hata_sayisi": len(hatalar)})
    log("=" * 68)
    log(f"BITTI: {tur} tur, {(time.time()-t0)/60:.1f} dk, "
        f"{len(hatalar)} hata")
    log(f"rapor: {REPORT}")
    log("=" * 68)
    return 0


# ===========================================================================
def _write(report: Path, txt: Path, run_id: str, t0: float, sure: int,
           tur: int, turlar: list, hatalar: list, sayac: dict,
           g, pc, DONE: bool) -> None:
    el = time.time() - t0
    k = pc.stats()
    o = {
        "run_id": run_id, "sure_dk": sure,
        "elapsed_sn": round(el, 1), "elapsed_dk": round(el / 60, 1),
        "durum": "BITTI" if DONE else "DEVAM",
        "tur_sayisi": tur, "kayitli_tur": len(turlar),
        "sayac": sayac,
        "kernel": {kk: vv for kk, vv in k.items() if kk != "_not"},
        "dugum": len(g.status), "olum_mektubu": len(g.dead_letters),
        "olum_listesi": [list(d) for d in g.dead_letters],
        "durumlar": dict(g.status),
        "hata_sayisi": len(hatalar), "hatalar": hatalar,
        "turlar": turlar,
    }
    report.write_text(json.dumps(o, ensure_ascii=False, indent=2),
                      encoding="utf-8")

    # insan-okunur ozet
    L = []
    L.append("=" * 70)
    L.append(f"REINMANN {sure} DAKIKALIK KOSU — {run_id}")
    L.append(f"durum: {o['durum']}   sure: {o['elapsed_dk']} dk   "
             f"tur: {tur}")
    L.append("=" * 70)
    L.append("")
    L.append("-- SAYACLAR --")
    for kk, vv in sayac.items():
        L.append(f"   {kk:<10} {vv}")
    L.append("")
    L.append("-- CEKIRDEK --")
    for kk, vv in o["kernel"].items():
        L.append(f"   {kk:<22} {vv}")
    L.append(f"   S:KERNEL_CHECKED      "
             f"{sum(1 for v in g.status.values() if v == 'S:KERNEL_CHECKED')}")
    L.append("")
    L.append(f"-- GRAPH --   dugum {len(g.status)}   "
             f"olum mektubu {len(g.dead_letters)}")
    from collections import Counter
    for s_, n in Counter(g.status.values()).most_common():
        L.append(f"   {s_:<22} {n}")
    if g.dead_letters:
        L.append("   olum mektubu detay:")
        for d in list(g.dead_letters)[:8]:
            L.append(f"     {d[1]}")
    L.append("")
    L.append(f"-- TURLAR ({len(turlar)}) --")
    L.append(f"  {'tur':<4}{'gorev':<18}{'mat':<12}{'adv':<8}{'pe':<6}"
             f"{'cekirdek':<14}{'sn':>7}")
    for r in turlar:
        m = r.get("matematikci", {})
        a = r.get("karitici", {})
        p = r.get("kanit_muhendisi", {})
        c = r.get("cekirdek", {})
        L.append(f"  {r['tur']:<4}{r['gorev']:<18}"
                 f"{str(m.get('status','-'))[:11]:<12}"
                 f"{str(a.get('status','-'))[:7]:<8}"
                 f"{str(p.get('status','-'))[:5]:<6}"
                 f"{str(c.get('sinif', r.get('canary',{}).get('sinif','-'))):<14}"
                 f"{r.get('tur_sn',0):>7.0f}")
    L.append("")
    L.append(f"-- HATALAR ({len(hatalar)}) --")
    if hatalar:
        for e in hatalar[:15]:
            L.append(f"   tur {e['tur']} {e['asama']}: {e['hata'][:80]}")
    else:
        L.append("   HIC HATA YOK")
    L.append("")
    txt.write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:  # noqa: BLE001
        # Hicbir sey bu dosyayi sessizce bitirmemeli.
        traceback.print_exc()
        beat("HATA: yakalanmamayan istisna")
        raise SystemExit(0)
