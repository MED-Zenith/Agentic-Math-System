"""Kaggle notebook'larini CALISTIRMADAN dogrular (IKISI BIRDEN).

NEDEN VAR
  Kaggle'a push ediyoruz; ilk kosunun patlamamasi gerek. Bir kosuda
  4 hata + 0 olay cikti ve 40 dk GPU kotu gitti. Su testler o sinif
  hatalari YERINDE yakalar.

  IKI NOTEBOOK FARKLI YAPIDA:
    kernel.ipynb  — benchmark. Modeli OLCEK, PROMPTS gomulu.
    system.ipynb  — uygulama. Modeli KULLANACAK, SRC_B64 gomulu.
  Eski surum tek notebook'u inceliyordu; sistem notebook'u denetim
  disi kaldi (17 hata). Ikisi de denetleniyor.

DOGRULANANLAR
  - JSON gecerli, hucre yapisı
  - gomulu icerik acilabilir (base64 -> zip -> dosya listesi)
  - zorunlu dosyalar icinde mi
  - her kod hucresi tek basina derleniyor
  - gizli anahtar / dataset indirme / git clone YOK
  - bilinen API isaret hatalari duzeltilmis mi

Kullanim:  python tools/kaggle_check.py
"""
from __future__ import annotations

import base64
import io
import json
import re
import sys
import zipfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
NB_DIR = ROOT / "ops" / "kaggle" / "notebook"

NOTEBOOKS = [
    ("benchmark", NB_DIR / "kernel.ipynb", "PROMPTS"),
    ("sistem", NB_DIR / "system.ipynb", "SRC_B64"),
]

# Her notebook'ta olmasi gerekenler
COMMON_MUST = [
    ("import torch", "torch importu"),
    ("except Exception", "hata yakalama (notebook ortada patlamaz)"),
    ("done(", "zamanlama cagrisi"),
]

# Benchmark'a ozgu — GPU'yu DOGRUDAN kullandigi icin senkronizasyon
# sart: cuda cekirdek isleri asenkron oldugundan, senkronizasyonsuz
# sure olcumleri yaniltir (bu hatayi spec_lint'te de yasak).
BENCH_MUST = [
    ("REPO =", "model deposu tanimli"),
    ("AutoModelForCausalLM", "metin-only sinif"),
    ("torch.cuda.synchronize", "cuda senkronizasyonu (zamanlama icin)"),
    ("output_loading_info=True", "agirlik sayimi guvenligi"),
    ("missing_keys", "missing_keys okunuyor"),
    ("unexpected_keys", "unexpected_keys okunuyor"),
    ("mismatched_keys", "mismatched_keys okunuyor"),
    ('"visual" not in k', "eksik METIN anahtari ayirt ediliyor"),
    ("flash-linear-attention", "Triton kerneli deniyor"),
    ("LAPTOP[", "laptop referans karsilastirmasi"),
    ("CONFOUND", "karsilastirma siniri etiketli"),
    ("reinmann_t4x2_results.json", "sonuc dosyasi yaziliyor"),
    ("PROMPTS", "PROMPTS kullanimi"),
]

# OLCULEN IKI SINIF HATA — tekrar etmesin diye kural:
#   1) generate(max_new=...) -> dogru adi max_new_tokens
#   2) vLLM'de --disable-log-requests -> 0.30.0'da yok
API_BUGS = [
    (r"generate\([^)]*max_new\s*=", "generate(max_new=) YANLIS ADI",
     "max_new_tokens kullanilmali"),
    (r"--disable-log-requests", "--disable-log-requests ESKI",
     "vLLM 0.30: kaldirilmis"),
    (r"vllm serve|api_server", "vLLM sunucusu calistirilmiyor",
     "5 kosuda ayağa kalkmadi; dogrudan transformers yolu"),
    (r"XFORMERS", "XFORMERS backend gecersiz",
     "vLLM 0.30 listesinde yok; TRITON_ATTN gerekir"),
    # PyO3: safetensors/tokenizers RUST modulleridir, surec basina
    # yalnizca bir kez baslatilabilir. sys.modules'dan dusurulup
    # yeniden import edilemez (kosu 10'da PyO3 hatasi verdi).
    (r"del\s+_?sys\.modules", "sys.modules temizligi YAPILMAZ",
     "PyO3 modulleri tekrar baslatilamaz; siralama kullan"),
    (r"--no-deps", "pip --no-deps kullanilmiyor",
     "bagimlilik cozucu calissin (v9 safetensors hatasi)"),
]

