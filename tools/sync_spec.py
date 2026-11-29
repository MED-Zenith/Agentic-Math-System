#!/usr/bin/env python3
"""
sync_spec.py — ölçüm sonuçlarını spec'e TEK NOKTADAN yazar.

SORUN
  tools/bench.py --emit yalnızca `capabilities` altındaki birkaç alanı
  güncelliyordu. `throughput`, `thermal`, `kv_budget` blokları eski modelin
  (3B) verileriyle kalıyordu -> spec içsel olarak TUTARSIZ hale geliyordu:
  sustained_tok_s 5.61 iken prefill_decode_ratio "113" diyordu.

COZUM
  Profildeki TÜM ölçüm alanları tek bir kaynaktan (--measurements dosyası)
  yeniden yazilir. Hiçbir alan elle kalmaz.

Kullanim:
    python tools/sync_spec.py --measurements reports/bench_math-v3.json
    python tools/sync_spec.py --measurements X --check     # sadece tutarlilik kontrolu
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "spec" / "resources.json"

# profile.<yol> <- measurements.<yol>
FIELDS = {
    "capabilities.context_tokens": "context_capacity",
    "capabilities.sustained_tok_s": "sustained_tok_s",
    "capabilities.peak_tok_s": "peak_tok_s",
    "capabilities.prefill_tok_s": "prefill_tok_s",
    "throughput.measured_tok_s.single_slot_peak": "peak_tok_s",
    "throughput.measured_tok_s.single_slot_sustained": "sustained_tok_s",
    "throughput.measured_tok_s.five_slots_aggregate": "concurrency.aggregate_tok_s",
    "throughput.measured_tok_s.five_slots_per_slot": "concurrency.per_slot_tok_s",
    "throughput.measured_tok_s.prefill_prompt_read": "prefill_tok_s",
    "throughput.concurrency_gain": "concurrency_gain",
    "throughput.turns_per_night_8h.estimate": "turns_per_night",
    "thermal.sustained_throttle_ratio": "throttle_ratio",
    "model_groups.0.measured.cold_start_s": "cold_start_s",
}


def dig(obj, path):
    cur = obj
    for p in path.split("."):
        cur = cur[int(p)] if isinstance(cur, list) else cur[p]
    return cur


def put(obj, path, value):
    parts = path.split(".")
    cur = obj
    for p in parts[:-1]:
        cur = cur[int(p)] if isinstance(cur, list) else cur[p]
    last = parts[-1]
    if isinstance(cur, list):
        cur[int(last)] = value
    else:
        cur[last] = value


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--measurements", required=True)
    ap.add_argument("--profile", default="laptop_5700u_32gb_4b")
    ap.add_argument("--check", action="store_true",
                    help="spec'i degistirmeden tutarlilik raporu ver")
    args = ap.parse_args()

    m = json.loads(Path(args.measurements).read_text(encoding="utf-8"))
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    prof = spec["profiles"][args.profile]

    written, skipped = [], []
    for spath, mpath in FIELDS.items():
        try:
            val = dig(m, mpath)
        except (KeyError, IndexError, TypeError):
            skipped.append((spath, mpath))
            continue
        if val is None:
            # Olcum yoksa ALAN SILINMEZ; eski deger korunur.
            # Yazmak yerine atlanir ve rapora dusulur.
            skipped.append((spath, f"{mpath} = null"))
            continue
        try:
            old = dig(prof, spath)
        except (KeyError, IndexError):
            old = None
        if old != val and not args.check:
            put(prof, spath, val)
            written.append((spath, old, val))
        elif old != val:
            written.append((spath, old, val))

    # Cikarimli alanlar — elle yazilamaz, hesaplanir
    if not args.check:
        thr = prof["throughput"]
        mts = thr["measured_tok_s"]
        if mts.get("single_slot_sustained") and mts.get("prefill_prompt_read"):
            thr["prefill_decode_ratio"] = round(
                mts["prefill_prompt_read"] / mts["single_slot_sustained"])
        thr["_measured_model"] = m.get("model", "?")
        thr["_source"] = f"tools/bench.py + tools/sync_spec.py, {m.get('date', '?')}"
        gain = thr.get("concurrency_gain")
        if gain is not None:
            if gain < 0.9:
                v = ("KAYIP. Slot acmak toplam hizi DUSURDU. "
                     "Paralellik burada zarar veriyor; slot sayisi azaltilmali.")
            elif gain < 1.15:
                v = ("ETKISIZ (~1.0x). Slot acmak toplam hizi degistirmedi. "
                     "Tekakis donanimi zaten doymus; slot sayisi yalnizca "
                     "PARALLELLIK kazandirir (dayaniklilik), hiz degil. "
                     "INV-26 gecerli: hiz icin slot acmak yanlis gerekce.")
            elif gain < 2.5:
                v = ("KISMI kazanc. Slot acmak belirli olcude hiz kazandirir; "
                     "5 slot tam 5 kat degildir.")
            else:
                v = ("BELIRGISIZ kazanc. Tekakis donanimi doymuyor; "
                     "bu donanimda slot acmak gercek hiz kazandirir.")
            thr["concurrency_verdict"] = v
        prof["capabilities"]["_measured_with"] = (
            f"{m.get('model','?')} ile OLCULDU "
            f"({m.get('date','?')}). Model degisirse yeniden olc.")
        prof["thermal"]["_measured"] = (
            f"{m.get('model','?')} ile olculdu; throttling bu modele ozgudur.")

        # Turetilmis alanlar — HIC ELLE YAZILMAZ
        sus = mts.get("single_slot_sustained")
        if sus:
            for n in (500, 250):
                thr["turns_per_night_8h"][f"at_{n}_tok"] = int(28800 / (n / sus))
            thr["estimated_tour_seconds"] = {
                "read_4000_write_500": round((500 / sus) + (4000 / mts["prefill_prompt_read"])),
                "basis": f"500 tok uretim / {sus} tok/s + 4000 tok prefill",
            }
        if m.get("ram_gb_used"):
            prof["kv_budget"]["measured_ram_gb"] = m["ram_gb_used"]

    # ---- tutarlilik denetimi ----
    problems = []
    cap = prof["capabilities"]
    thr = prof["throughput"]
    mts = thr["measured_tok_s"]
    if abs(cap["sustained_tok_s"] - mts["single_slot_sustained"]) > 1e-9:
        problems.append("capabilities.sustained_tok_s != throughput.measured_tok_s")
    if abs(cap["peak_tok_s"] - mts["single_slot_peak"]) > 1e-9:
        problems.append("capabilities.peak_tok_s tutarsiz")
    if abs(cap["prefill_tok_s"] - mts["prefill_prompt_read"]) > 1e-9:
        problems.append("capabilities.prefill_tok_s tutarsiz")
    ratio = round(mts["prefill_prompt_read"] / mts["single_slot_sustained"])
    if thr.get("prefill_decode_ratio") != ratio:
        problems.append(f"prefill_decode_ratio {thr.get('prefill_decode_ratio')} "
                        f"!= hesaplanan {ratio}")
    if cap["context_tokens"] != m.get("context_capacity"):
        problems.append("context_tokens tutarsiz")

    print("=" * 66)
    print(f"olcum kaynagi : {args.measurements}")
    print(f"profil        : {args.profile}")
    print(f"model         : {m.get('model')}")
    print(f"tarih         : {m.get('date')}")
    print("=" * 66)
    if written and not args.check:
        print(f"\nyazilan alanlar ({len(written)}):")
        for p, o, v in written:
            print(f"  {p:<48} {o} -> {v}")
    elif args.check:
        print(f"\nkarsilastirilan alan: {len(FIELDS)}, fark: {len(written)}")
        for p, o, v in written:
            print(f"  FARK {p:<44} spec={o} olcum={v}")
    if skipped:
        print(f"\nolcum dosyasinda bulunamayan ({len(skipped)}): "
              f"{[s[1] for s in skipped][:6]}")

    print("\ntutarlilik denetimi:")
    if problems:
        for p in problems:
            print(f"  HATA: {p}")
        if not args.check:
            SPEC.write_text(json.dumps(spec, ensure_ascii=False, indent=2),
                            encoding="utf-8")
        return 1
    print("  tum alanlar tutarli")

    if not args.check:
        SPEC.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nguncellendi: {SPEC}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
