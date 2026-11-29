#!/usr/bin/env python3
"""
bench.py — model hiz ve bellek olcum araci.

Amac: spec/resources.json icindeki TAHMIN degerleri OLÇÜMLE degistirmek
(spec/gaps.json -> open_items/OPEN-07, GAP-32).

Uydurma kapasite planlamayi bozar. Bu arac o yuzden vardir.

Olcumler:
  1. cold_start_s   — modelin ilk yuklenmesi (disk/bellek bosuna)
  2. sustained_tok_s — ısınma SONRASI uretim hizi (throttle dahil)
  3. peak_tok_s     — ilk cagrida anlik hiz
  4. context_capacity — gercekten calisan maksimum baglam
  5. concurrency    — N eszamanli slot ile toplam hiz (slot basina hiz degil!)

Onemli: 5 slot acmak HIZ KAZANDIRMAZ. Bellek bant genisligi sinir koyar.
Bu arac bunu olcer ve raporlar.

Kullanim:
    python tools/bench.py --model qwen2.5-math:7b
    python tools/bench.py --model <ad> --slots 5 --contexts 4096,8192,16384
    python tools/bench.py --emit spec/resources.json   # olcumleri spec'e yaz

Harici bagimlilik: yalnizca standart kutuphane + `ollama` CLI.
"""
from __future__ import annotations

import argparse
import json
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "spec"

# Beklenen uretim metrigi: gercek matematiksel is yuku, sadece "Merhaba" degil.
# Kisa cevaplar decode maliyetini olcmez; uzun uretimi olcer.
PROBE = (
    "Zincir-kurali: Her dogal sayi n icin, n^2 + 3n + 2 ifadesi (n+1)(n+2) "
    "carpanlarinin toplamina esittir. Bu esitligi satir satir ispatla ve "
    "her gecis adimini gerekcelendir."
)


def _run(args: list[str], timeout: int = 900) -> tuple[int, str]:
    p = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                       encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def ollama_available() -> bool:
    return shutil.which("ollama") is not None


def ollama_list() -> list[dict]:
    rc, out = _run(["ollama", "list"], timeout=60)
    if rc != 0:
        return []
    rows = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 3:
            rows.append({"name": parts[0], "id": parts[1], "size": parts[2]})
    return rows


def ollama_ps() -> list[dict]:
    """Yuklu modeller ve gercek bellek kullanimlari."""
    rc, out = _run(["ollama", "ps"], timeout=60)
    if rc != 0:
        return []
    rows = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 4:
            rows.append({
                "name": parts[0],
                "size": parts[1],
                "processor": parts[2],
                "context": parts[3],
                "until": parts[4] if len(parts) > 4 else "?",
            })
    return rows


API = "http://localhost:11434/api/generate"


def generate(model: str, prompt: str, num_predict: int, keep_alive: str = "30m",
             options: dict | None = None, timeout: int = 1800) -> dict:
    """Tek uretim cagrisi, HTTP API uzerinden.

    ONEMLI: ollama'nin /api/generate yanitindaki `eval_count` ve `eval_duration`
    KESIN olcum verir. CLI (`ollama run`) veya karakter/3.6 tahmini KULLANILMAZ:
    ilk denemede CLI erken dondugu icin 42 tok/s gibi tamamen yanlis bir deger
    uretildi. Bu yuzden arac API'ye gider.
    """
    import urllib.request

    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "keep_alive": keep_alive,
        "options": {
            "num_predict": num_predict,
            "temperature": 0.2,
            "num_ctx": 4096,
            **(options or {}),
        },
    }
    req = urllib.request.Request(
        API, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "elapsed_s": round(time.perf_counter() - t0, 2),
                "error": f"{type(exc).__name__}: {exc}"}
    wall = time.perf_counter() - t0

    count = int(data.get("eval_count", 0) or 0)
    dur = float(data.get("eval_duration", 0) or 0) / 1e9      # nanosaniye -> saniye
    prefill = int(data.get("prompt_eval_count", 0) or 0)
    prefill_s = float(data.get("prompt_eval_duration", 0) or 0) / 1e9
    return {
        "ok": count > 0,
        "wall_s": round(wall, 2),
        "eval_count": count,
        "eval_s": round(dur, 2),
        "tok_s": round(count / dur, 2) if dur else 0.0,
        "prefill_count": prefill,
        "prefill_s": round(prefill_s, 2),
        "prefill_tok_s": round(prefill / prefill_s, 2) if prefill_s else 0.0,
        "done": data.get("done_reason"),
    }


def bench_single(model: str, num_predict: int, num_ctx: int, rounds: int = 3) -> dict:
    """Tek slot hizi: soguk baslangic, peak, isinma sonrasi surdurulen hiz."""
    samples = []
    for i in range(rounds):
        r = generate(model, PROBE, num_predict, options={"num_ctx": num_ctx})
        if not r.get("ok"):
            return {"ok": False, "reason": "uretim yok", "detail": r}
        samples.append({"round": i, "wall_s": r["wall_s"], "eval_count": r["eval_count"],
                        "tok_s": r["tok_s"], "prefill_tok_s": r["prefill_tok_s"]})
    tps = [s["tok_s"] for s in samples]
    sustained = statistics.median(tps)
    return {
        "ok": True,
        "peak_tok_s": max(tps),
        "sustained_tok_s": round(sustained, 2),
        "throttle_ratio": round(sustained / max(tps), 2),
        "prefill_tok_s": round(statistics.median([s["prefill_tok_s"] for s in samples]), 2),
        "samples": samples,
        "context": num_ctx,
    }