# Sisteme ozgu — GPU vLLM SUNUCUDA calisiyor, notebook yalnizca HTTP
# konusuyor. Bu yuzden cuda senkronizasyonu GEREKMEZ; olcum duvar
# saatiyle yapilir ve kuyruk maliyeti icerir (notebook'ta not
# düşülmüştür).
SYS_MUST = [
    # vLLM sunucu YOLU KAPALI (5 kosu kanitli). Bu yuzden sunucu
    # bayraklari ARANMAMALI; aksine sunucunun KULLANILMADIGI
    # kayit altina alinmali.
    ('"vLLM sunucusu: 5 kosuda ayağa kalkamadi"', "vLLM karari kayitli"),
    ("vLLM sunucusu denenmiyor", "sunucu denenmiyor (beklenen)"),
    ("VLLMModel", "vLLM saglayicisi tanimli (kullanilmiyor ama var)"),
    ("LocalTransformersModel", "TEK yol: surec-ici saglayici"),
    ("output_loading_info=True", "agirlik sayimi guvenligi"),
    ('"pip", "uninstall"', "paketler once KALDIRILIYOR (kirik dosya kalmasin)"),
    ("import shutil", "shutil import edildi"),
    # PyO3 tuzagi: safetensors/tokenizers RUST modulleridir ve surec
    # basina yalnizca bir kez baslatilabilir. sys.modules temizligi
    # YAPILMAZ; dogru cozum SIRALAMA: kurulum, ilk import'tan once.
    ("1) ORTAM + KURULUM", "kurulum + import ORDAM (sirali)"),
    ("--no-cache-dir", "pip onbellegi kullanilmiyor"),
    ("transformers==5.18.0", "transformers surumu sabit"),
    ("safetensors>=0.6.0", "safetensors surumu sabit (backend icin)"),
    ("'backend=' + str('backend' in p or 'device' in p)",
     "safe_open imzasi dogrulanip RAPORLANIYOR"),
    ("st_sz < 2 * 2**30", "agirlik dosyasi boyutu ONCEDEN dogrulanuyor"),
    ("rastgele agirlik", "eksik agirlik riski raporlaniyor"),
    ("weights_gb", "agirlik boyutu rapora yaziliyor"),
    ("import shutil", "shutil import edildi"),
    # graph katlama: Graph.apply() SOZLUK bekliyor (kosu 11'de
    # "Event object is not subscriptable" verdi)
    ("g.apply(e.to_dict())", "Graph.apply() sozluk aliyor (to_dict)"),
    ("g.status", "durum g.status sozlugunden okunuyor"),
    ("dead_letters", "OLU MEKTUPLARI raporlaniyor"),
    ("g.conflicts", "celiskiler raporlaniyor"),
    ("g.version", "surum haritasi raporlaniyor"),
    ("max_attempts=3", "retry'ye izin veriliyor (sema geri bildirimi)"),
    # performans: yerel saglayici + ikinci replika
    ('device_map="cuda:1"', "ikinci replika cuda:1'e"),
    ("LOCAL is not None", "performans yerel modeli bekliyor"),
    ("torch.cuda.memory_allocated(1)", "replika B VRAM'i raporlaniyor"),
    # Rapor KALICILIGI: kosu 14'te rapor dosyasi son adimda yazildigi
    # icin 10. adimdan sonraki bir hata tum olcumleri sildi ve dosya
    # hic olusmadi. Artik her adimdan sonra yaziliyor.
    ("def save_report():", "rapor kaydetme fonksiyonu var"),
    ("    save_report()          #", "done() icinde rapor yaziliyor"),
    ("OUT_JSON = WORK", "tek rapor yolu (OUT_JSON)"),
    # Cikti senkronizasyonu: 8.4 GB model /kaggle/working'te oldugu
    # icin Kaggle raporu ATIYORDU (kosu 14 ve 15). Agirliklar silinir.
    ("agirlik dosyalari silindi", "agirliklar cikti oncesi siliniyor"),
    ('freed / 2**30', "kazanilan alan raporlaniyor"),
    ("shutil.rmtree(d2", "onbellek klasorleri de temizleniyor"),
    ("except Exception as exc:  # noqa: BLE001\n        fail(f\"determinism:",
     "determinism adimi try/except icinde"),
    ("Mathematician", "matematikci ajani"),
    ("Adversary", "adversary ajani"),
    ("fold.Graph", "graph katlama"),
    ("SRC_B64", "gomulu kaynak kullanimi"),
    ("perf_counter", "sure olcumu (duvar saati)"),
    ("tok_s", "hiz olcumu"),
    ("concurrency_gain", "eszamanlilik olcumu"),
    ("reinmann_t4x2_system.json", "sonuc dosyasi yaziliyor"),
]

# Her notebook'ta OLMAMASI gerekenler
MUST_NOT = [
    ("KAGGLE_API_TOKEN", "gizli anahtar"),
    ("datasets download", "kaggle dataset indirme"),
    ("git clone", "git clone"),
    ("UserSecretClient", "kaggle secret"),
]

