"""
Reinmann — Kaggle T4 x2 UYGULAMA (benchmark degil, sistem).

BU DOSYA KAYNAKTIR. Calisan notebook kernel.ipynb
olup `python tools/make_system_notebook.py` ile uretilir.

NE YAPAR (benchmark'tan FARKLI)
  ops/kaggle/notebook/bench.py  -> modeli OLCEK (hiz, sozlesme)
  BU DOSYA                     -> modeli KULLANACAK ve Reinmann
                                  zincirini CALISTIRACAK:
                                    Matematikci -> olaylar -> graph
                                    -> Adversary -> olaylar -> graph
                                  Yani "sistem calisiyor mu?"

BIR DIZI TASARIM KARARI
  Modeli vLLM ile SUNUCU olarak calistiriyoruz; notebook icinde
  dogrudan generate() degil. Gerekce:
    - Sistem kodu `OllamaModel` gibi bir HTTP SAGLAYICISI bekliyor
      (llm/base.py ChatModel). Sunucu modu bu sozlesmeyi DOLDURUR
      ve Kaggle'da Ollama YOKTUR.
    - Ajanlar kodu degismez; yalnizca MANIFEST yuvasi degisir
      (provider: vllm). Bu, spec/resources.json ilkesidir:
      "politika donanimi bilmez".
    - vLLM 2 GPU'yu tensor-parallel olarak birlestirir; iki ayri
      replika icin ayri VRAM harcanmaz.

  SUNUCU KACABILIRSE NE OLUR
  Sistem calismaz. Bu yuzden asagida sunucu saglik kontrolu vardir ve
  saglayici secimi ORTAK env degiskeninden okunur. Test notu: e2e
  notebook'u ile ayni yolu izler; sunucu yoksa acikca raporlar.

  ROL SAYISI
  Iki rol secdik: R:MATHEMATICIAN ve R:ADVERSARY. Sebep: bunlarin
  uygulamasi repoda MEVCUT (agents/mathematician, agents/adversary).
  Diger roller .gitkeep (bos). Uydurma ajan yazmadik — calisan kod
  calistiriyoruz.

  CIKTI
    1) vLLM saglik + sunucu logu
    2) Matematikci -> N olay (her deneme icin ayri tablo)
    3) Graph KATLAMA (fold) -> durum. EGER BOS CIKARSA HATA YAZILIR
       (bu, onceki oturumdaki graph={} hatasinin canli testi)
    4) Adversary zinciri
    5) JSON raporu: /kaggle/working/reinmann_t4x2_system.json
"""
# %%
# ---------------------------------------------------------------- altyapi
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import traceback
from pathlib import Path

WORK = Path("/kaggle/working")
WORK.mkdir(parents=True, exist_ok=True)
SRC = WORK / "reinmann-src"

REPO_HF = "ben072292/Qwen3.5-4B-Base-mixed-math-v3"
SERVED = "math"
PORT = 8000
CTX = 16384

R = {"env": {}, "server": {}, "install": {}, "agents": {}, "graph": {},
     "errors": [], "trace": []}
TIMES = {}


def step(name):
    print(f"\n{'=' * 68}\n>> {name}\n{'=' * 68}", flush=True)
    return time.perf_counter()


def done(name, t0):
    TIMES[name] = round(time.perf_counter() - t0, 1)
    print(f"[{name}] {TIMES[name]} sn", flush=True)
    save_report()          # her adimdan sonra kalici kayit (bkz. yukarida)


def fail(msg):
    R["errors"].append(msg)
    print(f"  !! HATA: {msg}", flush=True)


# RAPORU KALICI YAZ
# OLCULEN (kosu 14): rapor dosyasi notebook SONUNDA yaziliyordu. 10.
# adimdan sonra bir hata olunca dosya hic olusmadi; 1125 sn GPU kotsu
# ve 20 dakika bekleme bosa gitti — sonuc yalnizca logda vardi, Kaggle
# logunu da 7 KB ile kirpmisti.
#
# Cozum: her adimdan sonra JSON yazilir. Boylece sonraki bir hata
# onceki butun olcumleri silmez. "Kismi calistirma" bir hata degil,
# bir OLCUMDUR; ama olcum ancak KAYDEDILIRSE degerlidir.
OUT_JSON = WORK / "reinmann_t4x2_system.json"


