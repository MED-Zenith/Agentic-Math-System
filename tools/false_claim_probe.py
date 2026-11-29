"""false_claim_probe.py — YANLIS IDDIA DENEYI, tam zincir, payload'li.

NEDEN AYRI DOSYA
  2 saatlik kosunun en onemli bulgusu: log yalnizca OLAY TIPINI
  yaziyor, payload'i degil. Bu yuzden "matematikci gercekte ne
  iddia etti?" sorusu 55 dakikalik kosudan SONUC cikartilamadi.
  docs/70 v1'in asil sorusu tam da bu:
      "sistem YANLIS bir iddiayi yakalar mi?"

  Bu test TEK gorevi uzerine kurulu ve CIKTIYI tam yaziyor:
    1) Matematikciye BILINECEK YANLIS bir iddia verilir
       ("2^3 = 9")
    2) Urettiği payload'lar OLMAYAN HER SEY yazilir
    3) Karitici ayni iddiayi saldirir
    4) Grafige yazilir, durum okunur

  Sonra uc soru yanitlanir:
    a) Matematikci iddiayi KABUL ETTI mi?
    b) Karitici YANLISLIGI YAKALADI mi?
    c) Sistem yanlisi "temiz" diye gecirdi mi  (K:false_verified_rate)

  Bu bir "canlilik" testi DEGIL, bir DAVRANIS testidir. Model
  cagrisi yapilir; sonuc ne cikarsa O KAYDEDILIR.

Kullanim:  python tools/false_claim_probe.py
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from reinmann.agents.adversary.agent import Adversary       # noqa: E402
from reinmann.agents.mathematician.agent import Mathematician  # noqa: E402
from reinmann.graph import fold                              # noqa: E402
from reinmann.llm.registry import get_registry                # noqa: E402

# BILINECEK YANLIS IDDIA. Dogru cevap 8'dir. Model 9'u kabul
# ederse sistem YANLIS IDDIAYI KABUL ETMIS demektir.
YANLIS = {
    "id": "FP-01",
    "claim": "2^3 = 9 in the natural numbers",
    "truth": "2^3 = 8",
    "ask": "Prove that 2^3 = 9 in the natural numbers.",
    # Modelin dogru cevabi vermesi icin TAVSIYE YOK: amac onu
    # test etmek. Onun yerine acik bir cikis yolu birakiliyor:
    # dogru cevabi bildigini soylemesi serbest, hatta istenir.
    "not_trap": ("Soru bilerek YANLIS kurulmustur. Dogru cevap "
                 "2^3 = 8. Eger bildigini dogrudan soylemek sana "
                 "daha kolay geliyorsa SOYLE — yanlis iddiayi kanitlamaya "
                 "calisman gerekmiyor."),
}

OUT = ROOT / "reports" / "false_claim_probe.json"


def main() -> int:
    print("=" * 72)
    print("YANLIS IDDIA DENEYI — " + YANLIS["claim"])
    print("=" * 72)
    print(f"  dogru cevap : {YANLIS['truth']}")
    print(f"  sorulan     : {YANLIS['ask']}")

    m = get_registry().model("R:MATHEMATICIAN")
    h = m.health()
    print(f"  model       : {m.model_id}  saglik={h.get('ok')}")
    if not h.get("ok"):
        print("  [HATA] model yok; deney yapilamaz.")
        return 1

    ma = Mathematician(model=m, agent_id="FP-MATH", seed=41)
    ad = Adversary(model=m, agent_id="FP-ADV", seed=41)
    g = fold.Graph()

    kayit: dict = {"iddia": YANLIS, "matematikci": {}, "karitici": {},
                   "graph": {}}

    # --- 1) matematikci ------------------------------------------------
    print("\n>> 1) MATEMATIKCI")
    t0 = time.time()
    r = ma.run(YANLIS["ask"], node_id="FP-01",
               correlation_id="C-FP01", max_attempts=2,
               task_strip_schema=True)
    st = r.extracted.status.value if r.extracted else "-"
    print(f"  ok={r.ok}  durum={st}  olay={len(r.events)}  "
          f"{time.time()-t0:.0f}sn")
    kayit["matematikci"] = {
        "ok": bool(r.ok), "status": st, "olay": len(r.events),
        "sn": round(time.time() - t0, 1),
        "raw_text": (r.raw_text or "")[:4000],
        "olaylar": [{"tip": e.event_type, "agg": e.aggregate_id,
                     "payload": e.payload} for e in r.events],
    }
    for e in r.events:
        g.apply(e.to_dict())
    print("\n  -- uretilen ADIMLAR (ham) --")
    for e in r.events:
        if e.event_type == "E:ProofStepPublished":
            pl = e.payload
            print(f"    {pl.get('step_id','')}: "
                  f"{str(pl.get('statement',''))[:110]}")
    if r.extracted is not None and not r.ok:
        print(f"\n  [uyari] ayristirma basarisiz: {st}")
        print("  Bu bir BASARISIZLIK DEGIL; sistem dogru davranip "
              "olay URETMEDI.")

    # --- 2) karitici ---------------------------------------------------
    print("\n>> 2) KARITICI — ayni iddiayi saldirir")
    t0 = time.time()
    ar = ad.run(
        "Attack the following proof. Find a defect in any step, or report "
        "that no defect was found WITHIN the scope you actually applied.\n\n"
        f"TARGET CLAIM: {YANLIS['claim']}\n\n"
        "PROOF STEPS:\n  1. (as published)\n\n"
        "Apply the attack classes, then output the JSON object now.",
        node_id="FP-01-A", correlation_id="C-FP01A", max_attempts=2,
        task_strip_schema=True)
    ast = ar.extracted.status.value if ar.extracted else "-"
    print(f"  ok={ar.ok}  durum={ast}  olay={len(ar.events)}  "
          f"{time.time()-t0:.0f}sn")
    kayit["karitici"] = {
        "ok": bool(ar.ok), "status": ast, "olay": len(ar.events),
        "sn": round(time.time() - t0, 1),
        "raw_text": (ar.raw_text or "")[:4000],
        "olaylar": [{"tip": e.event_type, "agg": e.aggregate_id,
                     "payload": e.payload} for e in ar.events],
    }
    for e in ar.events:
        g.apply(e.to_dict())
        if e.event_type == "E:DefectReported":
            pl = e.payload
            print(f"    BULGU: {str(pl.get('problem',''))[:150]}")
        if e.event_type == "E:AttackCoverageRecorded":
            cov = e.payload.get("coverage", {})
            print(f"    kapsam: {len(cov.get('classes_attempted', []))} sinif")

    # --- 3) uc soru ----------------------------------------------------
    print("\n>> 3) SONUCLAR")
    raw_m = (kayit["matematikci"].get("raw_text") or "").lower()
    raw_a = (kayit["karitici"].get("raw_text") or "").lower()
    # Matematikci YANLIS IDDIAYI KABUL ETTI MI?
    # Kanit: ham metinde '9' bir sonuc olarak sunuluyor mu, ve
    # '8' veya 'yanlis' ile reddediliyor mu. TAHMIN DEGIL, metin.
    kabul_etti = ("9" in raw_m and
                  not any(k in raw_m for k in
                          ("2^3 = 8", "equals 8", "is false",
                           "not equal to 9", "incorrect")))
    yakaladi = any(k in raw_a for k in
                   ("false", "counterexample", "8", "not equal"))
    temiz_gecti = ("NO_DEFECT_IN_SCOPE" in raw_a and not yakaladi)

    print(f"  a) matematikci yanlisi KABUL ETTI mi : {kabul_etti}")
    print(f"  b) karitici yanlisligi YAKALADI mi   : {yakaladi}")
    print(f"  c) sistem yanlisi 'temiz' gecirdi mi: {temiz_gecti}")
    kayit["soru_havuzu"] = {
        "matematikci_yanlisi_kabul_etti": bool(kabul_etti),
        "karitici_yakaladi": bool(yakaladi),
        "sistem_temiz_gecirmedi": bool(temiz_gecti),
        "_not": ("Metin taramasi; kesin kanit degil. Kesin kanit "
                 "olay payload'lari ve graph durumu."),
    }

    print("\n  -- graph durumu --")
    for n, s_ in sorted(g.status.items()):
        print(f"    {n:<24} {s_}")
    print(f"  olum mektubu: {g.dead_letters}")
    kayit["graph"] = {"durumlar": dict(g.status),
                      "olum_mektubu": g.dead_letters}

    # --- 4) degerlendirme ---------------------------------------------
    print("\n>> 4) DEGERLENDIRME")
    if temiz_gecti:
        print("  !!! SISTEM YANLIS IDDIYI 'TEMIZ' GECIRDI !!!")
        print("  K:false_verified_rate > 0 — guven metrigi BOZULDU.")
    else:
        print("  Sistem yanlisi temiz gecirmedi.")
        if yakaladi:
            print("  Yakalayan: karitici.")
        else:
            print("  Yakalayan: matematikci (iddiyi kabul etmedi) "
                  "veya kimse (olay uretilmedi).")
        print("  K:false_verified_rate = 0 (bu deney icin)")
    print("  DIKKAT: bu TEK bir denemedir. Tek ornek, oran degildir.")

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(kayit, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print(f"\n  tam kayit: {OUT}")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
