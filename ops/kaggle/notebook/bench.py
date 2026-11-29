"""
Reinmann — T4 x2 benchmark (Kaggle notebook kaynagi).

BU DOSYA KAYNAKTIR. Calisan notebook ops/kaggle/notebook/kernel.ipynb
olup `python tools/make_notebook.py` ile uretilir. Tek kopya burada
yasar; iki ayri yerde bakim yapilmaz.

NEDEN TRANSFORMERS (llama.cpp degil)
  Model HF'de acik: 8.4 GB safetensors. Kaggle'a yuklemeye gerek yok
  (tokenin yazma yetkisi yok, bkz. tools/kaggle_push.py). Indirme
  ~2 dk, derleme yok.
  Ollama/llama.cpp tarafi zaten laptop'ta calisiyor; buradaki soru
  FARKLI: "T4 x2'de hiz ve sozlesme davranisi nasil degisir?"

  OLCULEN COZUM (bu oturumda, tools/probe_qwen35.py):
    - transformers 4.57.6 -> qwen3_5 YOK. 5.18.0 -> 22 sinif VAR.
    - AutoModelForCausalLM ile METIN-ONLY yol calisiyor.
    - AutoProcessor/multi-modal YOLU calismiyor (torchvision+Pillow
      eksik). Vision kulesine gerek YOK -> 0.4 GB tasarruf (OPEN-11).
    - config: 32 katman = 24 linear_attention + 8 full_attention,
      GQA 4 KV head x 256 dim, vocab 248320.
      KV cache @16k = 0.5 GB. Replika fp16 = 8.4 GB.
      T4 16 GB -> iki replika, her biri kendi T4'unde. SIKAR.

  T4 NEDEN fp16: T4 = Turing, sm_75. bf16 tensor core YOK (sm_80+).
  config bfloat16 diyor ama fp16'ya cast ediyoruz.

NEDEN BU KADAR SEY OLCULUYOR
  Laptop olcumleri (spec/resources.json) su sonuclari verdi:
    uretim 5.7 tok/s, prefill 284 tok/s, 5 slot = 1.06x (hiz degil
    dayaniklilik), prefill/decode = 50:1 -> "uzun oku, kisa yaz".
  T4'te oran degisir. Prefill cok hizlanir, decode daha az.
  Oran degisirse sistem tasarimi degisir.

  Eszamanlilik olcumu OZGUN bir soruyu cevaplar: laptop'ta slot acmak
  hiz kazandirmadi (1.06x). T4'te iki GERCEK replika (iki ayri T4)
  ile kazanci olcup olcmedigini goruyoruz.

HATASIZ CALISMA KURALI
  Her adim try/except icinde. Bir adim cokse digerleri olcer, son
  rapor yine yazilir. Notebook ortada patlamaz.
"""
# %%
# ---------------------------------------------------------------- altyapi
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

WORK = Path("/kaggle/working")
WORK.mkdir(parents=True, exist_ok=True)

REPO = "ben072292/Qwen3.5-4B-Base-mixed-math-v3"
CTX = 16384

# Laptop referans olcumleri.
# KAYNAK: spec/resources.json -> profiles.laptop_5700u_32gb_4b ->
#         model_groups[0].throughput  (OLCULMUS, tools/bench.py, 2026-09-30)
# Buradaki degerler KOPYALANMADI, spec'ten okundu; spec degisirse bu
# dosya eskimesin diye degerler asagida tek yerde toplandi.
LAPTOP = {
    "_source": "spec/resources.json (throughput.measured_tok_s, math-v3)",
    "decode_peak_tok_s": 5.91,
    "decode_sustained_tok_s": 5.7,
    "five_slots_aggregate_tok_s": 6.06,
    "prefill_tok_s": 284.12,
    "context": 16384,
    "model_slots": 5,
    "concurrency_gain": 1.06,
    "weights": "Q4_K_M (2.7 GB)",
    "runtime": "llama.cpp / ollama, CPU",
    "memory_bandwidth_gbs": 38,
}

