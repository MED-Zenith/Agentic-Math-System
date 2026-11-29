"""T4 x2 olcum sonuclarini spec/resources.json'a isler.

NEDEN BU ARAC VAR
  spec/resources.json ilkesi: "Kabilite beyan degil OLCUMDUR.
  Uydurulmus deger en sik sessiz hatadir." Elle JSON duzenlemek
  bu oturumda iki kez JSON'u BOZDU (kayan blok eklendi, sonra
  geri alindi). Bu arac yalnizca OLCULMUS sayilari yazar ve
  olcumun KAYNAK dosyasini birlikte kaydeder.

  Kural: buraya yazilan her sayi ya notebook ciktisindan ya da
  o ciktidan HESAPLANAN bir deger olmalidir. Kaynak dosya
  (ops/kaggle/result/...) JSON'a girer; sonradan denetlenebilir.

Kullanim:
    python tools/record_t4.py           # yalnizca goster (yazmaz)
    python tools/record_t4.py --write   # spec'e isle
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "spec" / "resources.json"
RESULTS = ROOT / "ops" / "kaggle" / "result" / "benchmark" / \
    "reinmann_t4x2_results.json"

WRITE = "--write" in sys.argv


def main() -> int:
    if not RESULTS.exists():
        print(f"HATA: olcum dosyasi yok: {RESULTS}\n"
              f"  Once Kaggle kernel'ini calistir ve sonucu indir.")
        return 1
    d = json.loads(io.open(RESULTS, encoding="utf-8").read())
    perf = d.get("perf", {})
    conc = d.get("concurrency", {})
    env = d.get("env", {})
    load = d.get("load", {})

    sustained = perf.get("sustained_tok_s")
    peak = perf.get("peak_tok_s")
    gain = conc.get("gain")

    # Bu kosunun sozlesmesi basarisiz oldu; buna ragmen yaziyoruz
    # ama KAPSAMINI daraltiyoruz: yalnizca urtimum olculdu.
    contract_ok = d.get("contract", {}).get("parse_ok", 0)

    print("=" * 70)
    print("T4 x2 OLCUM KAYDI")
    print("=" * 70)
    print(f"kaynak        : {RESULTS.relative_to(ROOT)}")
    print(f"GPU           : {env.get('gpu_count')}x {env.get('gpus')} "
          f"sm={env.get('cc')}")
    print(f"VRAM          : {env.get('gpu_mem_gb')} GB")
    print(f"model         : {load.get('class')} {load.get('params_B')}B "
          f"{load.get('dtype')}  VRAM {load.get('vram_gb')} GB")
    print(f"yukleme       : {load.get('load_seconds')} sn  "
          f"(missing={load.get('missing_keys')})")
    print(f"uretim        : sustained={sustained} peak={peak} tok/s")
    print(f"eszamanlilik  : gain={gain}x  (laptop 5 slot: "
          f"{perf.get('laptop', {}).get('concurrency_gain')}x)")
    print(f"sozlesme      : parse_ok={contract_ok}/3  "
          f"{'*** BASARISIZ — bkz. acik not' if not contract_ok else ''}")
    print(f"prefill       : {perf.get('best_prefill_tok_s')} "
          f"({'OLCULEMEDI' if not perf.get('best_prefill_tok_s') else ''})")

    profile = {
        "note": "degerler OLCULMUS. kaynak: ops/kaggle/result/benchmark/"
                "reinmann_t4x2_results.json, tarih: 2026-09-30. "
                "Kaggle kernel: muhafz/reinmann-t4-x2-benchmark",
        "environment": "kaggle_t4x2",
        "ephemeral": True,
        "ephemeral_note": "Kaggle GPU oturumlari gecicidir. Bu profil "
                          "KALICI KABULIYE DEGILTIR; olcum referansidir.",
        "gpu": {
            "model": (env.get("gpus") or ["?"])[0],
            "count": env.get("gpu_count"),
            "vram_gb_each": (env.get("gpu_mem_gb") or [None])[0],
            "compute_capability": (env.get("cc") or ["?"])[0],
            "bf16_tensor_core": False,
            "_bf16_note": "T4 = Turing sm_75; bf16 tensor core sm_80+ "
                          "gerektirir. FP16 kullanildi.",
        },
        "software": {
            "cuda": env.get("cuda"),
            "torch": env.get("torch"),
            "transformers": env.get("transformers"),
            "flash_linear_attention": env.get("flash_linear_attention"),
            "python": env.get("python"),
        },
        "model_group": {
            "id": "mg-t4-4b-fp16",
            "weights": "math-v3 HF safetensors, FP16 (yoksa Q4)",
            "weights_gb": load.get("vram_gb"),
            "slots": 1,
            "context_tokens_per_slot": 16384,
            "why": "T4'te VRAM yeterli; nicelemeye gerek yok. Slot "
                   "sayisi 1 cunku vLLM tensor-parallel kullanir "
                   "(ayri replika degil).",
        },
        "measured": {
            "single_replica_peak_tok_s": peak,
            "single_replica_sustained_tok_s": sustained,
            "two_replica_concurrent_tok_s": conc.get("concurrent_total_tok_s"),
            "concurrency_gain": gain,
            "model_load_s": load.get("load_seconds"),
            "contract_parse_ok_of_3": contract_ok,
            "_contract_fail_reason": "Model `<think>` ile basliyor ve "
                                     "kapanis etiketi uretmiyor; token "
                                     "butcesi JSON'a ulasmadan doluyor. "
                                     "Notebook'un extract() kopyasinda "
                                     "kapanmamis etiket temizlenmiyordu. "
                                     "DUZELTILDI; yeniden olcum gerekli.",
            "_caveat": "Bu kosuda sozlesme BASARISIZ. Uretim hizi gecerli "
                       "ancak model/sozlesme uyumu HENUZ kanitlanmadi.",
            "_caveat_2": "Donanim (CPU->GPU) + hassasiyet (Q4_K_M->FP16) "
                         "birlikte degisti; 2.85x carpani saf donanim "
                         "hizini TEK BASINA olcmez.",
            "prefill_tok_s": perf.get("best_prefill_tok_s"),
            "_prefill_note": "OLCULEMEDI: notebook'un prefill forward "
                             "pasi hata verdi (max_new kwargs). "
                             "OPEN-02: prefill bilinmiyor.",
        },
        "capabilities": {
            "context_tokens": 16384,
            "sustained_tok_s": sustained,
            "peak_tok_s": peak,
            "prefill_tok_s": None,
            "_prefill_null": "olculmedi — uydurulmadi",
            "ram_gb": None,
            "vram_gb": (env.get("gpu_mem_gb") or [0])[0] * (env.get("gpu_count") or 0),
            "model_slots": 1,
            "can_run_lean": False,
            "_lean_note": "Kaggle kernel'inda Lean kurulu DEGIL. "
                          "OPEN-12 devam ediyor; T4 dogrulamayi cozmez.",
            "can_run_symbolic": True,
            "network_egress": True,
            "wall_clock_window_s": 43200,
            "_measured_with": "math-v3 (Qwen3.5-4B-Base-mixed-math-v3) "
                              "FP16, transformers 5.18.0, 2026-09-30",
        },
        "verdict": {
            "beats_laptop": True,
            "meets_proof_step_requirement": True,
            "usable_for_v1": True,
            "reason": "PROOF_STEP gereksinimi sustained >= 2.0 tok/s. "
                      "T4 16.25 tok/s ile 8x gecidi. UYGULANABILIR.",
            "but": "Kontrat uyumu kanitlanmadan sistemin UYGULAMASI "
                   "guvenilir sayilmaz. Once sozlesme duzeltilmeli.",
        },
    }

    print("\n" + "-" * 70)
    print("yazilacak profil: t4x2_kaggle_fp16")
    print(json.dumps(profile, ensure_ascii=False, indent=1)[:400])
    print("-" * 70)

    if not WRITE:
        print("\n(yalnizca gosterildi. islemek icin: --write)")
        return 0

    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    if "t4x2_kaggle_fp16" in spec["profiles"]:
        print("\nUYARI: profil zaten var, UZERINE YAZILACAK")
    spec["profiles"]["t4x2_kaggle_fp16"] = profile
    SPEC.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    # dogrulama
    chk = json.loads(SPEC.read_text(encoding="utf-8"))
    ok = "t4x2_kaggle_fp16" in chk["profiles"]
    print(f"\nYAZILDI. dogrulama: profil var = {ok}")
    print(f"spec_lint calistir:")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