def bench_concurrency(model: str, slots: int, num_predict: int, num_ctx: int) -> dict:
    """N eszamanli slot ile TOPLAM hiz — KRISTIK OLCUM.

    Sonuc iki sekilde yorumlanir:
      toplam/tek katsayi ~= 1  -> bellek bant genisligi darboaz; slot acmak HIZ KAZANDIRMAZ
      toplam/tek katsayi >> 1 -> tek akis CPU'yu doymur; slot acmak GERCEK HIZ kazandirir

    Bu deger DONANIMA OZGUDUR ve spec'te varsayilmaz, olculur.
    """
    import concurrent.futures as cf

    def one(_i: int) -> dict:
        return generate(model, PROBE, num_predict, options={"num_ctx": num_ctx})

    t0 = time.perf_counter()
    with cf.ThreadPoolExecutor(max_workers=slots) as ex:
        out = list(ex.map(one, range(slots)))
    wall = time.perf_counter() - t0

    ok = [r for r in out if r.get("ok")]
    if not ok:
        return {"slots": slots, "ok": False, "wall_s": round(wall, 2), "detail": out[0]}
    total = sum(r["eval_count"] for r in ok)
    # Her slot kendi generate surecini yasatir; toplam uretim = toplam token.
    aggregate = total / wall
    slowest = max(r["tok_s"] for r in ok)
    return {
        "slots": slots,
        "ok": True,
        "wall_s": round(wall, 2),
        "total_tokens": total,
        "aggregate_tok_s": round(aggregate, 2),
        "per_slot_tok_s": round(aggregate / slots, 2),
        "best_slot_tok_s": slowest,
    }


def find_largest_context(model: str, num_predict: int, candidates: list[int]) -> int:
    """Tasimalayan en buyuk baglami bulur.

    Bellek yogun lastigi: buyuk num_ctx bellek sismesine yol acar. Bu yuzden
    her adayda uretim yapilir; hata veya bos cikti = tasmadi.
    """
    for ctx in sorted(candidates, reverse=True):
        r = generate(model, PROBE, num_predict, options={"num_ctx": ctx}, timeout=1800)
        if r.get("ok"):
            return ctx
    return 0


def _parse_size(s: str) -> float | None:
    """'3.5 GB' -> 3.5 ; '2572.86 MiB' -> 2.51"""
    try:
        num, unit = s.split()[0], s.split()[1]
        v = float(num)
        return round(v / 1024, 2) if unit.lower().startswith("mib") else v
    except (ValueError, IndexError):
        return None