# Gerekli dosyalar (gomulu zip icinde)
SRC_REQUIRED = [
    "src/reinmann/agents/mathematician/agent.py",
    "src/reinmann/agents/adversary/agent.py",
    "src/reinmann/core/response.py",
    "src/reinmann/core/event.py",
    "src/reinmann/core/schema.py",
    "src/reinmann/graph/fold.py",
    "src/reinmann/llm/registry.py",
    "src/reinmann/llm/roles.yaml",
    "src/reinmann/llm/base.py",
    "src/reinmann/llm/providers/vllm_http.py",
    "src/reinmann/llm/providers/local_transformers.py",
    "src/reinmann/agents/schemas/proof_attempt.json",
    "src/reinmann/agents/schemas/attack_report.json",
    "src/reinmann/prompts/roles/mathematician.en.md",
    "src/reinmann/prompts/roles/adversary.en.md",
    "models/MANIFEST.yaml",
    "spec/statuses.json",
    "spec/status_transitions.json",
    "spec/attack_taxonomy.json",
    "spec/event_contract.json",
]


def main() -> int:
    total_pass = total_fail = 0

    for label, path, embedded in NOTEBOOKS:
        print("=" * 70)
        print(f"NOTEBOOK: {label}  ({path.name})")
        print("=" * 70)

        P: list[str] = []
        F: list[str] = []

        def chk(name, cond, detail=""):
            (P if cond else F).append(name)
            print(f"  [{'OK ' if cond else 'HATA'}] {name}"
                  + (f"  -> {detail}" if detail else ""))
            return cond

        if not path.exists():
            chk("dosya var", False, str(path))
            print("\n  once: python tools/make_notebook.py\n")
            total_pass += len(P)
            total_fail += len(F)
            continue
        chk("dosya var", True, f"{path.stat().st_size} bayt")

        try:
            nb = json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            chk("JSON gecerli", False, str(e)[:80])
            total_pass += len(P)
            total_fail += len(F)
            continue
        chk("JSON gecerli", isinstance(nb.get("cells"), list),
            f"{len(nb.get('cells', []))} hucre")
        chk("nbformat 4", nb.get("nbformat") == 4)
        chk("hucre yapisi", all("source" in c and "cell_type" in c
                             for c in nb["cells"]))

        cells_src = ["".join(c["source"]) for c in nb["cells"]]
        code = "\n".join("".join(c["source"]) for c in nb["cells"]
                         if c["cell_type"] == "code")

        # --- gomulu icerik ------------------------------------------------
        print(f"\n>> gomulu icerik ({embedded})")
        if embedded == "PROMPTS":
            pc = [s for s in cells_src if "PROMPTS = _json.loads" in s]
            chk("PROMPTS hucresi var", len(pc) == 1,
                f"{len(pc[0])} karakter" if pc else "yok")
            if pc:
                m = re.search(r"PROMPTS = _json\.loads\(r'''(.*?)'''\)",
                              pc[0], re.S)
                chk("PROMPTS govdesi okundu", m is not None)
                if m:
                    d = json.loads(m.group(1))
                    pdir = ROOT / "src" / "reinmann" / "prompts" / "roles"
                    chk("9 rol gomuldu", len(d) == 9, f"{len(d)} rol")
                    chk("hepsi bos degil", all(v.strip()
                                              for v in d.values()))
                    drift = [r for r, v in d.items()
                             if (pdir / f"{r}.en.md").exists()
                             and (pdir / f"{r}.en.md").read_text(
                                 encoding="utf-8") != v]
                    chk("repo ile ayni (kopma yok)", not drift, f"{drift}")
        else:
            sc = [s for s in cells_src if "SRC_B64 = (" in s]
            chk("SRC_B64 hucresi var", len(sc) == 1,
                f"{len(sc[0])} karakter" if sc else "yok")
            if sc:
                m = re.search(r"SRC_B64 = \((.*?)\n\s*\)", sc[0], re.S)
                chk("SRC_B64 govdesi okundu", m is not None)
                if m:
                    b64 = "".join(re.findall(
                        r"'([A-Za-z0-9+/=]*)'", m.group(1)))
                    chk("base64 bos degil", len(b64) > 1000,
                        f"{len(b64)} karakter")
                    try:
                        raw = base64.b64decode(b64)
                        with zipfile.ZipFile(io.BytesIO(raw)) as z:
                            names = z.namelist()
                        chk("zip acildi", True,
                            f"{len(names)} dosya, {len(raw) / 1024:.1f} KB")
                        miss = [n for n in SRC_REQUIRED if n not in names]
                        chk("zip icinde zorunlu dosyalar", not miss,
                            f"{len(SRC_REQUIRED) - len(miss)}/"
                            f"{len(SRC_REQUIRED)}"
                            if not miss else f"EKSIK: {miss}")
                        # gercekten python mu
                        npy = [n for n in names if n.endswith(".py")]
                        chk("python dosyalari gomuldu", len(npy) >= 15,
                            f"{len(npy)} .py")

                        # --- ICERIK TAZELIGI (kosu 13'te hata verdi) ----
                        # OLCULEN: aggregate surum duzeltmesi yapildi,
                        # dataset yuklendi, notebook tekrar GONDERILDI
                        # — ama make_notebook.py CAGRILMAMISTI. Notebook
                        # icindeki SRC_B64 ESKI kodu tasiyordu; Kaggle'da
                        # ayni hata TEKRAR ETTI ve 40 dk GPU kotu gitti.
                        #
                        # Dosya VARLIGI yeterli kanit degil; ICERIK repo
                        # ile birebir ayni olmali.
                        stale = []
                        for n in names:
                            if not n.endswith(".py"):
                                continue
                            sp = ROOT / n
                            if not sp.exists():
                                continue
                            # BAYT bazli karsilastirma. OLCULEN: once
                            # metin karsilastirmasi kullanildi ve CRLF/LF
                            # farki (126 satir) YANLIŞ "eskimis" uretti —
                            # dosyalar bayt bayt ayniydi. read_text()
                            # evrensel satir sonlarini normalize eder.
                            with zipfile.ZipFile(io.BytesIO(raw)) as zz:
                                cur = zz.read(n)
                            if cur != sp.read_bytes():
                                stale.append(n)
                        chk("gomulu kaynak repo ile BIREBIR ayni",
                            not stale,
                            f"{len(names)} dosya denetlendi" if not stale
                            else f"ESKIMIS {len(stale)}: {stale[:4]} — "
                                 f"'python tools/make_notebook.py' "
                                 f"calistir")
                    except Exception as e:  # noqa: BLE001
                        chk("zip acildi", False,
                            f"{type(e).__name__}: {str(e)[:60]}")

        # --- icerik denetimi ----------------------------------------------
        print("\n>> icerik denetimi")
        for frag, name in COMMON_MUST:
            chk(name, frag in code)
        extra = BENCH_MUST if embedded == "PROMPTS" else SYS_MUST
        for frag, name in extra:
            chk(name, frag in code)
        for frag, name in MUST_NOT:
            chk(f"{name} YOK", frag not in code)

        # --- bilinen API hatalari -----------------------------------------
        # Bunlar birer kosuda 1-2 saat GPU kotu yakti. Kod metninde
        # gorundugu icin YERINDE yakalanir.
        print("\n>> bilinen API hatalari (tekrar korumasi)")
        # Yorum satirlarini HARIC TUT: duzeltme notlari hatayi
        # sozde icerir ("once --disable-log-requests vardi"), ve test
        # kendi aciklamasini hata sanirdi.
        code_nc = "\n".join(
            ln for ln in code.splitlines() if not ln.strip().startswith("#"))
        for pat, name, fix in API_BUGS:
            hit = re.search(pat, code_nc)
            chk(f"{name} YOK", hit is None,
                f"bulundu: {hit.group(0)[:40]}" if hit else
                f"dogru: {fix}")

        # --- hucre sirasi --------------------------------------------------
        print("\n>> hucre sirasi")
        need_early = "PROMPTS = _json.loads" if embedded == "PROMPTS" \
            else "SRC_B64 = ("
        i_emb = next((i for i, s in enumerate(cells_src)
                      if need_early in s), None)
        i_imp = next((i for i, s in enumerate(cells_src)
                      if "import torch" in s), None)
        chk("gomulu icerik var", i_emb is not None, f"hucre {i_emb}")
        chk("torch importu var", i_imp is not None, f"hucre {i_imp}")
        if i_emb is not None and i_imp is not None:
            chk("gomulu icerik torch'tan ONCE", i_emb < i_imp,
                f"{i_emb} < {i_imp}")

        # --- her hucre derleniyor mu --------------------------------------
        print("\n>> hucre butunlugu")
        bad = []
        for i, c in enumerate(nb["cells"]):
            if c["cell_type"] != "code":
                continue
            try:
                compile("".join(c["source"]), f"c{i}", "exec")
            except SyntaxError as e:
                bad.append(f"hucre {i}: {e}")
        chk("tum kod hucreleri derleniyor", not bad, "; ".join(bad)[:180])

        print(f"\n{label}: {len(P)} gecti, {len(F)} kaldi")
        if F:
            for f in F:
                print(f"  - {f}")
        total_pass += len(P)
        total_fail += len(F)
        print()

    print("=" * 70)
    print(f"TOPLAM: {total_pass} gecti, {total_fail} kaldi")
    if total_fail:
        print("Notebook'lar Run All'a HAZIR DEGIL.")
        print("=" * 70)
        return 1
    print("Her iki notebook da Run All'a hazir.")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