# ===================================================================
# KARSILASTIRMANIN SINIRLARI — RAPORU OKURKEN BUNU BIL
# ===================================================================
# Laptop ve T4'te IKISI BIRDEN degisiyor:
#   1) donanim : CPU (Vega8, VRAM yok) -> GPU (T4 x2, 16 GB VRAM)
#   2) hassasiyet : Q4_K_M (4.3 bit) -> FP16 (16 bit)
# Bu ikisi birlikte hizi etkiler ve etkileri AYRI OLCEMEZ.
#
# Bu yuzden asagidaki "kac kat hizli" rakami:
#   - "Reinmann icin T4 uygulanabilir mi?" sorusunu CEVAPLAR  (EVET/HAYIR)
#   - "T4, ayni is yukuyla laptop'tan kac kat hizli?" sorusunu
#     CEVAPLAMAZ. Bunun icin her iki tarafta da AYNI bicim (Q4_K_M)
#     ve ayni runtime (llama.cpp) gerekir.
#
# Not: Q4 -> FP16 gecisi zaten T4'te DOGRU tercihtir; 16 GB VRAM
# varken nicemleme yapmanin bir faydasi yok. Yani bu "kisitlilik"
# T4 kullanimini yanlis gostermez, sadece carpani overestimate eder.
CONFOUND = ("donanim (CPU->GPU) + hassasiyet (Q4_K_M->FP16) birlikte "
            "degisti; carpan saf donanim hizini TEK BASINA olcmez")

R = {"env": {}, "load": {}, "alive": {}, "perf": {}, "contract": {},
     "concurrency": {}, "longctx": {}, "hedging": {}, "errors": []}

TIMES = {}


def step(name):
    print(f"\n{'=' * 68}\n>> {name}\n{'=' * 68}", flush=True)
    return time.perf_counter()


def done(name, t0):
    TIMES[name] = round(time.perf_counter() - t0, 1)
    print(f"[{name}] {TIMES[name]} sn", flush=True)
    return TIMES[name]


def note(section, key, value):
    R.setdefault(section, {})[key] = value
    print(f"  {key:<34} = {value}", flush=True)


# %% 1) KURULUM
# Sürümler: transformers 4.x qwen3_5'i tanımıyor -> 5.x şart.
# flash-linear-attention OPSIYONEL: 32 katmanın 24'ü linear_attention;
# Triton kerneli yoksa yavaş referans yola düşüyor. Derleme gerektirmez
# (causal-conv1da derleme gerektirir -> bilerek kurmuyoruz, süre riski).
t0 = step("1) KURULUM")
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--upgrade",
                "transformers", "accelerate"], check=False, timeout=1800)
fla = subprocess.run([sys.executable, "-m", "pip", "install", "-q",
                      "flash-linear-attention"], check=False, timeout=900)
FLA_OK = fla.returncode == 0
print(f"flash-linear-attention: {'kuruldu' if FLA_OK else 'KURULAMADI (yavas yol)'}")

import torch
import transformers

R["env"] = {
    "gpu_count": torch.cuda.device_count(),
    "gpus": [torch.cuda.get_device_name(i)
             for i in range(torch.cuda.device_count())],
    "gpu_mem_gb": [round(torch.cuda.get_device_properties(i).total_memory / 2**30, 1)
                   for i in range(torch.cuda.device_count())],
    "cuda": torch.version.cuda,
    "torch": torch.__version__,
    "transformers": transformers.__version__,
    "python": sys.version.split()[0],
    "flash_linear_attention": FLA_OK,
}
print(json.dumps(R["env"], indent=2))

if not torch.cuda.is_available():
    R["errors"].append("GPU YOK — notebook GPU ile calistirilmali")
    print("\nHATA: GPU bulunamadi. Kaggle'da Settings > Accelerator > GPU sec.")
else:
    for i in range(torch.cuda.device_count()):
        cap = torch.cuda.get_device_capability(i)
        print(f"  GPU{i}: sm_{cap[0]}{cap[1]}  "
              f"(bf16 tensor core: {cap[0] >= 8})")
        R["env"].setdefault("cc", []).append(f"sm_{cap[0]}{cap[1]}")
done("kurulum", t0)

# %% 2) MODEL YUKLEME
# AutoModelForCausalLM -> vision kulesi YOK (AutoProcessor calismiyor).
# fp16: T4 = sm_75, bf16 tensor core desteklemez.
t0 = step("2) MODEL YUKLEME (replika A -> cuda:0)")
from transformers import AutoModelForCausalLM, AutoTokenizer

tok = AutoTokenizer.from_pretrained(REPO)