def save_report():
    R["timings"] = TIMES
    try:
        OUT_JSON.write_text(
            json.dumps(R, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        print(f"  !! rapor yazilamadi: {exc}", flush=True)


# %% 1) ORTAM + KURULUM (BIRLIKTE — SIRALAMA KRITIK)
# OLCULEN (kosu 10): PyO3 hatasi.
#   safetensors/__init__.py:2 -> _safetensors_rust
#   ImportError: PyO3 modules compiled for CPython 3.8 or older
#               may only be initialized once per interpreter process
#
# Sebebimiz: once sys.modules'dan safetensors + tokenizers DUSURULMUStU
# (v9 -> v10). Iki modul de RUST tabanli ve PyO3 ile derlenmis.
# PyO3 modulleri surec basina YALNIZCA BIR KEZ baslatilabilir; dusurup
# yeniden import etmek IMKANSIZ.
#
# YANLIS COZUM: sys.modules temizligi. DOGRU COZUM: SIRALAMA.
#   Kurulumu, hucrede HICBIR SEY import edilmeden ONCE yap.
#   Boylece ilk import dogrudan diskten dogru surumu okur.
#   Temizlige GEREK KALMAZ.
#
# Bu yuzden transformers/hub/tokenizers/safetensors bu adimda kurulur
# ve asagida import edilir. torch KURULMAZ (imaj surumu calisiyor ve
# degistirmek pahali).
t0 = step("1) ORTAM + KURULUM")
import torch

R["env"] = {
    "gpu_count": torch.cuda.device_count(),
    "gpus": [torch.cuda.get_device_name(i)
             for i in range(torch.cuda.device_count())],
    "vram_gb": [round(torch.cuda.get_device_properties(i).total_memory / 2**30, 1)
                for i in range(torch.cuda.device_count())],
    "cuda": torch.version.cuda,
    "torch": torch.__version__,
    "python": sys.version.split()[0],
    "cc": [f"sm_{torch.cuda.get_device_capability(i)[0]}"
           f"{torch.cuda.get_device_capability(i)[1]}"
           for i in range(torch.cuda.device_count())],
}
print(json.dumps(R["env"], indent=2))
if torch.cuda.device_count() < 2:
    print("\n  UYARI: 2 GPU bekleniyordu. 1 GPU ile devam edilir.")

# --- ONCE kurulum (hicbir transformers importu YOK) --------------------
t0k = time.perf_counter()
subprocess.run([sys.executable, "-m", "pip", "install", "-q",
                "pydantic", "pyyaml", "typer", "structlog",
                "prometheus-client"], check=False, timeout=1200)
# Temiz kurulum: once kaldir, sonra kur. --no-deps YOK (bagimliliklar
# cozucu calissin; v9'daki safetensors hatasinin sebebiydi).
for pkg in ("transformers", "tokenizers", "safetensors"):
    subprocess.run([sys.executable, "-m", "pip", "uninstall", "-y", "-q",
                    pkg], check=False, timeout=600)
r = subprocess.run([sys.executable, "-m", "pip", "install", "-q",
                    "--no-cache-dir",
                    "transformers==5.18.0", "huggingface_hub==1.33.0",
                    "tokenizers", "safetensors>=0.6.0", "accelerate"],
                   capture_output=True, text=True, timeout=2400)
print(f"  kurulum: {round(time.perf_counter() - t0k)} sn", flush=True)

# --- SONRA dogrulama (alt surec, izole) ---------------------------------
# Uc kosul: import, qwen3_5 varligi, safe_open imzasi.
chk = subprocess.run(
    [sys.executable, "-c",
     "from transformers import AutoModelForCausalLM as A;"
     "import transformers, huggingface_hub as h, importlib.metadata as md;"
     "import inspect; from safetensors import safe_open;"
     "ns=[getattr(c,'__name__','') for c in A._model_mapping.keys()];"
     "n=len({x for x in ns if 'Qwen3_5' in x});"
     "p=inspect.signature(safe_open).parameters;"
     "print('OK', transformers.__version__, h.__version__,"
     " 'qwen3_5=' + str(n),"
     " 'st=' + md.version('safetensors'),"
     " 'backend=' + str('backend' in p or 'device' in p))"],
    capture_output=True, text=True, timeout=300)
o = (chk.stdout or "").strip()
print(f"  dogrulama: {o or (chk.stderr or '').strip()[-200:]}", flush=True)
R["env"]["transformers"] = o
R["install"]["verify"] = o
if not o.startswith("OK") or "qwen3_5=0" in o or "backend=False" in o:
    fail(f"kurulum dogrulamasi basarisiz: {o}")
done("ortam", t0)

# %% 2) KAYNAK KURULUMU
# UYGULAMANIN KENDISI calistirilacak: bizim yazdigimiz ajan kodu,
# sema dogrulamamiz, graph katlamamiz.
#
# OLCULEN HATA: once /kaggle/input'tan dataset bekliyordu. Kaggle
# API ile push ederken `dataset_sources` baglanMIYOR (arayuzde "Add
# Input" gerekir). Sonuc: "dataset bulunamadi" ve butun zincir
# atlandi. Iki yol denendi:
#   (a) dataset'e baglanmak  -> API push'unda calismiyor
#   (b) kaynagi notebook'a GOMMEK -> calisiyor
# (b) secildi: SRC_B64 hucrede gomulu, ilk adimda yazilir.
# Boylece notebook HICBIR dis bagimlilik olmadan calisir.
t0 = step("2) REINMANN KAYNAGI")
print(f"  gomulu kaynak: SRC_B64 ({len(SRC_B64)} karakter base64)", flush=True)

import base64
ZIP_B = WORK / "reinmann_src.zip"
ZIP_B.write_bytes(base64.b64decode(SRC_B64))
print(f"  zip yazildi: {ZIP_B.stat().st_size / 1024:.1f} KB", flush=True)

import zipfile
with zipfile.ZipFile(ZIP_B) as z:
    z.extractall(WORK / "srcroot")
ZROOT = WORK / "srcroot"
SRC = ZROOT / "src" / "reinmann"
print(f"  acildi -> {SRC}", flush=True)

if not SRC.is_dir():
    # zip duzeni farkli olabilir: koku bul
    hit = next((p for p in ZROOT.rglob("reinmann") if p.is_dir()), None)
    if hit:
        SRC = hit
        print(f"  (duzen farkli) SRC={SRC}", flush=True)

for need in ("agents", "core", "llm", "graph"):
    ok = (SRC / need).is_dir()
    print(f"  [{'OK ' if ok else 'HATA'}] {need}/")
    if not ok:
        fail(f"kaynakta {need}/ yok")
R["install"]["src_files"] = len(list(SRC.rglob("*.py")))
R["install"]["src_dir"] = str(SRC)
print(f"  python dosyasi: {R['install']['src_files']}", flush=True)

sys.path.insert(0, str(SRC.parent))
try:
    import reinmann
    R["install"]["import_ok"] = True
    print(f"  [OK ] reinmann paketi yuklendi: {reinmann.__file__}", flush=True)
except Exception as exc:  # noqa: BLE001
    fail(f"reinmann import: {type(exc).__name__}: {exc}")
    traceback.print_exc()
done("kaynak", t0)

# %% 3) BAGIMLILIK KONTROLU
# Kurulum adim 1'de TAMAMLANDI (siralama onemli, bkz. adim 1).
# Burada yalnizca vLLM'nin imajda olup olmadigi RAPORLANIR.
#
# vLLM KULLANILMAZ (kosu 7 karari, olcumlu):
#   - sunucu 5 kosuda ayağa kalkmadi (OOM, FA2 sm_75, bayrak)
#   - kurulumu 300-370 sn suruyordu
#   - modeli dogrudan transformers ile yuklemek 7.83 GB ve tek
#     T4'e sigiyor (OLCULDU)
t0 = step("3) BAGIMLILIK KONTROLU")
vv = subprocess.run([sys.executable, "-c",
                     "import vllm;print(vllm.__version__)"],
                    capture_output=True, text=True, timeout=180)
if vv.returncode == 0:
    R["install"]["vllm_present_but_unused"] = (vv.stdout or "").strip()
    print(f"  vLLM imajda kurulu: {R['install']['vllm_present_but_unused']}"
          "  -> KULLANILMAYACAK", flush=True)
else:
    print("  vLLM imajda kurulu degil (sorun degil)", flush=True)
R["install"]["vllm"] = None
R["install"]["vllm_supports_qwen3_5"] = None
print(f"  dogrulama (adim 1): {R['install'].get('verify')}", flush=True)
done("bagimliliklar", t0)

# %% 4) MODEL INDIRME
# HF herkese acik; dataset/secret gerekmez.
t0 = step("4) MODEL INDIRME")
from huggingface_hub import snapshot_download

t0d = time.perf_counter()
snap = snapshot_download(
    REPO_HF,
    allow_patterns=["*.safetensors", "*.json", "*.jinja", "tokenizer*"],
    local_dir=str(WORK / "hf"))
R["install"]["download_s"] = round(time.perf_counter() - t0d, 1)
R["install"]["model_path"] = str(WORK / "hf")
print(f"  {R['install']['download_s']} sn -> {snap}", flush=True)
done("model", t0)

# %% 5) vLLM SUNUCUSU — ATLANDI (karar, kanitli)
# KARAR: T4'te vLLM SUNUCUSU KULLANILMAYACAK.
#
# KANIT (5 kosunun olcumu):
#   kosu 1: --disable-log-requests yok (0.30.0'da kaldirilmis)
#   kosu 2: CUDA OOM (tp=2 + util 0.90 -> 402 MiB kaldi);
#            FA2 sm_75'te yok (FlashAttention 2 = sm_80+);
#            XFORMERS backend gecersiz -> TRITON_ATTN gerekir
#   kosu 3: vLLM hub>=0.34 ister, --upgrade 1.33 yapti ->
#            ResolvedRevision ImportError (iki surum ayni ortamda olamaz)
#   kosu 4: ayri venv KURULAMADI (Kaggle imajinda pip yok)
#   kosu 5: yedek yol da ayni ImportError'a dustu
#
# YAN ULGU: sunucu olum suresi 40 -> 270 -> 250 -> 70 -> 150 sn.
#   Kismi iyilesme goruldu ama "sunucu ayakta" hic saglanmadi.
#
# GERCEK KARSILASTIRMA: sunucunun TEK avantaji es zamanlilik
# (vLLM'in toplama katmani). Bedeli 5 kosu x ~15 dk GPU kotu.
# OLCULDU: tek replika 16.25 tok/s; iki replika kazanci 1.25x
# (OPEN-08). Sunucunun kazanci sinirli, maliyeti buyuk.
#
# KARAR: once SISTEMI calistir, sonra hiz olcumu yap.
# "Olculebilir ama calismayan" sistem, "calisan ama olculemeyen"
# sistemden DEGERLIDIR.
print("  [BILGI] vLLM sunucusu denenmiyor (5 kosuluk kanit)", flush=True)
print("         dogrudan transformers yolu kullanilacak", flush=True)
print("         bkz. ops/kaggle/result/v5/all.log ve docs/41", flush=True)
R["server"]["skipped"] = "vLLM sunucusu: 5 kosuda ayağa kalkamadi"
R["server"]["reason"] = ("FA2 sm_75'te yok; tp=2 OOM; hub surum cakismasi; "
                         "venv kurulamadi. Hiz vs. uygulanabilirlik: "
                         "uygulanabilirlik once.")
R["server"]["up"] = False
R["server"]["models"] = None
R["server"]["wait_s"] = 0
done("sunucu", time.perf_counter())

_VENV_PY = None            # vLLM venv'i kullanilmiyor
MODEL = str(WORK / "hf")

# Sunucu kodunun geri kalani (referans olarak duruyor; calistirilmiyor)
# (vLLM sunucu kodu buradan SILINDI: 5 kosuda ayağa kalkmadi.
#  Kanit: ops/kaggle/result/v5/all.log + docs/41. Yeniden denemek
#  istenirse git geçmişinden alinabilir.)
# %% 6) SAGLIK — sunucu yok, atlandi
t0 = step("6) SUNUCU SAGLIK")
print("  sunucu kullanilmiyor (bkz. adim 5 karari)", flush=True)
done("saglik", t0)

# %% 6b) MODELI DOGRUDAN YUKLE — tek yol
# vLLM sunucusu yerine model bu surecte dogrudan yuklenir ve
# LocalTransformersModel ile cagrilir.
#
# Gerekce: llm/base.py sozlesmesi HTTP'ye bagli DEGIL, yalnizca
# ChatModel protokolune bagli. Ayni sozlesmenin in-process
# gerceklenmesi sistemi calistirmak icin yeterli (INV-23).
#
# KURULUM ADIM 1'DE TAMAMLANDI. Burada yalnizca:
#   1) ağırlık dosyası TAM mi (0 bayt = rastgele ağırlık riski)
#   2) ilk import (bu hücrede daha önce import EDILMEMIStIR — sıralama
#      sayesinde diskteki doğru sürümü okur)
#   3) model yükleme
#
# sys.modules TEMIZLIGI YAPILMAZ (kosu 10'da PyO3 hatasi verdi):
#   safetensors ve tokenizers Rust/PyO3 modulleridir ve surec basina
#   yalnizca bir kez baslatilabilir. Dusurulup yeniden import
#   edilemez. Dogru cozum SIRALAMA: kurulum, ilk import'tan once.
t0 = step("6b) MODEL YUKLEME")
LOCAL = None
_LOCAL_TOK = None

st_file = WORK / "hf" / "model.safetensors"
st_sz = st_file.stat().st_size if st_file.exists() else 0
print(f"  model.safetensors: {st_sz / 2**30:.2f} GB", flush=True)
R["install"]["weights_gb"] = round(st_sz / 2**30, 3)

if st_sz < 2 * 2**30:
    # LFS pointer veya eksik indirme. from_pretrained calisirsa
    # RASTGELE agirlik uretir: hata vermez, yanlis matematik yapar.
    fail(f"model.safetensors eksik ({st_sz} bayt) — rastgele agirlik "
         "riski nedeniyle yukleme YAPILMIYOR")
    print("  -> zorla yeniden indirme deneniyor...", flush=True)
    for f in (WORK / "hf").glob("*.safetensors"):
        f.unlink()
    shutil.rmtree(WORK / "hf" / ".cache", ignore_errors=True)
    snapshot_download(REPO_HF, local_dir=str(WORK / "hf"),
                      force_download=True)
    st_sz = st_file.stat().st_size if st_file.exists() else 0
    print(f"  yeniden: {st_sz / 2**30:.2f} GB", flush=True)
    R["install"]["weights_gb"] = round(st_sz / 2**30, 3)

if st_sz < 2 * 2**30:
    fail("model.safetensors hala eksik — sistem calistirilamiyor")
else:
    print("  [OK ] agirlik dosyasi tam", flush=True)
    try:
        import torch as _t
        # ILK IMPORT: bu hurede daha once import edilmedi (adim 1
        # disinda transformers YOK).
        from transformers import AutoModelForCausalLM as _AC, \
            AutoTokenizer as _AT
        print(f"  [OK ] ilk import: {_AC.__name__}", flush=True)
        _LOCAL_TOK = _AT.from_pretrained(str(WORK / "hf"))
        t0l = time.perf_counter()
        _mdl, _info = _AC.from_pretrained(
            str(WORK / "hf"), dtype=_t.float16, device_map="cuda:0",
            output_loading_info=True)
        _miss = [k for k in _info.get("missing_keys", [])
                 if "visual" not in k]
        _unexp = list(_info.get("unexpected_keys", []))
        _mism = list(_info.get("mismatched_keys", []))
        R["server"]["local_load_s"] = round(time.perf_counter() - t0l, 1)
        R["server"]["local_missing_text"] = len(_miss)
        R["server"]["local_unexpected"] = len(_unexp)
        R["server"]["local_mismatched"] = len(_mism)
        print(f"  yukleme: {R['server']['local_load_s']} sn", flush=True)
        print(f"  missing={len(_miss)} unexpected={len(_unexp)} "
              f"mismatched={len(_mism)}", flush=True)
        if _mism:
            fail(f"{len(_mism)} sekil uyumsuzlugu — model BOZUK")
        if _miss:
            fail(f"{len(_miss)} eksik metin anahtari — rastgele baslatilir")
        else:
            _mdl.eval()
            LOCAL = _mdl
            print("  [OK ] model hazir (metin anahtarlarinin tamami "
                  "checkpoint'ten)", flush=True)
    except Exception as exc:  # noqa: BLE001
        fail(f"model yukleme: {type(exc).__name__}: {exc}")
        traceback.print_exc()
done("yedek_yol", t0)

# %% 7) REINMANN'I KUR
# Buradan sonra bizim kodumuz calisiyor. Sunucu OZEL API degil,
# OpenAI-uyumlu; VLLMModel bunu doldurur.
t0 = step("7) REINMANN KURULUYOR")
os.environ["REINMANN_VLLM_URL"] = f"http://localhost:{PORT}"
if R["server"].get("up"):
    try:
        # OLCULEN HATA: sinif adlari "MathematicianAgent"/"AdversaryAgent"
        # sanildi; gercek adlar "Mathematician"/"Adversary". ImportError
        # veriyordu. tools/vllm_check.py ile dogrulandi (41/41).
        from reinmann.llm.providers.vllm_http import VLLMModel
        from reinmann.llm.registry import get_registry
        from reinmann.agents.mathematician.agent import Mathematician
        from reinmann.agents.adversary.agent import Adversary
        from reinmann.graph import fold

        reg = get_registry()
        m = VLLMModel(model_id=SERVED, family="qwen3_5", max_context=CTX)
        h = m.health()
        print(f"  saglayici sagligi: {h}", flush=True)
        R["server"]["provider_health"] = h

        R["install"]["registry_ok"] = True
        ids = [s.get("id") for s in reg.slots()]
        R["install"]["slots"] = ids
        print(f"  MANIFEST slotlari: {ids}", flush=True)
        t4 = reg.slot("math-v3-t4")
        if t4:
            print(f"  math-v3-t4: provider={t4.get('provider')} "
                  f"endpoint={t4.get('endpoint')}", flush=True)
    except Exception as exc:  # noqa: BLE001
        fail(f"reinmann import: {type(exc).__name__}: {exc}")
        traceback.print_exc()
else:
    # vLLM yoksa yerel saglayici. llm/base.py sozlesmesi HTTP'ye
    # bagli DEGIL; ayni sozlesmenin in-process gerceklenmesi yeter.
    if LOCAL is not None:
        try:
            from reinmann.llm.providers.local_transformers import \
                LocalTransformersModel
            from reinmann.llm.registry import get_registry
            from reinmann.agents.mathematician.agent import Mathematician
            from reinmann.agents.adversary.agent import Adversary
            from reinmann.graph import fold

            m = LocalTransformersModel(LOCAL, _LOCAL_TOK, model_id="math",
                                       family="qwen3_5", max_context=CTX)
            h = m.health()
            print(f"  [OK ] yerel saglayici hazir: {h}", flush=True)
            R["server"]["provider_health"] = h
            R["server"]["provider"] = "local_transformers"
            R["install"]["registry_ok"] = True
            print("  NOT: bu yol SUNUCUSUZ; es zamanlilik olcumu "
                  "YAPILAMAZ ve sure insan zincirini icerir.", flush=True)
        except Exception as exc:  # noqa: BLE001
            fail(f"yerel saglayici kurulumu: {type(exc).__name__}: {exc}")
            traceback.print_exc()
    else:
        fail("ne vLLM sunucusu ne yerel model — sistem calistirilamaz")
done("reinmann", t0)

# %% 8) ROL ZINCIRI — MATEMATIKCI
# AJANLAR BIZIM KODUMUZ. Model yalnizca VLLMModel uzerinden cagrilir.
t0 = step("8) ROL ZINCIRI — R:MATHEMATICIAN")
TASK = ("Prove: for every natural number n, n^2 + 3n + 2 = (n+1)(n+2).")

if R["install"].get("registry_ok"):
    math_agent = Mathematician(model=m, agent_id="A-0001", seed=41)
    # temperature=0: Ollama'da stokastikti (5 olay / 0 olay). Burada
    # greedy dene; stokastiklik olcumu ayri bir is olarak yapilacak.
    runs = []
    for attempt in range(1, 4):
        res = math_agent.run(TASK, node_id="N-0001", correlation_id="C-0001",
                             max_attempts=1, task_strip_schema=True)
        rec = {
            "attempt": attempt,
            "ok": res.ok,
            "parse": res.extracted.status.value if res.extracted else None,
            "events": len(res.events),
            "event_types": res.event_types,
            "error": res.error,
            "prompt_tokens": res.usage.prompt_tokens if res.usage else None,
            "completion_tokens": (res.usage.completion_tokens
                                  if res.usage else None),
            "tok_s": res.usage.tok_s if res.usage else None,
            "eval_s": res.usage.eval_s if res.usage else None,
        }
        runs.append(rec)
        print(f"  deneme {attempt}: {rec}", flush=True)
        print(f"    trace: {[f'{t.name}={t.ok}' for t in res.trace]}", flush=True)
        if res.ok and res.events:
            print(f"    OLAY 1: {res.events[0].event_type} "
                  f"v{res.events[0].aggregate_version} "
                  f"agg={res.events[0].aggregate_id}", flush=True)
            break
    R["agents"]["mathematician"] = runs
    n_ev = sum(r["events"] for r in runs)
    print(f"\n  TOPLAM OLAY: {n_ev}", flush=True)
    if n_ev == 0:
        fail("Matematikci HIC olay uretemedi — model sozlesmesi basarisiz")
        if runs and runs[0].get("error"):
            print(f"  hata: {runs[0]['error']}", flush=True)
else:
    fail("sistem kurulmadi — rol zinciri calistirilmadi")
done("matematikci", t0)

# %% 9) GRAPH KATLAMA
# OLCULEN (kosu 11): burada iki hata vardi.
#  1) Graph.apply() SOZLUK bekliyor, Event degil:
#       TypeError: 'Event' object is not subscriptable
#     Duzeltme: e.to_dict(). Bu, onceki oturumdaki "graph={}" hatasinin
#     MUHTEMEL kaynagidi: apply() cagrisi hic calismiyordu.
#  2) Durum S:status gosterilmeden once OLU MEKTUPLAR yaziliyordu.
#     Olay "katlandi" ama gecersiz sayildiysa status BOS kalir ve
#     nedeni yalnizca dead_letters'ta durur. Bu yuzden:
#        - dead_letters, conflicts, version AYRI raporlanir
#        - sonuc BOS ise hata olarak isaretlenir
t0 = step("9) GRAPH KATLAMA (olay logu -> durum)")
if R["install"].get("registry_ok"):
    try:
        res = math_agent.run(TASK, node_id="N-0001", correlation_id="C-0001",
                             max_attempts=1, task_strip_schema=True)
        evs = res.events if (res.ok and res.events) else []
        print(f"  katlanacak olay: {len(evs)}", flush=True)

        g = fold.Graph()
        for e in evs:
            # Graph.apply() dict bekliyor (fold.py:103-105)
            g.apply(e.to_dict())
        print(f"  uygulanan: {len(g.applied)}", flush=True)
        print(f"  surum haritasi: {dict(g.version)}", flush=True)
        print(f"  celiski: {len(g.conflicts)}   "
              f"olu mektup: {len(g.dead_letters)}", flush=True)
        for dl in g.dead_letters[:8]:
            print(f"    OLUM MEKTUBU: {dl}", flush=True)

        snap = dict(g.status)
        R["graph"] = {
            "events_in": len(evs),
            "applied": len(g.applied),
            "nodes": len(snap),
            "status": snap,
            "version": dict(g.version),
            "conflicts": len(g.conflicts),
            "dead_letters": [list(d) for d in g.dead_letters[:12]],
            "dead_letter_count": len(g.dead_letters),
        }
        print(f"  graph dugumleri: {len(snap)}", flush=True)
        for k, v in list(snap.items())[:20]:
            print(f"    {k} -> {v}", flush=True)
        if not snap:
            fail(f"GRAPH BOS: {len(evs)} olay, {len(g.applied)} uygulandi, "
                 f"{len(g.dead_letters)} olum mektubu. "
                 "durum yazilmadi; neden olum mektuplarinda")
        else:
            print("  [OK ] graph olustu", flush=True)
    except Exception as exc:  # noqa: BLE001
        fail(f"graph katlama: {type(exc).__name__}: {exc}")
        traceback.print_exc()
done("graph", t0)

# %% 10) ADVERSARY ZINCIRI
t0 = step("10) ROL ZINCIRI — R:ADVERSARY")
if R["install"].get("registry_ok"):
    try:
        adv = Adversary(model=m, agent_id="A-0002", seed=41)
        atask = ("Find a counterexample to: for every natural number n, "
                 "n^2 + 3n + 2 = (n+1)(n+2). If no counterexample exists, "
                 "report the attack classes you attempted and say none found.")
        # OLCULEN (kosu 11): SCHEMA_INVALID
        #   "$.findings[0].step: tip str, beklenen integer"
        # Model "step" alanini string yaziyor ("1" yerine "adim 1").
        # with_feedback() (llm/base.py) tam olarak bu hatayi modele
        # geri bildiriyor ve sema hatirlatiyor. max_attempts=1 ile
        # bu geri bildirim HIC denenmiyordu.
        # Duzeltme: 3 deneme (ajan varsayilani). Kismi basari kabul
        # edilir: en az bir deneme sema gecerse ajan basarili sayilir.
        ares = adv.run(atask, node_id="N-0002", correlation_id="C-0002",
                       max_attempts=3, task_strip_schema=True)
        rec = {"ok": ares.ok,
               "parse": ares.extracted.status.value if ares.extracted else None,
               "events": len(ares.events),
               "event_types": ares.event_types,
               "error": ares.error}
        R["agents"]["adversary"] = rec
        print(f"  {rec}", flush=True)
        print(f"  trace: {[f'{t.name}={t.ok}' for t in ares.trace]}", flush=True)
        if ares.raw_text:
            print(f"  ham cikti (ilk 400):\n{ares.raw_text[:400]}", flush=True)
    except Exception as exc:  # noqa: BLE001
        fail(f"adversary: {type(exc).__name__}: {exc}")
        traceback.print_exc()
done("adversary", t0)

# %% 11) STOKASTIKLIK
# temperature=0 ile ayni prompt 3 kez. Ollama'da "5 olay / 0 olay"
# donusuyordu; burada greedy gercekten belirlenimci mi OLCELIR.
t0 = step("11) TEKRARLANABILIRLIK (temperature=0)")
if R["install"].get("registry_ok"):
    # try/except: bu adim ISTEGE BAGLI bir olcum. Patlarsa sonraki
    # adimlar ve RAPOR kaybolmamali (kosu 14'te rapor dosyasi hic
    # yazilmadi ve nedeni bilinmedi).
    try:
        det = []
        for i in range(3):
            r2 = math_agent.run(TASK, node_id=f"N-1{i}", correlation_id="C-1",
                                max_attempts=1, task_strip_schema=True)
            det.append({"i": i, "ok": r2.ok,
                        "parse": (r2.extracted.status.value
                                  if r2.extracted else None),
                        "events": len(r2.events),
                        "tok_s": r2.usage.tok_s if r2.usage else None})
            print(f"  {det[-1]}", flush=True)
        n_ok = sum(1 for d in det if d["ok"])
        R["agents"]["determinism"] = {
            "runs": det, "ok": n_ok,
            "deterministic": (n_ok == len(det)
                              and len({d["events"] for d in det}) == 1),
        }
        print(f"\n  tekrarlanabilir mi: "
              f"{R['agents']['determinism']['deterministic']}", flush=True)
    except Exception as exc:  # noqa: BLE001
        fail(f"determinism: {type(exc).__name__}: {exc}")
        traceback.print_exc()
done("determinism", t0)

# %% 12) RAPOR
save_report()          # OUT_JSON (her adimdan sonra da yaziliyor)

# CIKTI TEMIZLIGI — OLCULEN (kosu 14 ve 15)
# Rapor dosyasi /kaggle/working'e yaziliyor ama Kaggle'ın cikti
# senkronizasyonunda GORUNMEYORDI. Neden: ayni dizinde 8.4 GB'lik
# model.safetensors var. Kaggle bunu 0 baytlik bir yer tutucu olarak
# yaziyor ve kalan dosyalari da ATIYOR.
#
# Cozum: agirliklari ve onbellegi SIL. Zaten HF'den yeniden
# indirilebilir; rapor ise tek kopyadir ve kaybolmamalidir.
# Bu, "olcum ciktisini tasimak" ile "modeli tasimak" ayrimidir:
# model gecici, olcum kalicidir.
try:
    freed = 0
    for p in (WORK / "hf").rglob("*"):
        if p.is_file() and p.stat().st_size > 10 * 2**20:
            freed += p.stat().st_size
            p.unlink()
    for d2 in (WORK / "hf" / ".cache", WORK / "srcroot" / "src" / "__pycache__"):
        shutil.rmtree(d2, ignore_errors=True)
    print(f"  agirlik dosyalari silindi ({freed / 2**30:.2f} GB) — "
          f"cikti senkronizasyonu icin", flush=True)
    R["install"]["freed_gb"] = round(freed / 2**30, 2)
except Exception as exc:  # noqa: BLE001
    print(f"  temizlik uyarisi: {exc}", flush=True)
save_report()

# %% 13) PERFORMANS
# NEDEN AYRI ADIM: yukaridaki adimlar dogruluk (dogru mu) sorusuna
# bakti. Bu adim HIZ olcer.
#
# OLCUM KURALI: sure perf_counter ile olculur. Yerel (in-process)
# saglayicida kuyruk YOKTUR (tek istek, tek cihaz) — bu yuzden duvar
# saati = gercek uretim suresi. Bu, vLLM HTTP yolundan daha temizdir.
#
# ESZAMANLILIK: yerel saglayici TEK cihazi paylasir; vLLM'in toplama
# (batching) katmani YOKTUR. Bu yuzden 2 es zamanli akis OLCULEMEZ.
# OPEN-08'in T4 cevabi zaten benchmark kosusunda olculdu
# (1.25x, iki ayri replika).
t0 = step("13) PERFORMANS")
if R["install"].get("registry_ok") and LOCAL is not None:
    try:
        from reinmann.llm.base import Request as LReq
        probe = ("Chain rule: for every natural number n, n^2 + 3n + 2 equals "
                 "the sum of the factors of (n+1)(n+2). Prove line by line.")
        runs = []
        for i in range(3):
            ex3, u3 = m.generate(LReq(prompt=probe, num_predict=400,
                                      temperature=0.0, seed=42,
                                      reproducible=True))
            # OLCULEN (kosu 16): buradaki "ok" ve "parse" alanlari
            # YANILTICIYDI. Bu bir SEMA gorevi degil; ham matematik
            # istemidir ve JSON beklenmez. ext(schema=None) oldugu icin
            # cikti JSON'a benzemedigi halde PARSE_ERROR donuyor ve
            # rapor "ok=false" diyordu — halbuki HIZ olcumu gecerliydi.
            # Cozum: hiz icin parse/ok anlamli DEGIL, ayri olcum.
            runs.append({"run": i,
                         "generated_chars": len(ex3.raw) if ex3.raw else 0,
                         "prompt_tokens": u3.prompt_tokens,
                         "completion_tokens": u3.completion_tokens,
                         "wall_s": u3.eval_s,
                         "tok_s": u3.tok_s})
            # GERCEKTEN uretim oldugunu dogrula: bos cikti hata sayilir
            if not (ex3.raw or "").strip():
                fail(f"performans denemesi {i} bos metin uretti")
            print(f"  {runs[-1]}", flush=True)
        # HIZ olcumu: parse/ok yerine URETILEN TOKEN sayisi.
        rates = [r["tok_s"] for r in runs if r["tok_s"]]
        susp = sorted(rates)[len(rates) // 2] if rates else None
        R["perf"] = {"runs": runs, "sustained_tok_s": susp}
        print(f"\n  sustained: {susp} tok/s", flush=True)

        # IKINCI REPLIKA: eszamanlilik icin (OPEN-08).
        # Iki T4'e birer replika konur (7.83 GB each, 16 GB each).
        # 8.4 GB'i TAVAN olarak dogrulandi; tensor-parallel DENENMEDI
        # (v2'de CUDA OOM verdi; ayri replika OLMADAN paylasimli
        # bellek kullanilir).
        R["perf"]["concurrency_note"] = (
            "ayri replika x2; tensor-parallel OOM verdi (v2). "
            "vLLM toplama katmani yok, agirliklar tamamen ayridir.")
        try:
            t0r = time.perf_counter()
            _mdl2, _info2 = _AC.from_pretrained(
                str(WORK / "hf"), dtype=_t.float16, device_map="cuda:1",
                output_loading_info=True)
            _m2 = [k for k in _info2.get("missing_keys", [])
                   if "visual" not in k]
            if _m2:
                raise RuntimeError(f"replika B: {len(_m2)} eksik metin anahtari")
            _mdl2.eval()
            from reinmann.llm.providers.local_transformers import \
                LocalTransformersModel as _LT
            m2 = _LT(_mdl2, _LOCAL_TOK, model_id="math", max_context=CTX)
            print(f"  replika B: {round(time.perf_counter() - t0r)} sn, "
                  f"VRAM {torch.cuda.memory_allocated(1) / 2**30:.1f} GB",
                  flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"  replika B yuklenemedi: {type(exc).__name__}: {exc}",
                  flush=True)
            R["perf"]["replica_b_error"] = f"{type(exc).__name__}: {exc}"
            m2 = None

        # iki es zamanli akis
        if m2 is not None:
            import threading
            out2: dict = {}

            def go(tag, mm):
                _, uu = mm.generate(LReq(prompt=probe, num_predict=400,
                                        temperature=0.0, seed=42,
                                        reproducible=True))
                out2[tag] = uu

            th = [threading.Thread(target=go, args=("A", m)),
                  threading.Thread(target=go, args=("B", m2))]
            tc = time.perf_counter()
            for t in th:
                t.start()
            for t in th:
                t.join()
            wall = time.perf_counter() - tc
            conc = sum(u.tok_s for u in out2.values())
            R["perf"]["concurrent_each_tok_s"] = {
                k: v.tok_s for k, v in out2.items()}
            R["perf"]["concurrent_total_tok_s"] = round(conc, 2)
            R["perf"]["concurrency_gain"] = (
                round(conc / (susp * 2), 2) if susp else None)
            R["perf"]["concurrent_wall_s"] = round(wall, 2)
            print(f"  es zamanli 2 akis: {conc} tok/s toplam "
                  f"(kazanc {R['perf']['concurrency_gain']}x, "
                  f"duvar {wall:.1f} sn)", flush=True)
        else:
            R["perf"]["concurrency_gain"] = None
            print("  es zamanlilik ATLANDI (replika B yok)", flush=True)
    except Exception as exc:  # noqa: BLE001
        fail(f"performans: {type(exc).__name__}: {exc}")
        traceback.print_exc()
done("performans", t0)

# raporu TEKRAR yaz (13. adim yeni alanlar ekledi)
save_report()

print("\n" + "=" * 68)
print("SONUC RAPORU — Reinmann T4 x2 UYGULAMA")
print("=" * 68)
print(f"\nORTAM   : {R['env']['gpu_count']}x {R['env']['gpus']}  "
      f"sm={R['env']['cc']}")
print(f"          torch {R['env']['torch']}  {R['install'].get('verify', '')}")
print(f"MODEL   : {R['server'].get('local_load_s')} sn  "
      f"agirlik={R['install'].get('weights_gb')} GB  "
      f"missing={R['server'].get('local_missing_text')}  "
      f"mismatched={R['server'].get('local_mismatched')}")
print(f"SAGLAYICI: {R['server'].get('provider', 'BOS')}")
print()
mm = R["agents"].get("mathematician") or []
if mm:
    tot = sum(r["events"] for r in mm)
    print(f"MATEMATIKCI: {tot} olay / {len(mm)} deneme  "
          f"ayristirma={[r['parse'] for r in mm]}")
    for r in mm:
        print(f"    {r['event_types']}")
        print(f"    {r['prompt_tokens']}->{r['completion_tokens']} tok, "
              f"{r['tok_s']} tok/s, {r['eval_s']} sn")
g = R.get("graph") or {}
print(f"\nGRAPH   : {g.get('events_in', 0)} olay -> {g.get('applied', 0)} "
      f"uygulandi -> {g.get('nodes', 0)} dugum")
print(f"          surum: {g.get('version')}")
print(f"          celiski: {g.get('conflicts', 0)}   "
      f"olum mektubu: {g.get('dead_letter_count', 0)}")
for dl in (g.get("dead_letters") or [])[:5]:
    print(f"          OLUM: {dl}")
for k, v in list((g.get("status") or {}).items())[:8]:
    print(f"          {k} = {v}")
aa = R["agents"].get("adversary") or {}
if aa:
    print(f"\nADVERSARY: ok={aa.get('ok')}  olay={aa.get('events')}  "
          f"ayristirma={aa.get('parse')}")
    if aa.get("error"):
        print(f"           hata: {aa['error']}")
pf = R.get("perf") or {}
if pf.get("sustained_tok_s"):
    print(f"\nPERFORMANS: {pf['sustained_tok_s']} tok/s")
    if pf.get("concurrency_gain"):
        print(f"  es zamanli: {pf['concurrent_total_tok_s']} tok/s "
              f"(kazanc {pf['concurrency_gain']}x)")
d = R["agents"].get("determinism") or {}
if d:
    print(f"TEKRAR   : belirlenimci={d.get('deterministic')}  "
          f"({d.get('ok')}/{len(d.get('runs', []))} basarili)")
if R["errors"]:
    print(f"\nHATALAR ({len(R['errors'])}):")
    for e in R["errors"]:
        print(f"  - {e}")
print(f"\nJSON: {OUT_JSON}")
print("=" * 68)