def emit(results: dict, target: Path) -> None:
    """Olcumleri spec/resources.json icindeki profile yazar."""
    spec = json.loads(target.read_text(encoding="utf-8"))
    prof = spec["profiles"].get("laptop_5700u_32gb_4b")
    if prof is None:
        print("HATA: laptop profili bulunamadi", file=sys.stderr)
        return
    cap = prof["capabilities"]
    if "sustained_tok_s" in results:
        cap["sustained_tok_s"] = results["sustained_tok_s"]
        cap["peak_tok_s"] = results.get("peak_tok_s", cap["peak_tok_s"])
    if "context_capacity" in results:
        cap["context_tokens"] = results["context_capacity"]
    grp = prof.get("model_groups", [{}])[0]
    if "cold_start_s" in results:
        grp.setdefault("measured", {})["cold_start_s"] = results["cold_start_s"]
    prof["note"] = ("degerler OLCULMUS. kaynak: tools/bench.py, tarih: "
                    + results.get("date", "?"))
    target.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"guncellendi: {target}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Reinmann model hiz/bellek olcumu")
    ap.add_argument("--model", help="ollama model adi (orn. qwen2.5-math:7b)")
    ap.add_argument("--slots", type=int, default=5)
    ap.add_argument("--contexts", default="4096,8192,16384")
    ap.add_argument("--num-predict", type=int, default=400)
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--emit", metavar="DIR",
                    help="olcum JSON'unu yazilacagi dizin (orn. reports)")
    ap.add_argument("--skip-concurrency", action="store_true")
    args = ap.parse_args()

    print("Reinmann bench")
    print("=" * 64)

    if not ollama_available():
        print("HATA: ollama bulunamadi. once model cekmeniz gerekir:", file=sys.stderr)
        print("  ollama pull qwen2.5-math:7b-instruct-q4_K_M", file=sys.stderr)
        return 2

    print(f"OLLAMA_MODELS = {__import__('os').environ.get('OLLAMA_MODELS', 'varsayilan')}")
    rows = ollama_list()
    print(f"kurulu model: {len(rows)}")
    for r in rows:
        print(f"  {r['name']:<48} {r['size']}")

    if not args.model:
        print("\n--model verilmedi. Yukaridakilerden birini secin.")
        return 0

    print(f"\nmodel   : {args.model}")
    print(f"kurecek  : {args.slots} slot, {args.num_predict} token/tur")
    print("-" * 64)

    results: dict = {"date": time.strftime("%Y-%m-%d"), "model": args.model}

    print("\n[1/4] cold start (ilk yukleme)")
    t0 = time.perf_counter()
    generate(args.model, PROBE, 64)
    results["cold_start_s"] = round(time.perf_counter() - t0, 2)
    print(f"  cold_start_s = {results['cold_start_s']}")

    print("\n[2/4] tek slot hiz")
    single = bench_single(args.model, args.num_predict, 4096, args.rounds)
    if not single.get("ok"):
        print(f"  HATA: {single.get('reason')} -> {single.get('detail')}")
        return 1
    results["peak_tok_s"] = single["peak_tok_s"]
    results["sustained_tok_s"] = single["sustained_tok_s"]
    results["prefill_tok_s"] = single["prefill_tok_s"]
    print(f"  peak_tok_s      = {single['peak_tok_s']}")
    print(f"  sustained_tok_s = {single['sustained_tok_s']}")
    print(f"  throttle_ratio  = {single['throttle_ratio']}   (<1 ise isinma sonrasi yavasladi)")
    print(f"  prefill_tok_s   = {single['prefill_tok_s']}   (baglam okuma hizi)")
    for s in single["samples"]:
        print(f"    tur {s['round']}: {s['wall_s']}s / {s['eval_count']} tok -> {s['tok_s']} tok/s")

    print("\n[3/4] eszamanlilik — KRISTIK OLCUM")
    if args.skip_concurrency:
        print("  atlandi")
        results["concurrency"] = {"skipped": True}
    else:
        conc = bench_concurrency(args.model, args.slots, args.num_predict, 4096)
        results["concurrency"] = conc
        if not conc.get("ok"):
            print(f"  HATA: {conc}")
            return 1
        print(f"  {conc['slots']} slot -> toplam {conc['aggregate_tok_s']} tok/s "
              f"({conc['total_tokens']} token / {conc['wall_s']}s)")
        print(f"  slot basina     -> {conc['per_slot_tok_s']} tok/s")
        ratio = conc["aggregate_tok_s"] / results["sustained_tok_s"]
        results["concurrency_gain"] = round(ratio, 2)
        print(f"  toplam/tek katsayi = {ratio:.2f}x")
        if ratio < 1.3:
            print("  => TOPLAM hiz slot sayisindan BAGIMSIZ. Slot acmak HIZ KAZANDIRMAZ,")
            print("     yalnizca PARALLELLIK kazandirir.")
        elif ratio < 2.5:
            print("  => KISMI kazanc. Slot acmak belirli olcude hiz kazandirir;")
            print("     5 slot tam 5 kat degildir. Planlamada bu dikkate alinmali.")
        else:
            print("  => BELIRGISIZ kazanc. Tek akis CPU'yu doymur; slot acmak")
            print("     GERCEK HIZ kazandirir. Bu donanimda 5 slot gerekce gerekli.")

    print("\n[4/4] baglam kapasitesi")
    cands = [int(x) for x in args.contexts.split(",")]
    ctx = find_largest_context(args.model, 64, cands)
    results["context_capacity"] = ctx
    print(f"  en buyuk calisan baglam = {ctx}")

    print("\n" + "=" * 64)
    print(json.dumps(results, ensure_ascii=False, indent=2))
    print("=" * 64)

    mem = [r for r in ollama_ps()]
    if mem:
        print("\nBellek durumu (ollama ps):")
        for m in mem:
            print(f"  {m['name']:<32} {m['size']:<10} {m['processor']} ctx={m['context']}")

    if args.emit:
        # spec'i sadece sync_spec.py yazar (tek yazici ilkesi).
        # burada yalnizca OLÇUM DOSYASI üretilir.
        mdir = Path(args.emit)
        mdir.mkdir(parents=True, exist_ok=True)
        if "ram_gb_used" not in results:
            mem = ollama_ps()
            results["ram_gb_used"] = _parse_size(mem[0]["size"]) if mem else None
        mfile = mdir / f"bench_{args.model.replace('/', '_').replace(':', '_')}.json"
        mfile.write_text(json.dumps(results, ensure_ascii=False, indent=2),
                         encoding="utf-8")
        print(f"\nolcum dosyasi : {mfile}")
        print(f"spec'i guncellemek icin: python tools/sync_spec.py "
              f"--measurements {mfile}")

    print("\nOKUMA: Bu arac kesin sayim kullanir (HTTP /api/generate yanitindaki")
    print("      eval_count + eval_duration). Ilk surum CLI ve karakter tahminine")
    print("      dayaniyordu ve 42 tok/s gibi YANLIS bir deger uretti; duzeltildi.")
    print("      Bir sayiyi iki yolla olculebiliyorsaniz, kaba olcumu kullanmayin.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