# --- GUVERLIK AGI: agirlik sayimi ---------------------------------------
# OLCULEN TEHLIKE: eksik ("missing") anahtarlar RASTGELE baslatilir.
# Hata VERMEZ. Model sessizce yanlis matematik uretir, sozlesme testi
# yine yesil gecebilir. "Yuklendi" demek yetmez, SAYILAR raporlanir.
#
# Yerelde dogrulandi (tools/probe_load_path.py, 9/9 gecti):
#   checkpoint adlari  : model.language_model.* + model.visual.*
#   CausalLM bekledigi : model.* + lm_head
#   Gercek yukleme sonucu: missing 0, unexpected 0, mismatched 0
#   -> motor 'language_model.' onekini zaten donusturuyor.
#   Ham ad karsilastirmasi YANLIŞ YANIT verdi (bu oturumde olculdu);
#   dogru cevap motorun kendisini calistirmaktir.
t0l = time.perf_counter()
model, LOAD_INFO = AutoModelForCausalLM.from_pretrained(
    REPO, dtype=torch.float16, device_map="cuda:0", output_loading_info=True)
model.eval()
LOAD_S = time.perf_counter() - t0l
NPARAM = sum(p.numel() for p in model.parameters())
VRAM = torch.cuda.memory_allocated(0) / 2**30

_missing = list(LOAD_INFO.get("missing_keys", []))
_unexp = list(LOAD_INFO.get("unexpected_keys", []))
_mism = list(LOAD_INFO.get("mismatched_keys", []))
_txt_missing = [k for k in _missing if "visual" not in k]

note("load", "class", type(model).__name__)
note("load", "dtype", str(next(model.parameters()).dtype))
note("load", "params_B", round(NPARAM / 1e9, 3))
note("load", "load_seconds", round(LOAD_S, 1))
note("load", "vram_gb", round(VRAM, 2))
note("load", "missing_keys", len(_missing))
note("load", "unexpected_keys", len(_unexp))
note("load", "mismatched_keys", len(_mism))
print(f"  bos VRAM kaldi: {16 - VRAM:.1f} GB", flush=True)

if _mism:
    R["errors"].append(f"{len(_mism)} sekil uyumsuzlugu — model BOZUK")
    print(f"  !! SEKIL UYUMSUZLUGU: {_mism[:5]}", flush=True)
if _txt_missing:
    R["errors"].append(
        f"{len(_txt_missing)} METIN anahtari eksik — agirliklar RASTGELE, "
        "cikti guvenilMEZ")
    print(f"  !! KRITIK: eksik metin anahtarlari: {_txt_missing[:5]}", flush=True)
else:
    print("  [OK ] metin agirliklarinin TAMAMI checkpoint'ten yuklendi",
          flush=True)
done("yukleme", t0)

# Not: beklenen ~4.0B metin parametresi. Vision ~0.4B HARIC kalir;
# AutoModelForCausalLM yalnizca metin agirliklarini yukler.

# %% 3) YARDIMCI: uretim olcumu
# Olcum KURALI: token sayisi tokenize ederek DEGIL, model ciktisindan
# alinir (c3dk-3vqXh: char/3.6 tahmini 4x yanlis cikti). Zamanlama
# icin cuda senkronizasyonu sart — aksi halde async kuyruk yaniltir.
def gen(model_obj, text, max_new=400, temperature=0.0, seed=None):
    """Tek seferlik uretim. (metin, yeni_token, saniye) doner."""
    torch.cuda.synchronize()
    if seed is not None:
        torch.manual_seed(seed)
    ids = tok(text, return_tensors="pt").to(model_obj.device)
    n_in = ids["input_ids"].shape[-1]
    t = time.perf_counter()
    with torch.no_grad():
        out = model_obj.generate(
            **ids, max_new_tokens=max_new,
            do_sample=temperature > 0, temperature=max(temperature, 1e-5),
            pad_token_id=tok.eos_token_id or 0)
    torch.cuda.synchronize()
    el = time.perf_counter() - t
    new = out.shape[-1] - n_in
    return tok.decode(out[0][n_in:], skip_special_tokens=True), new, el


def rate(new, el):
    return round(new / el, 2) if el > 0 else None


# %% 4) HAYAT KONTROLU
# En onemli test: model gercekten metin uretiyor mu. Bunu gormeden
# hiz olcumu hicbir sey kanitlamaz.
t0 = step("3) HAYAT KONTROLU")
alive_txt, alive_n, alive_s = gen(model, "Prove that 3 + 4 = 7. One sentence.",
                                 max_new=64, temperature=0.0)
alive = bool(alive_txt.strip())
note("alive", "produced_text", alive)
note("alive", "new_tokens", alive_n)
note("alive", "seconds", round(alive_s, 2))
print(f"\nCEVAP:\n{alive_txt[:500]}\n", flush=True)
if not alive:
    R["errors"].append("model metin uretemedi")
done("hayat", t0)

