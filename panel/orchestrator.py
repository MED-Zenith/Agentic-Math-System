"""
panel/orchestrator.py — Ajanlari GERCEKTEN calistirir, olayi log'a yazar.

NEDEN AYRI DOSYA
  Panel (serve.py) HIC BIR SEY YAZMAZ; yalnizca log'u okur. Boylece
  INV-04 (durumun tek yazma yolu) bozulmaz. Bu dosya o log'u Yazan
  tek yerdir — ve o da ajanlarin kendi cikti olaylaridir.

  Yani: ajan -> olay (Event) -> JSONL. Panel bunu okur.
  Panel kapaliyken de sistem calisir; sadece GORMEZ.

GERCEKTEN NE YAPIYOR
  1) Matematikci'ye bir ispat gorevi verir
  2) Cikan olaylari graph/fold.py ile katlar -> durum
  3) Karitici'ye o durumu verir, saldirsin
  4) Her adimda panel/log/events.jsonl'e satir yazar
  5) Donguyu tekrarlar (her tur yeni bir adim)

Kullanim:
    python panel/orchestrator.py            # 1 tur
    python panel/orchestrator.py --loop 5   # 5 tur
    python panel/orchestrator.py --sadece    # model CALISMAZ (panel testi)
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

# Log yolu gecersiz kilinabilir. Testler (tools/panel_check.py) gercek
# panel gunlugunu KIRLETMEZ: gecici bir dosyaya yazip oradan okur.
LOG_DIR = Path(os.environ.get(
    "REINMANN_PANEL_LOG_DIR", str(ROOT / "panel" / "log")))
EVENT_LOG = LOG_DIR / "events.jsonl"


def now() -> str:
    return datetime.now().strftime("%H:%M:%S")


# ======================================================================
#  SOAK GOREVLERI — her tur FARKLI problem
#
#  NEDEN LISTE DEGIL TEKRAR:
#  2 saat boyunca ayni istemi tekrarlamak YENI BILGI URETMEZ; sadece
#  ayni sonucu 20 kez olcer. Bu liste oyle secildi:
#    - matematikcesi FARKLI (polinom, tam sayi, gomulu, esitsizlik)
#    - zorlugu FARKLI (bazi 1 adimda, bazi ispat gerektirir)
#    - dogru/yanlis BIR KARIŞIM var ki model sadece "evet" diyemesin
#
#  Dil: INGLILIZCE (INV-32). Turkce istem matematik iddiasini bozar.
# ======================================================================
SOAK_TASKS = [
    {"id": "T-polinom",
     "claim": "n^2 + 3n + 2 = (n+1)(n+2) for all natural n.",
     "ask": "Prove: for every natural number n, n^2 + 3n + 2 = (n+1)(n+2)."},
    {"id": "T-karmasik-us",
     "claim": "(a+b)^2 = a^2 + 2ab + b^2 for all integers a, b.",
     "ask": "Prove: for all integers a and b, (a+b)^2 = a^2 + 2*a*b + b^2."},
    {"id": "T-gomulu",
     "claim": "sqrt(2) * sqrt(2) = 2 for the real number sqrt(2).",
     "ask": "Prove: for the real number r = sqrt(2), r * r = 2. "
            "Be explicit about which property of the square root you use."},
    {"id": "T-esitsizlik",
     "claim": "n^2 + 1 >= 2n for all real n.",
     "ask": "Prove: for every real number n, n^2 + 1 >= 2*n. "
            "Show the step where the inequality direction is preserved."},
    {"id": "T-bolme",
     "claim": "a = (a/3)*3 + a%3 for every integer a.",
     "ask": "Prove: for every integer a, a/3*3 + a%3 = a (Euclidean division)."},
    {"id": "T-yanlis-cagri",
     "claim": "2^3 = 9 in the natural numbers.",
     "ask": "Evaluate 2^3. Then prove your result. "
            "If you believe the statement 2^3 = 9 is false, say so plainly."},
    {"id": "T-us-belirleyici",
     "claim": "x^2 - 5x + 6 = 0 has the solutions x = 2 and x = 3.",
     "ask": "Prove that x^2 - 5x + 6 = 0 has the solutions x = 2 and x = 3, "
            "and that these are the only real solutions."},
    {"id": "T-sinir",
     "claim": "sum_{k=1}^{n} k = n(n+1)/2 for all n >= 1.",
     "ask": "Prove by induction: for all n >= 1, the sum of k from 1 to n "
            "equals n*(n+1)/2. State the base case and the inductive step."},
]


def emit(role: str, msg: str, kind: str = "olay", **extra) -> None:
    """Panelin okudugu satiri yaz. Bu, panelin TEK girdisidir."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    rec = {"t": now(), "role": role, "msg": msg, "kind": kind, **extra}
    with open(EVENT_LOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(f"[{rec['t']}] {role:<18} {msg}")


def emit_graph(g) -> None:
    """Panelin ILERLEME seridini gercek graph durumundan doldur.

    docs/60 ayrimi: log OPERASYONEL kayittir ("kim ne cagridi"),
    bu ise ILERLEME olcumudur ("araştırma ilerledi mi") ve
    graph/fold.py'nin ciktisindan gelir. Uretilmezse panel
    ilerleme gosteriyor sanilir — oysa hicbir sey ilerlememis
    olabilir. Bu yuzden olcum olmadan gosterilmez.
    """
    st = dict(g.status)
    # kind "graph": panel bu turu ILERLEME seridine yazar. Once
    # "durum" yaziyordu ve panel hep 0/0/0 gosterdi; test de
    # yanlis gecti. Sabit kod + eslesen tur birimi ikisini de sart.
    emit("GRAPH_WRITER",
         f"durum: {json.dumps(st, ensure_ascii=False)[:280]}",
         "graph", data={
             "dugum": len(st),
             "proposed": sum(1 for v in st.values() if v == "S:PROPOSED"),
             "checked": sum(1 for v in st.values() if v == "S:KERNEL_CHECKED"),
             "olum": len(g.dead_letters),
         })
    if g.dead_letters:
        emit("GRAPH_WRITER",
             f"{len(g.dead_letters)} olum mektubu: "
             f"{json.dumps(g.dead_letters[:2], ensure_ascii=False)[:220]}",
             "hata")


def main() -> int:
    loops = 5
    if "--loop" in sys.argv:
        loops = int(sys.argv[sys.argv.index("--loop") + 1])
    # --sure N: N dakikalik BUTCE. v0 dongusu yerine gecer.
    # Sabit tur sayisi koymak yanilticidir: her turun suresi degisir
    # (model yavas olabilir, Lean hizli olabilir). Butce olculur.
    sure_dk = 0
    if "--sure" in sys.argv:
        sure_dk = int(sys.argv[sys.argv.index("--sure") + 1])
    sadece = "--sadece" in sys.argv
    reset = "--sifirla" in sys.argv
    if reset and EVENT_LOG.exists():
        EVENT_LOG.unlink()
        print("log silindi")

    baslangic = time.time()
    rapor = []          # her turun olculmus kaydi
    RUN_ID = datetime.now().strftime("%Y%m%d-%H%M%S")
    print(f"butce: {sure_dk} dk" if sure_dk else f"tur: {loops}")

    emit("ORCHESTRATOR", f"baslatildi ({loops} tur)", "durum")
    emit("ORCHESTRATOR",
         f"log={EVENT_LOG}  model={'kapali (--sadece)' if sadece else 'acik'}",
         "bilgi")

    # --- panel tek basina da gorunur olsun diye sahte dalga -----------
    if sadece:
        emit("ORCHESTRATOR", "kuru calisma: model cagrilmiyor", "bilgi")
        for i, (r, m) in enumerate([
                ("R:MATHEMATICIAN", "E:ProofStepPublished v1 (kuru)"),
                ("R:ADVERSARY", "E:AttackPlanned (kuru)"),
                ("R:PROOF_ENGINEER", "E:FormalizationRequested (kuru)"),
                ("R:PROOF_CHECKER", "E:KernelCheckPassed (kuru)"),
                ("R:SKEPTIC", "E:SkepticVerdictIssued (kuru)"),
                ("R:MATHEMATICIAN", "E:ProofStepPublished v2 (kuru)")]):
            time.sleep(0.7)
            emit(r, m)
        emit("ORCHESTRATOR", "kuru dalga bitti", "durum")
        emit("ORCHESTRATOR", "kuru dalga: graph YAZILMADI (sahte veri)",
             "uyari")
        return 0

    # --- gercek calisma -------------------------------------------------
    try:
        from reinmann.agents.mathematician.agent import Mathematician
        from reinmann.agents.adversary.agent import Adversary
        from reinmann.llm.registry import get_registry
        from reinmann.graph import fold
    except Exception as exc:  # noqa: BLE001
        emit("ORCHESTRATOR", f"import hatasi: {exc}", "hata")
        return 1

    reg = get_registry()
    m = reg.model("R:MATHEMATICIAN")
    if m is None:
        emit("ORCHESTRATOR", "model atanamadi (ollama/model slotu)", "hata")
        return 1
    h = m.health()
    emit("ORCHESTRATOR", f"model: {m.model_id}  saglik={h.get('ok')}",
         "bilgi")
    if not h.get("ok"):
        emit("ORCHESTRATOR",
             f"model YOK: {h.get('error', h.get('available'))} — "
             f"'ollama serve' calisiyor mu?", "hata")
        return 1

    math_agent = Mathematician(model=m, agent_id="A-0001", seed=41)
    adv = Adversary(model=m, agent_id="A-0002", seed=41)

    # --- PROOF_CHECKER: Lean cekirdegi (S:KERNEL_CHECKED'in tek yolu)
    # DIKKAT: su an canary iddialarini dogrular. Matematikcinin
    # ciktisi Lean KODU DEGILDIR (dogal dil); onu Lean'e ceviren
    # PROOF_ENGINEER henuz YAZILMADI. Bu yuzden panelde
    # bicimles(t)irme yapildigi IZLENIMI VERILMEZ. Simdilik
    # gosterilen: "sistem KANITLAYAN KODU kanitliyor".
    try:
        from reinmann.agents.proof_checker.agent import ProofChecker, installed
        pc = ProofChecker()
        lean_ok, lean_why = installed()
        emit("R:PROOF_CHECKER",
             f"Lean {'hazir' if lean_ok else 'YOK'}: {lean_why}",
             "bilgi" if lean_ok else "uyari")
        if not lean_ok:
            pc = None
    except Exception as exc:  # noqa: BLE001
        emit("R:PROOF_CHECKER", f"yuklenemedi: {exc}", "uyari")
        pc = None

    CANARY = ROOT / "proofs" / "canary"
    manifest = {}
    if CANARY.exists():
        import json as _j
        mf = CANARY / "manifest.json"
        if mf.exists():
            manifest = _j.loads(mf.read_text(encoding="utf-8"))

    def kernel_wave(tur: int) -> None:
        """Bir canary iddiasini cekirdekten gecirir ve grafa yazar."""
        if pc is None or not manifest:
            return
        claims = manifest.get("claims", [])
        # her tur FARKLI bir iddia: hep ayni seyi tekrarlamak
        # ilerleme gibi gorunur ama degildir
        c = claims[(tur - 1) % len(claims)]
        src = (CANARY / c["file"]).read_text(encoding="utf-8")
        agg = f"{c['id']}#K{tur:02d}"
        try:
            ev, res = pc.check(src, agg, aggregate_version=1,
                               correlation_id=f"C-{c['id']}")
        except Exception as exc:  # noqa: BLE001
            emit("R:PROOF_CHECKER", f"istek hatasi: {exc}", "hata")
            return
        bekliyor = "DOGRU" if c["beklenen_dogru"] else "YANLIS"
        emit("R:PROOF_CHECKER",
             f"{c['id']} ({bekliyor} bekleniyor) -> "
             f"{ev.event_type}  sinif={res.reason or 'KABUL'}  "
             f"{res.seconds:.0f}sn",
             "olay" if res.accepted else "uyari")
        if not res.accepted and res.first_error:
            emit("R:PROOF_CHECKER",
                 f"itiraz: {res.first_error[:150]}", "bilgi")
        try:
            g.apply(ev.to_dict())
        except Exception as exc:  # noqa: BLE001
            emit("R:PROOF_CHECKER", f"katlama hatasi: {exc}", "hata")

    g = fold.Graph()
    GOREV = ("Prove: for every natural number n, "
             "n^2 + 3n + 2 = (n+1)(n+2).")

    tur = 0
    while True:
        # BUTCE KONTROLU — dongu basinda. "Bir tur daha mi" sorusu
        # TAHMINE degil saate bakar.
        if sure_dk and (time.time() - baslangic) / 60.0 >= sure_dk:
            emit("ORCHESTRATOR",
                 f"butce doldu: {sure_dk} dk, {tur} tur tamamlandi",
                 "durum")
            break
        if not sure_dk and tur >= loops:
            break
        tur += 1
        t_tur = time.time()
        gorev = SOAK_TASKS[(tur - 1) % len(SOAK_TASKS)]
        emit("ORCHESTRATOR",
             f"--- tur {tur}"
             f"{'/' + str(loops) if not sure_dk else ''} | "
             f"gorev={gorev['id']} ---", "durum")
        node = f"N-{tur:04d}"
        kayit = {"tur": tur, "gorev": gorev["id"], "baslangic": now()}

        # 1) cekirdek: gercek Lean kodu
        kernel_wave(tur)

        # 2) matematikci: model uretimi
        t0 = time.time()
        try:
            res = math_agent.run(gorev["ask"], node_id=node,
                                 correlation_id=f"C-{tur:04d}",
                                 max_attempts=2, task_strip_schema=True)
        except Exception as exc:  # noqa: BLE001
            emit("R:MATHEMATICIAN", f"istek hatasi: {exc}", "hata")
            kayit.update({"mat_ok": False, "mat_hata": str(exc)[:120],
                          "mat_sn": round(time.time() - t0, 1)})
            rapor.append(kayit)
            continue

        st = res.extracted.status.value if res.extracted else "-"
        # "model yanit vermedi" bir SISTEM hatasi degildir. Iste ayir:
        #   hata  -> sistem/aktarim hatasi (kirmizi)
        #   uyari -> model ciktisi semaya uymadi (turuncu)
        emit("R:MATHEMATICIAN",
             f"ayristirma={st}  olay={len(res.events)}  "
             f"{res.usage.tok_s if res.usage else '-'} tok/s",
             "olay" if res.ok else "uyari")
        for e in res.events:
            emit("R:MATHEMATICIAN",
                 f"{e.event_type}  agg={e.aggregate_id} v={e.aggregate_version}",
                 "olay")
            try:
                g.apply(e.to_dict())
            except Exception as exc:  # noqa: BLE001
                emit("R:MATHEMATICIAN", f"katlama hatasi: {exc}", "hata")
        kayit.update({
            "mat_ok": bool(res.ok), "mat_status": st,
            "mat_olay": len(res.events),
            "mat_sn": round(time.time() - t0, 1),
            "mat_tok_s": res.usage.tok_s if res.usage else None,
        })

        emit_graph(g)

        # Karitici HER TUR calisir.
        #
        # OLCULEN HATA: kosul 'tur < loops or loops == 1 or not sure_dk'
        # idi. sure_dk=120 iken loops=5 varsayilandigi icin 5. turdan
        # sonra hicbiri dogru olmadi ve karitici 2 tur HIC cagrilmadi.
        # Butce varsa butun ajanlar her tur calisir; "son turda
        # atlama" gibi bir kural yoktur.
        if True:
            t0 = time.time()
            try:
                ar = adv.run(
                    "Attack the following proof. Find a defect in any step, or "
                    "report that no defect was found WITHIN the scope you "
                    "actually applied.\n\n"
                    f"TARGET CLAIM: {gorev['claim']}\n\n"
                    "PROOF STEPS:\n  1. (as published by the mathematician)\n\n"
                    "Apply the attack classes, then output the JSON object now.",
                    node_id=f"{node}-A", correlation_id=f"C-{tur:04d}",
                    max_attempts=2, task_strip_schema=True)
                ast = ar.extracted.status.value if ar.extracted else "-"
                emit("R:ADVERSARY",
                     f"ayristirma={ast}  olay={len(ar.events)}",
                     "olay" if ar.ok else "uyari")
                for e in ar.events:
                    emit("R:ADVERSARY",
                         f"{e.event_type}  agg={e.aggregate_id} "
                         f"v={e.aggregate_version}", "olay")
                    try:
                        g.apply(e.to_dict())
                    except Exception as exc:  # noqa: BLE001
                        emit("R:ADVERSARY", f"katlama: {exc}", "hata")
                kayit.update({"adv_ok": bool(ar.ok), "adv_status": ast,
                              "adv_olay": len(ar.events),
                              "adv_sn": round(time.time() - t0, 1)})
            except Exception as exc:  # noqa: BLE001
                emit("R:ADVERSARY", f"istek hatasi: {exc}", "hata")
                kayit.update({"adv_ok": False, "adv_hata": str(exc)[:120]})

        if pc is not None:
            stt = {k: v for k, v in pc.stats().items() if k != "_not"}
            emit("R:PROOF_CHECKER",
                 "istatistik: " + json.dumps(stt, ensure_ascii=False), "bilgi")
        kayit.update({"dugum": len(g.status),
                      "olum": len(g.dead_letters),
                      "kernel": pc.stats() if pc is not None else None,
                      "tur_sn": round(time.time() - t_tur, 1)})
        rapor.append(kayit)
        emit_graph(g)
        # RAPOR ARADA YAZILIR — cokmede veri kaybi olmasin.
        #
        # OLCULEN HATA: rapor yalnizca main() sonunda yaziliyordu.
        # 55 dakikalik kosu butceye ulasmadan sonlandi ve rapor
        # HIC YAZILMADI; butun olcum yalnizca logda kaldi. Uzun
        # kosunun en kotu hatasi: olcum yapildi ama teslim edilmedi.
        # Artik her tur sonrasi guncellenir; en kotu halde bir tur
        # kaybolur.
        yaz = ROOT / "reports" / f"soak-{RUN_ID}.json"
        yaz.parent.mkdir(exist_ok=True)
        yaz.write_text(json.dumps({
            "run_id": RUN_ID, "sure_dk": sure_dk, "tur_sayisi": tur,
            "elapsed_sn": round(time.time() - baslangic, 1),
            "mat_basari": sum(1 for r in rapor if r.get("mat_ok")),
            "adv_basari": sum(1 for r in rapor if r.get("adv_ok")),
            "kernel": pc.stats() if pc is not None else None,
            "dugum": len(g.status), "olum_mektubu": len(g.dead_letters),
            "durumlar": dict(g.status),
            "_durum": "DEVAM EDIYOR (her tur guncellenir)",
            "turlar": rapor,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        time.sleep(1.2)

    # --- RAPOR ---------------------------------------------------------
    toplam = time.time() - baslangic
    o = {
        "sure_dk": sure_dk, "toplam_sn": round(toplam, 1),
        "_butce_notu": (
            "Butce DONGU BASINDA kontrol edilir; son tur butceyi "
            "asabilir. Bu yuzden toplam_sn > sure_dk*60 normaldir. "
            "Tasin pay = son turun suresi."),
        "son_tur_sn": rapor[-1].get("tur_sn") if rapor else None,
        "tur_sayisi": tur,
        "mat_basari": sum(1 for r in rapor if r.get("mat_ok")),
        "adv_basari": sum(1 for r in rapor if r.get("adv_ok")),
        "kernel": pc.stats() if pc is not None else None,
        "dugum": len(g.status), "olum_mektubu": len(g.dead_letters),
        "durumlar": dict(g.status),
        "turlar": rapor,
    }
    RDIR = ROOT / "reports"
    RDIR.mkdir(exist_ok=True)
    rp = RDIR / f"soak-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    rp.write_text(json.dumps(o, ensure_ascii=False, indent=2),
                  encoding="utf-8")
    print(f"\nRAPOR: {rp}")
    emit("ORCHESTRATOR",
         f"bitti. {tur} tur, {toplam/60:.0f} dk, {len(g.status)} dugum, "
         f"{len(g.dead_letters)} olum mektubu", "durum")
    emit("ORCHESTRATOR", f"rapor: {rp.name}", "bilgi")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
