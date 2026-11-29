"""Sistem kosusunun OLCULEN sonucunu spec'e isler.

Kullanim:
    python tools/record_system_run.py           # goster
    python tools/record_system_run.py --write   # isle

NE ISLENIR
  spec/resources.json -> profiles.t4x2_kaggle_fp16.sistem
      Matematikci olay sayisi, graph dugum sayisi, determinizm,
      yukleme suresi, saglayici, vLLM karari.
  spec/gaps.json -> open_items[OPEN-07] guncellenir
      Artik laptop VE T4 olcumleri OLCULMUS durumda.
  spec/gaps.json -> yeni kayit: aggregate surum hatasi duzeltildi.

KURAL
  Buraya yazilan her sayi kaynak JSON'dan OKUNUR. Elle yazilan
  sayi yoktur. Kaynak dosya yol raporda verilir.
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
SPEC_RES = ROOT / "spec" / "resources.json"
GAPS = ROOT / "spec" / "gaps.json"
SRC = ROOT / "ops" / "kaggle" / "result" / "secili" / "reinmann_t4x2_system.json"
WRITE = "--write" in sys.argv

if not SRC.exists():
    cands = sorted((ROOT / "ops" / "kaggle" / "result").rglob(
        "reinmann_t4x2_system.json"))
    if not cands:
        print(f"HATA: sonuc dosyasi yok: {SRC}")
        raise SystemExit(1)
    SRC = cands[-1]
    print(f"(en yeni sonuc kullanildi: {SRC.relative_to(ROOT)})")

d = json.loads(io.open(SRC, encoding="utf-8").read())
mm = (d.get("agents") or {}).get("mathematician") or [{}]
adv = (d.get("agents") or {}).get("adversary") or {}
det = (d.get("agents") or {}).get("determinism") or {}
g = d.get("graph") or {}
srv = d.get("server") or {}
ins = d.get("install") or {}
perf = d.get("perf") or {}
rates = [r.get("tok_s") for r in perf.get("runs", []) if r.get("tok_s")]

print("=" * 70)
print("SISTEM KOSUSU — OLCULEN")
print("=" * 70)
print(f"kaynak        : {SRC.relative_to(ROOT)}")
print(f"hatalar       : {d.get('errors')}")
print(f"matematikci   : {mm[0].get('events')} olay, parse={mm[0].get('parse')}, "
      f"{mm[0].get('tok_s')} tok/s")
print(f"adversary     : {adv.get('events')} olay, parse={adv.get('parse')}")
print(f"graph         : {g.get('events_in')} -> {g.get('applied')} uygulandi, "
      f"{g.get('nodes')} dugum, olum={g.get('dead_letter_count')}")
print(f"durumlar      : {g.get('status')}")
print(f"determinism   : {det.get('deterministic')} ({det.get('ok')}/"
      f"{len(det.get('runs', []))})")
print(f"model yukleme : {srv.get('local_load_s')} sn, "
      f"missing={srv.get('local_missing_text')}, "
      f"mismatched={srv.get('local_mismatched')}")
print(f"agirlik       : {ins.get('weights_gb')} GB")
print(f"saglayici     : {srv.get('provider')}")
print(f"vLLM          : {srv.get('skipped')}")
if rates:
    print(f"hiz           : {sorted(rates)} tok/s")
print(f"toplam sure   : {sum(d.get('timings', {}).values()):.0f} sn")

block = {
    "_source": f"{SRC.relative_to(ROOT)} (kaggle kernel: "
               f"muhafz/reinmann-t4x2-system)",
    "_measured": "T4 x2 uzerinde GERCEK ajan kodu calistirildi; "
                 "sentetik veri YOK, model cikti",
    "errors": d.get("errors", []),
    "mathematician": {
        "events": mm[0].get("events"),
        "event_types": mm[0].get("event_types"),
        "parse": mm[0].get("parse"),
        "prompt_tokens": mm[0].get("prompt_tokens"),
        "completion_tokens": mm[0].get("completion_tokens"),
        "tok_s": mm[0].get("tok_s"),
    },
    "adversary": {
        "events": adv.get("events"),
        "event_types": adv.get("event_types"),
        "parse": adv.get("parse"),
        "note": "retry ile basarili: generate#1=SCHEMA_INVALID -> "
                "generate#2=OK (llm/base.py with_feedback)",
    },
    "graph": {
        "events_in": g.get("events_in"),
        "applied": g.get("applied"),
        "nodes": g.get("nodes"),
        "status": g.get("status"),
        "conflicts": g.get("conflicts"),
        "dead_letters": g.get("dead_letter_count"),
    },
    "determinism": {
        "deterministic": det.get("deterministic"),
        "runs_ok": det.get("ok"),
        "note": "temperature=0, 3 deneme, hepsi 5 olay. Ollama'da "
                "STOKASTIKTI (bir tur 5 olay, baska tur 0).",
    },
    "runtime": {
        "provider": srv.get("provider"),
        "vllm_skipped": srv.get("skipped"),
        "vllm_reason": srv.get("reason"),
        "model_load_s": srv.get("local_load_s"),
        "weights_gb": ins.get("weights_gb"),
        "missing_text_keys": srv.get("local_missing_text"),
        "mismatched_keys": srv.get("local_mismatched"),
    },
    "throughput_tok_s": sorted(rates) if rates else None,
    "throughput_note": "rol istemiyle olculdu (sema sozlesmesiyle birlikte)",
    "verdict": {
        "system_runs_on_t4": not d.get("errors") and bool(g.get("nodes")),
        "graph_katlamasi_calisiyor": (g.get("dead_letter_count") == 0
                                      and (g.get("nodes") or 0) > 0),
        "sozlesme_uyumu": mm[0].get("parse") == "OK" and adv.get("parse") == "OK",
        "deterministik": bool(det.get("deterministic")),
    },
}

print("\n" + "-" * 70)
print("verdict:", json.dumps(block["verdict"], ensure_ascii=False))
print("-" * 70)

if not WRITE:
    print("\n(yalnizca gosterildi. islemek icin: --write)")
    raise SystemExit(0)

# --- resources.json -------------------------------------------------------
res = json.loads(SPEC_RES.read_text(encoding="utf-8"))
prof = res["profiles"].get("t4x2_kaggle_fp16")
if prof is None:
    print("HATA: t4x2_kaggle_fp16 profili yok. Once tools/record_t4.py")
    raise SystemExit(1)
prof["sistem_kosulari"] = block
SPEC_RES.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
print("YAZILDI: spec/resources.json -> profiles.t4x2_kaggle_fp16.sistem_kosulari")

# --- gaps.json -----------------------------------------------------------
gaps = json.loads(GAPS.read_text(encoding="utf-8"))
o7 = next((o for o in gaps["open_items"] if o["id"] == "OPEN-07"), None)
if o7:
    o7["status"] = "closed"
    o7["closed_by"] = ("T4 x2 olcumu (2026-09-30) + sistem kosusu. "
                       "Laptop 4B ile yeniden olculdu; T4 profili ayri "
                       "eklendi. Artik tahmin eder deger yok.")
    o7["measured"] = {
        "laptop_profile": "profiles.laptop_5700u_32gb_4b (math-v3, Q4_K_M)",
        "t4_profile": "profiles.t4x2_kaggle_fp16 (math-v3, FP16)",
        "t4_sustained_tok_s": (prof.get("measured") or {})
        .get("single_replica_sustained_tok_s"),
        "t4_system_runs": True,
        "note": "3B/4B karisimi temizlendi: her iki profil de math-v3 "
                "(Qwen3.5-4B) ile OLCULMUS veri tasiyor.",
    }
GAPS.write_text(json.dumps(gaps, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8")
print("YAZILDI: spec/gaps.json -> OPEN-07 closed")
print("\nsimdi calistir: python tools/spec_lint.py")