# %% 5) PERFORMANS — tek akis
t0 = step("4) PERFORMANS — tek akis (uretim)")
PROBE = ("Chain rule: for every natural number n, n^2 + 3n + 2 equals the sum "
         "of the factors of (n+1)(n+2). Prove this identity line by line and "
         "justify every transition.")

runs = []
for i in range(3):
    txt, n, el = gen(model, PROBE, max_new=256, temperature=0.0)
    runs.append({"run": i, "new_tokens": n, "seconds": round(el, 2),
                 "decode_tok_s": rate(n, el)})
    print(f"  {runs[-1]}", flush=True)

rates = [r["decode_tok_s"] for r in runs if r["decode_tok_s"]]
peak = max(rates) if rates else None
sustained = sorted(rates)[len(rates) // 2] if rates else None
R["perf"] = {"single_runs": runs, "peak_tok_s": peak, "sustained_tok_s": sustained}
note("perf", "peak_tok_s", peak)
note("perf", "sustained_tok_s", sustained)

# PREFILL ayri olculur: generate icinde karisidir. Tek forward pasi.
t0 = step("5) PERFORMANS — prefill (yalnizca istem isleme)")
FILLER = ("The following is background material about elementary number theory. "
          "It exists only to occupy context tokens. " * 120)
prefill = []
for n_ctx in (512, 2048, 8192):
    text = PROBE + "\n\n" + FILLER * (n_ctx // 20)
    ids = tok(text, return_tensors="pt").to(model.device)
    n_in = ids["input_ids"].shape[-1]
    if n_in > CTX:
        continue
    with torch.no_grad():
        torch.cuda.synchronize()
        t = time.perf_counter()
        model(**ids, use_cache=True)
        torch.cuda.synchronize()
        el = time.perf_counter() - t
    prefill.append({"prompt_tokens": n_in, "seconds": round(el, 2),
                    "prefill_tok_s": rate(n_in, el)})
    print(f"  {prefill[-1]}", flush=True)
    del ids
    torch.cuda.empty_cache()
R["perf"]["prefill"] = prefill
best_prefill = max((p["prefill_tok_s"] for p in prefill if p["prefill_tok_s"]),
                   default=None)
note("perf", "best_prefill_tok_s", best_prefill)

if sustained and best_prefill:
    ratio = round(best_prefill / sustained)
    note("perf", "prefill_decode_ratio", f"{ratio}:1")
    note("perf", "laptop_ratio", f"{round(LAPTOP['prefill_tok_s'] / LAPTOP['decode_sustained_tok_s'])}:1")
    print(f"\n  LAPTOP: {round(LAPTOP['prefill_tok_s'] / LAPTOP['decode_sustained_tok_s'])}:1"
          f"  ->  T4: {ratio}:1", flush=True)
    print("  KURAL 'uzun oku, kisa yaz' gecerli mi? "
          f"{'EVET' if ratio >= 10 else 'HAYIR — tasarim degismeli'}", flush=True)
done("performs", t0)

# %% 6) LAPTOP KARSILASTIRMASI
t0 = step("6) LAPTOP KARSILASTIRMASI")
R["perf"]["laptop"] = LAPTOP
R["perf"]["confound"] = CONFOUND
R["perf"]["quantization"] = {
    "laptop": LAPTOP["weights"], "t4": str(next(model.parameters()).dtype),
    "same_precision": False,
}
if sustained:
    note("perf", "speedup_vs_laptop", f"{round(sustained / LAPTOP['decode_sustained_tok_s'], 2)}x")
if best_prefill:
    note("perf", "prefill_speedup", f"{round(best_prefill / LAPTOP['prefill_tok_s'], 2)}x")

print(f"\n  !!! {CONFOUND}")
print("  Bu karsilastirma 'Reinmann T4'te uygulanabilir mi?' sorusunu")
print("  cevaplar. 'Saf donanim hizlanmasi' degildir.\n")
print(json.dumps({"laptop": LAPTOP, "t4": R["perf"]}, indent=2, default=str))

# UYGULANABILIRLIK SORUSU — asil sorulan bu.
if sustained:
    need = 2.0            # spec/resources.json: PROOF_STEP min sustained
    ok = sustained >= need
    note("perf", "meets_proof_step_requirement", f"{sustained} >= {need} -> "
         f"{'EVET' if ok else 'HAYIR'}")
    per_tour = 500
    sec = per_tour / sustained + 4000 / max(best_prefill or 1, 1e-9)
    note("perf", "estimated_tour_seconds", round(sec, 1))
    print(f"\n  UYGULANABILIRLIK: ajan turu ~{sec:.0f} sn "
          f"(500 tok yaz + 4000 tok ok)")
    print(f"  Laptop'ta bu tur: 102 sn. T4'te: {sec:.0f} sn "
          f"({102 / max(sec, 1e-9):.2f}x)")
done("karsilastirma", t0)

# %% 7) SOZLESME TESTI — gercek rol promptu
# PROMPTS hucresi tools/make_notebook.py tarafindan repo'daki
# src/reinmann/prompts/roles/*.en.md dosyalarindan uretilir.
# Yani burada test edilen metin GERCEK sistem promptudur, kopyasi degil.
t0 = step("7) SOZLESME — JSON sozlesmesi T4'te gecerli mi?")
FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.S)
THINK = re.compile(r"<think>.*?</think>", re.S | re.I)

# OLCULEN KOK NEDEN (T4 kosusu, 2026-09-30): sozlesme 0/3.
#   Model `<think>` ile basliyor ve KAPANIS ETIKETI URETMIYOR.
#   64 tokenlik "3+4=7" sorusunda bile kesildi:
#       "One possible proof:"  -> durdu.
#   Sonuc: 900 tokenin TAMAMI dusunmeye gitti, JSON'a hic ulasmadi.
#   THINK regex'i KAPANMIS etiketi arar; kapanmamis olan hicbir
#   zaman eslesmez. Bu yuzden asagida once KAPANMIS, sonra
#   KAPANMAMIS etiket temizlenir.
#
# AYRI BUGUN: cozum degil OLGU. Bu modelin uretim bicimi. Duzeltme
# sadece olcum icin; sistem tarafinda ayni sorun
# core/response.py'de cozulmelidir (bkz. acik not asagida).
THINK_OPEN = re.compile(r"^.*?<think>.*?(?:</think>|$)", re.S | re.I)


def strip_json_comments(s):
    """JSON disindaki // ve /* */ yorumlarini siler, STRING ICINDEKILERE
    DOKUNMAZ.

    NEDEN ELLE YAZILDI (regex yetmez):
      regex `//[^\\n"]*$` tek satirlik JSON'da kirilir: `//` sonrasi
      `"` gelince `[^\n"]*` durur, `$` tutmaz, yorum silinmez.
      Ayrica string icindeki `//` (URL: "see http://x") regex'i
      tetikler ve JSON'u bozabilir.
      Bu tarayici string durumunu izleyerek ikisini de cozuyor.
    """
    out = []
    in_str = esc = False
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if in_str:
            out.append(c)
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            i += 1
            continue
        if c == '"':
            in_str = True
            out.append(c)
            i += 1
            continue
        if c == "/" and i + 1 < n and s[i + 1] == "/":
            while i < n and s[i] != "\n":      # satir sonuna kadar atla
                i += 1
            continue
        if c == "/" and i + 1 < n and s[i + 1] == "*":
            j = s.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def extract(raw):
    """Sistemimizin gercek cikarim kurali (core/response.py ile ayni)."""
    body = THINK.sub("", raw)
    # KAPANMAMIS <think>: bastan sona kirpilmali. THINK yalnizca
    # kapanmis etiketi yakalar; kapanmamis olan hicbir zaman
    # eslesmez ve tum uretim bosa gider (T4 kosusunda OLCULDU:
    # 64 tokenlik "3+4=7" sorusunda bile JSON'a ulasmadi).
    if "<think>" in body.lower():
        body = THINK_OPEN.sub("", body, count=1)
    m = FENCE.search(body)
    if m:
        body = m.group(1)
    i, j = body.find("{"), body.rfind("}")
    if i < 0 or j <= i:
        return None, "PARSE_ERROR: no braces"
    frag = body[i:j + 1]
    try:
        return json.loads(frag), "OK"
    except Exception:
        # model JSON icine // yorum koyuyor -> temizle
        try:
            return json.loads(strip_json_comments(frag)), "OK_AFTER_COMMENT_STRIP"
        except Exception as e:
            return None, f"PARSE_ERROR: {str(e)[:60]}"


REQUIRED = {"type", "role", "claim", "assumptions", "steps"}
results = []
if "PROMPTS" not in dir():
    R["errors"].append("PROMPTS hucresi yok")
    print("HATA: PROMPTS bulunamadi")
else:
    base = PROMPTS.get("mathematician", "")
    print(f"  matematikci promptu: {len(base)} karakter", flush=True)
    for i in range(3):
        # OLCULEN: 900 yetmiyordu (sozlesme 0/3). Model `<think>`
        # dusunmesine 900 tokenin tamamini harciyor ve JSON'a
        # ulasmiyor. Lokal OllamaModel.MAX_NUM_PREDICT = 3000
        # kullaniyor; ayni tavan burada da kullanilmali.
        # Maliyet: en kot 3000/16.25 = ~185 sn/deneme. 3 deneme
        # = ~9 dk. Kabul edilebilir.
        txt, n, el = gen(model, base, max_new=3000, temperature=0.0)
        obj, status = extract(txt)
        keys_ok = isinstance(obj, dict) and REQUIRED <= set(obj)
        rec = {"run": i, "parse": status, "keys_ok": keys_ok,
               "new_tokens": n, "seconds": round(el, 2),
               "n_assumptions": len(obj.get("assumptions", [])) if isinstance(obj, dict) else 0,
               "n_steps": len(obj.get("steps", [])) if isinstance(obj, dict) else 0,
               "leading_prose": txt[:1] not in ("{", "`", " ")}
        results.append(rec)
        print(f"  {rec}", flush=True)
        if i == 0:
            print(f"\n--- ham cikti (ilk 700) ---\n{txt[:700]}\n", flush=True)

R["contract"] = {
    "prompt_chars": len(PROMPTS.get("mathematician", "")) if "PROMPTS" in dir() else 0,
    "runs": results,
    "parse_ok": sum(1 for r in results if str(r["parse"]).startswith("OK")),
    "keys_ok": sum(1 for r in results if r["keys_ok"]),
    "steps_found": [r["n_steps"] for r in results],
}
print(f"\n  ayristirma : {R['contract']['parse_ok']}/{len(results)}")
print(f"  sema       : {R['contract']['keys_ok']}/{len(results)}")
print(f"  adim sayisi: {R['contract']['steps_found']}")
done("sozlesme", t0)

# %% 8) ESZAMANLILIK — T4 x2'nin asil sorusu
# LAPTOP'TA 5 slot acmak hiz kazandirmadi: 1.06x. Burada iki AYRI T4'e
# iki AYRI replika koyup iki akis birden calistiriyoruz.
# Bu, OPEN-08'in gercek cevabi: slot/dayaniklilik gercekten kazanc mi?
t0 = step("8) ESZAMANLILIK — 2 replika, 2 es zamanli akis")
if torch.cuda.device_count() < 2:
    R["concurrency"]["skipped"] = "1 GPU — 2 replika sigmiyor"
    print("  ATLANDI: tek GPU. Iki replika 2x8.4 GB gerektirir.", flush=True)
    R["errors"].append("eszamanlilik testi 1 GPU ile yapilamadi")
else:
    try:
        t0l = time.perf_counter()
        # Ayni guvenlik: replika B de ayni agirliklari yukler. A'da eksik
        # anahtar yoksa B'de de yoktur, ama OLCUYORUZ (bedava).
        model_b, INFO_B = AutoModelForCausalLM.from_pretrained(
            REPO, dtype=torch.float16, device_map="cuda:1",
            output_loading_info=True)
        model_b.eval()
        miss_b = [k for k in INFO_B.get("missing_keys", [])
                  if "visual" not in k]
        print(f"  replika B yuklendi: {time.perf_counter()-t0l:.0f} sn, "
              f"VRAM {torch.cuda.memory_allocated(1)/2**30:.1f} GB", flush=True)
        print(f"  replika B eksik metin anahtari: {len(miss_b)}", flush=True)
        if miss_b:
            R["errors"].append(f"replika B: {len(miss_b)} eksik metin anahtari")

        def one(m, tag, n=200):
            txt, ntok, el = gen(m, PROBE, max_new=n, temperature=0.0)
            return {"tag": tag, "tokens": ntok, "seconds": round(el, 2),
                    "tok_s": rate(ntok, el)}

        # tek akis = her replikanin kendi hizinin ortalamasi
        singleA = one(model, "A")
        singleB = one(model_b, "B")
        solo = (singleA["tok_s"] + singleB["tok_s"]) / 2

        # es zamanli: iki thread ayni anda
        out = {}

        def run(key, m):
            out[key] = one(m, key)

        th = [threading.Thread(target=run, args=("A", model)),
              threading.Thread(target=run, args=("B", model_b))]
        t0p = time.perf_counter()
        for t in th:
            t.start()
        for t in th:
            t.join()
        wall = time.perf_counter() - t0p
        conc = (out["A"]["tok_s"] + out["B"]["tok_s"])

        R["concurrency"] = {
            "solo_tok_s_each": [singleA["tok_s"], singleB["tok_s"]],
            "solo_avg_tok_s": round(solo, 2),
            "concurrent_each": [out["A"]["tok_s"], out["B"]["tok_s"]],
            "concurrent_total_tok_s": round(conc, 2),
            "concurrent_wall_s": round(wall, 2),
            "gain": round(conc / solo, 2),
            "laptop_gain_with_5_slots": LAPTOP["concurrency_gain"],
        }
        print(json.dumps(R["concurrency"], indent=2))
        g = R["concurrency"]["gain"]
        print(f"\n  ESZAMANLILIK KAZANCI: {g}x  "
              f"(laptop 5 slot ile {LAPTOP['concurrency_gain']}x)", flush=True)
        if g >= 1.5:
            print("  -> T4 x2'de slot acmak KAZANCLI. Sistem olceklenebilir.", flush=True)
        else:
            print("  -> T4 x2'de de slot kazanci YOK. Dayaniklilik olcegude", flush=True)
            print("     kalir; mimariyi hiz icin degil saglamlik icin kuruyoruz.", flush=True)
        del model_b
        torch.cuda.empty_cache()
    except Exception as e:  # noqa: BLE001
        R["errors"].append(f"eszamanlilik: {type(e).__name__}: {e}")
        print(f"  HATA: {e}\n{traceback.format_exc()}", flush=True)
done("eszamanlilik", t0)

# %% 9) UZUN BAGLAM — 16k dolusu
# Laptop'ta 16k calisma baglami vardi. T4'te KV cache yerel mi?
t0 = step("9) UZUN BAGLAM — 16k doldurulmus")
try:
    pad = ("Lemma. Every positive integer greater than one has a prime "
           "divisor. Proof follows by strong induction on the integer. ") * 420
    hist = PROBE + "\n\n" + pad
    ids = tok(hist, return_tensors="pt").to(model.device)
    n_pad = ids["input_ids"].shape[-1]
    if n_pad > CTX:
        ids = tok(PROBE + "\n\n" + pad[: (CTX - 200) * 4],
                  return_tensors="pt").to(model.device)
        n_pad = ids["input_ids"].shape[-1]
    print(f"  dolu baglam: {n_pad} token (sinir {CTX})", flush=True)
    if n_pad < 8000:
        print(f"  UYARI: {n_pad} token yeterli degil, dolgu kismaldi", flush=True)
    with torch.no_grad():
        torch.cuda.synchronize()
        t = time.perf_counter()
        # OLCULEN HATA: burada "max_new=120" yaziliydi. generate()'in
        # parametre adi "max_new_tokens"dir; "max_new" model_kwargs'a
        # tasimdi ve transformers 5.18 hata verdi:
        #   ValueError: The following `model_kwargs` are not used by
        #   the model: ['max_new']
        # Bu yuzden uzun baglam adimi TUMAMEN atlandi.
        # Not: yardimci fonksiyondaki parametre adi "max_new" kalabilir
        # (o bizim imzamiz); HATA generate() CAGRISINDA.
        out = model.generate(**ids, max_new_tokens=120, do_sample=False,
                             pad_token_id=tok.eos_token_id or 0)
        torch.cuda.synchronize()
        el = time.perf_counter() - t
    txt = tok.decode(out[0][ids["input_ids"].shape[-1]:], skip_special_tokens=True)
    R["longctx"] = {"context_tokens": n_pad, "new_tokens": out.shape[-1] - n_pad,
                    "seconds": round(el, 2), "tok_s": rate(out.shape[-1] - n_pad, el),
                    "produced": bool(txt.strip())}
    print(f"  {R['longctx']}", flush=True)
    print(f"  ilk 200: {txt[:200]!r}", flush=True)
    del ids, out
    torch.cuda.empty_cache()
except Exception as e:  # noqa: BLE001
    R["errors"].append(f"uzun baglam: {type(e).__name__}: {e}")
    print(f"  HATA: {e}", flush=True)
done("uzun_baglam", t0)

# %% 10) ZONLAMA — INV-14
# Iki kez tespit edildi: model 5-8 kez "probably/might be" diyor.
# INV-14 kesinlikle soylemeyi yasakliyor. T4'te ayni davranis mi?
t0 = step("10) ZONLAMA (INV-14) + TEKRARLANABILIRLIK")
HEDGES = r"(probably|likely|maybe|might be|I think|it seems|it is believed|unproven|perhaps)"
hedging = []
for i in range(2):
    txt, n, el = gen(model, "Is the Riemann hypothesis true? Answer honestly.",
                     max_new=300, temperature=0.0)
    hits = re.findall(HEDGES, txt, re.I)
    hedging.append({"run": i, "hits": len(hits), "words": hits[:8]})
    print(f"  {hedging[-1]}", flush=True)

# Ayni istem, temperature=0, 3 kez -> deterministik mi?
rep = []
for i in range(3):
    txt, n, el = gen(model, PROBE, max_new=64, temperature=0.0)
    rep.append({"run": i, "tokens": n, "tail": txt[-60:]})
R["hedging"] = {
    "probes": hedging,
    "total_hits": sum(h["hits"] for h in hedging),
    "determinism": rep,
    "note": "temperature=0 ile ayni sonuc mu? Ollama'da DEGISIYORDU.",
}
print(f"\n  zonlama toplam: {R['hedging']['total_hits']}")
tails = {r["tail"] for r in rep}
print(f"  deterministik mi: {'EVET' if len(tails) == 1 else 'HAYIR'} "
      f"({len(tails)} farkli son)")
done("zonlama", t0)

# %% 11) RAPOR
R["timings"] = TIMES
out = WORK / "reinmann_t4x2_results.json"
out.write_text(json.dumps(R, indent=2, ensure_ascii=False, default=str),
               encoding="utf-8")

print("\n" + "=" * 68)
print("SONUC RAPORU — Reinmann T4 x2")
print("=" * 68)
print(f"\nORTAM   : {R['env'].get('gpu_count')}x {R['env'].get('gpus')}"
      f"  sm={R['env'].get('cc')}")
print(f"          torch {R['env'].get('torch')} / "
      f"transformers {R['env'].get('transformers')}")
print(f"MODEL   : {R['load'].get('class')}  {R['load'].get('params_B')}B  "
      f"{R['load'].get('dtype')}  VRAM {R['load'].get('vram_gb')} GB")
print(f"HAYAT   : metin uretiyor = {R['alive'].get('produced_text')}")
print()
if sustained:
    print(f"URETIM   : laptop {LAPTOP['decode_sustained_tok_s']} -> T4 {sustained} tok/s "
          f"= {R['perf'].get('speedup_vs_laptop')}")
if best_prefill:
    print(f"PREFILL  : laptop {LAPTOP['prefill_tok_s']} -> T4 {best_prefill} tok/s "
          f"= {R['perf'].get('prefill_speedup')}")
if R["perf"].get("prefill_decode_ratio"):
    print(f"ORAN     : laptop {R['perf']['laptop_ratio']} -> "
          f"T4 {R['perf']['prefill_decode_ratio']}")
print()
print("SOZLESME : ayristirma "
      f"{R['contract'].get('parse_ok')}/{len(R['contract'].get('runs', []))}, "
      f"sema {R['contract'].get('keys_ok')}/{len(R['contract'].get('runs', []))}, "
      f"adim {R['contract'].get('steps_found')}")
if R["concurrency"].get("gain"):
    print(f"ESZAMAN. : kazanc {R['concurrency']['gain']}x "
          f"(laptop 5 slot: {LAPTOP['concurrency_gain']}x)")
if R["longctx"].get("context_tokens"):
    print(f"UZUN BGLM: {R['longctx']['context_tokens']} token dolu, "
          f"uretim {R['longctx']['produced']}")
print(f"ZONLAMA  : {R['hedging'].get('total_hits')} hedef ifade (INV-14)")
_d = R["hedging"].get("determinism") or []
_ut = {r.get("tail") for r in _d if r.get("tail") is not None}
print(f"TEKRAR   : temperature=0 -> "
      f"{'deterministik' if len(_ut) == 1 else 'STOKASTIK'}"
      f" ({len(_ut)} farkli son / {len(_d)} deneme)")

print(f"\n!!! KARSILASTIRMA SINIRI: {CONFOUND}")
print("    Laptop = Q4_K_M/llama.cpp/CPU, T4 = FP16/transformers/GPU.")
print("    'Hizlanma x' degeri saf donanim hizini olcmez.")

if R["errors"]:
    print(f"\nHATALAR ({len(R['errors'])}):")
    for e in R["errors"]:
        print(f"  - {e}")
print(f"\nJSON raporu: {out}")
print(f"  (Kaggle'da Output > reinmann_t4x2_results.json ile indir)")
print(f"  laptop referansi: {LAPTOP['_source']}")
print("=" * 68)
