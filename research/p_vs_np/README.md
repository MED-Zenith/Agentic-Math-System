# REINMANN — P vs NP Aktif Araştırma Çalışma Alanı

Bu dizin, Project REINMANN'ın sıfır maliyetli, çoklu motorlu (SymPy + Python-FLINT + Z3 SMT + SciPy HiGHS LP + PySAT CaDiCaL195 + Galois GF(p) + Lean 4.34.1 + ücretsiz OpenRouter LLM zinciri) **P vs NP ve Hesaplamalı Karmaşıklık** aktif araştırma ortamıdır.

## 1. Anayasal Kurallar & Bariyer Güvenliği (`INV-01`, `NC-17..NC-22`)

1. **Sahte İspata Sıfır Tolerans:** Hiçbir LLM çıktısı veya sonlu sayısal/SAT/Z3 tanığı tek başına `P != NP` veya `P = NP` ilanı sayılmaz (`is_sufficient_for_p_neq_np = False`).
2. **Dört Temel Engel Denetimi (`ComplexityBarrierGate`):**
   - **Relativization (Baker–Gill–Solovay 1975, `NC-17`)**
   - **Natural Proofs (Razborov–Rudich 1997, `NC-18`)**
   - **Algebrization (Aaronson–Wigderson 2009, `NC-19`)**
   - **Monotone-to-General Overreach (Tardos 1988, `NC-20`)**
   - Ayrıca sonlu SAT taramasının asimptotik kanıt sayılması (`NC-21`) ve Karp–Lipton PH çökmesi sıçraması (`NC-22`) kod düzeyinde reddedilir.
3. **Sıfır Maliyet (`:free` OpenRouter Kilidi):** `OpenRouterModel`, yalnızca `:free` sonekli modelleri veya `openrouter/free` yönlendiricisini kabul eder; ücretli modeller `ValueError` fırlatır.

## 2. Kurulu Araç ve Çözücü Yığını

| Katman | Araç / Kütüphane | Görev |
| :--- | :--- | :--- |
| **Sembolik & Interval Kahin** | `SymPy 1.14.0`, `mpmath 1.3.0`, `python-flint 0.9.0` | Kesin rasyonel Fourier-Walsh spektrumu, Hessian rankı, Arb aralığı |
| **Track 1 — Meta-Karmaşıklık (MCSP)** | `z3-solver` ([p_vs_np_workbench.py](../../src/reinmann/experiments/p_vs_np_workbench.py)) | `B2` / `NAND` bazında kesin minimum devre sentezi + Python çapraz kontrol |
| **Track 2 — Yaklaşık Derece (Dual LP)** | `scipy` HiGHS `linprog` | $\widetilde{\deg}_\varepsilon(f)$ minimax LP ve primal artık doğrulaması |
| **Track 3 — Sonlu Cisim Cebri (GCT/Smolensky)** | `galois` + `numba` | $\mathbb{F}_p$ vs $\mathbb{Q}$ rank düşüşü, Hessian mod-$p$ ve $\deg_{\mathbb{F}_p}(f)$ |
| **Track 4 — İspat Karmaşıklığı (CDCL/DRAT)** | `python-sat` (`Cadical195`) | `PHP_h^p` UNSAT DRAT izleri + `NC-21` ampirik etiketleme |
| **Track 5 — Formal Çekirdek** | `Lean 4.34.1` (`F:\elan\bin\lean.exe`), `F:\mathlib4` | [PvsNP.lean](../../proofs/lean/PvsNP.lean) (`0 sorry`, gerçek çekirdek onayı) |

## 3. Hızlı Başlangıç Komutları (PowerShell)

### Ortamı Etkinleştirme ve Teşhis
```powershell
. .\research\p_vs_np\activate_pvsnp_env.ps1
.\.venv\Scripts\python.exe -m reinmann pvsnp-env
.\.venv\Scripts\python.exe scripts\pvsnp_env_doctor.py
```

### 5-Hatlı Frontier Baseline Deneyini Çalıştırma
```powershell
.\.venv\Scripts\python.exe research\p_vs_np\experiments\run_frontier_baseline.py
```
Çıktı sertifikaları `research/p_vs_np/artifacts/frontier_baseline.json` dosyasına yazılır.

### Tekil CLI ve Pilot Araçları
```powershell
.\.venv\Scripts\python.exe -m reinmann check
.\.venv\Scripts\python.exe -m reinmann analyze-circuit --func PARITY --n-vars 4
.\.venv\Scripts\python.exe -m reinmann certify-permanent --dim 3
.\.venv\Scripts\python.exe -m reinmann run-pvsnp-pilot --func PARITY --n-vars 4
.\.venv\Scripts\python.exe -m reinmann run-pvsnp-pilot --func PARITY --n-vars 4 --live --free-openrouter-only
```

### Bilgi Tabanı Yönetimi (`78`+ kayıt) ve Otonom Ücretsiz Soak Koşusu
```powershell
.\.venv\Scripts\python.exe -m reinmann kb-search --query "Magnification"
.\.venv\Scripts\python.exe -m reinmann kb-add --title "Yeni Not" --category CIRCUIT_LOWER_BOUNDS --statement "..."
.\.venv\Scripts\python.exe -m reinmann kb-ingest-inbox --inbox-dir inbox
.\.venv\Scripts\python.exe scripts\run_p_vs_np_soak.py --duration 60 --slot or-ernie-5.5-flash-free --free-openrouter-only
```

## 4. Dosya Haritası
- [OPEN_PROBLEMS_BOARD.md](notes/OPEN_PROBLEMS_BOARD.md): 5 saldırı hattı, KB bağlantıları ve bariyer eşleşmeleri
- [activate_pvsnp_env.ps1](activate_pvsnp_env.ps1): PowerShell oturum ortamı aktivasyonu (`ELAN_HOME`, `MATHLIB_DIR`, `REINMANN_DEFAULT_SLOT`)
- [run_frontier_baseline.py](experiments/run_frontier_baseline.py): 5 deterministik hattın tam başlangıç koşusu
- [PvsNP.lean](../../proofs/lean/PvsNP.lean): Lean 4.34.1 çekirdek-onaylı P vs NP kanıt temeli
- [p_vs_np_workbench.py](../../src/reinmann/experiments/p_vs_np_workbench.py): Z3 / SciPy / Galois / PySAT / Lean 4 tezgâh modülü
