# REINMANN Ajan Sistemi — Teknik Devir Dokümanı

**Amaç:** Bu doküman, REINMANN projesinin ajan sistemini başka bir yapay zekâ modeline
devretmek için hazırlanmıştır. Okuyan modelin hiçbir ön bilgisi olmadığı varsayılır.

---

## 1. Proje nedir?

REINMANN, analitik sayılar kuramı (Riemann hipotezi çevresi) üzerinde **otonom
matematik araştırması** yapan bir ajan sistemidir. Temel fikir: LLM ajanları serbestçe
ispat taslağı üretir ama **hiçbir LLM çıktısı doğrulanmadan "kanıt" sayılmaz**; asıl
doğrulama deterministik kâhinlerde (SymPy sembolik cebir, FLINT/Arb aralık-topu
aritmetiği, Lean) yapılır. Sistem "uydurma" üretmeyi engellemek için değil,
uydurmayı **sertifikasyon katmanında yakalamak** için tasarlanmıştır.

Depo kökü: `C:\Users\cagla\OneDrive\Belgeler\GitHub\Reinmann` — paket: `src/reinmann/`.

---

## 2. Mimari katmanlar (üstten alta)

```
spec/            → sözleşmeler (roles.json, permissions.json, event_contract.json)
agents/ (src/…)  → 11 rol paketi; LLM çağrısı + olay üretimi
core/            → Event zarfı, response parse, provenance zorlaması
llm/             → provider soyutlaması (registry + MANIFEST slot'ları)
graph/           → çift graf: SpeculationGraph + ResearchGraph + VerificationFirewall
verify/          → CAS oracle (SymPy), FLINT/Arb oracle, Lean scaffold
catalog/         → SQLite lemma kataloğu (claims/attempts normalizasyonu)
bus/             → olay dağıtımı (ajanlar doğrudan konuşmaz)
policy·gate·scheduler·metrics·audit·telemetry → servisler (ajan DEĞİL)
```

Kritik ayrım: `graph/`, `verify/` gibi servisler **ajan değildir**. Ajanlar yalnızca
**olay üretir**; durumu yalnızca `graph/` yazar/katlar (INV-04).

---

## 3. Ajan katmanı (`src/reinmann/agents/`)

### 3.1 Roller (11)
| Rol | Kimlik | Tip | Görev |
|---|---|---|---|
| Mathematician | `R:MATHEMATICIAN` | LLM | Teorik çekirdek; ispat taslağı, ayrıştırma (T→L1,L2,L3). KANITLANAN/KANITLANMAYAN/ARAŞTIRMA_FİKRİ katmanlarını **zorunlu** ayırır |
| Adversary | `R:ADVERSARY` | LLM | Taslaklara saldırır; kusur mekanizması raporlar |
| Skeptic | `R:SKEPTIC` | LLM | Varsayım bağımlılığı denetimi |
| Verifier | `R:VERIFIER` | LLM+arama | Bağımsız yeniden inşa, paket doğrulama |
| Proof Engineer | `R:PROOF_ENGINEER` | LLM+Lean | Lean formalizasyonu iste/üret |
| Hypothesis Generator | `R:HYPOTHESIS_GENERATOR` | LLM | Sanı üretme/revize/geri çekme |
| Researcher | `R:RESEARCHER` | LLM | Literatür araştırma raporu |
| Library Curator | `R:LIBRARY_CURATOR` | LLM+analiz | Hata örüntüsü türetme, kütüphane kaydı |
| Reporter | `R:REPORTER` | salt-okunur | Merge paketi/rapor; iddia üretmez |
| Experimentalist | `R:EXPERIMENTALIST` | hesaplama (CPU) | SymPy/mpmath/Arb ile sertifikalı sayım; **LLM kullanmaz** |
| Orchestrator | `R:ORCHESTRATOR` | kontrol düzlemi | Görev dağıtımı, koordinasyon |

**Dürüstlük notu:** 11 rol tanımlı ama fiilen kanıtlanmış akış
**Mathematician → Adversary → Formatter + Experimentalist**'tir. Diğer rollerin
büyük kısmı iskelet düzeyindedir (`.gitkeep` ile işaretli).

### 3.2 Her rolden beklenen 7 kural (`agents/base.py` docstring)
1. **Durumsuz** — durum kendi sandbox'ında; global graph'e yazamaz (INV-11).
2. **Doğrudan konuşmaz** — rol rolle mesajlaşmaz; olay üretir, `bus/` dağıtır (INV-03).
3. **Durum yazmaz** — `graph/` hesaplar/yazar (INV-04).
4. **Provenance zorunlu** — eksikse olay OLUŞMAZ (INV-13).
5. **Bağlam = işaretçi listesi** — tam geçmiş gömülmez (INV-12).
6. **Kendini doğrulamaz** — `S:KERNEL_CHECKED` üretemez (INV-01).
7. **Güven puanı yayınlamaz** — belirsizlik yapısal alanlarla raporlanır (INV-14).

### 3.3 Çalıştırma zinciri (`Agent.run`, base.py)
```
girdi olayları → rol istemi (İngilizce prompt, INV-32) → model.generate
→ parse (core/response.extract) → şema denetimi (JSON şema) → çıktı olayları
```
- Hatalar sessizce yutulmaz: `TRUNCATED`, `SCHEMA_INVALID`, `PROVIDER_ERROR` ayrı
  sınıflandırılır; `Request.with_feedback()` ile hata modele geri bildirilir,
  max 3 deneme, üstel backoff (0-4-16 sn).
- Provider istisnaları ajanı **öldüremez** (GLM denetim düzeltmesi F4.2).
- Ham model çıktısı bilerek saklanır (`AgentResult.raw_text`) — eğitim verisi ve
  hata analizi buna dayanır.
- `task_strip_schema=True`: istemdeki şema bloğu kırpılır (~800 token tasarrufu;
  kesilme riski ölçülerek düşürüldü).

---

## 4. Olay zarfı ve izinler (`core/event.py`)

- Her çıktı, merkezi zarf kurucuyla `Event`'e çevrilir; provenance alanları
  (model ailesi, sıcaklık, seed, `prompt_hash`, toolchain, correlation/causation id)
  zorunludur — eksikse `EventError`.
- `ALLOWED_EMITTERS`: hangi rolün hangi olayı üretebileceği **spec/event_contract.json'dan
  üretilir** (`tools/make_events.py`, elle yazılmaz). Örnek: `E:KernelCheckPassed`
  yalnızca `PROOF_CHECKER` (INV-01). Aynı aggregate_version'a farklı payload → açık
  çelişki hatası (INV-09), sessiz geçersiz kılma yok.
- Ajanlar `assert_can_emit` ile izin dışı olayda `PermissionError` alır.

---

## 5. LLM katmanı (`src/reinmann/llm/`)

**İlke (INV-23): kod tabanında model adı sabit yazılmaz.**

- `models/MANIFEST.yaml` → **slot** tanımları (id, provider, served_name, context,
  status, ölçümler). Aktif slot'lar: `nemotron-550b` (NVIDIA), `glm-5.3` (NVIDIA,
  `z-ai/glm-5.3`), `space-bunny-alpha` (OpenRouter), `math-v3` (yerel Ollama/vLLM).
- `llm/roles.yaml` → rol→slot ataması + sampling (temperature/top_p/num_predict) +
  şema adı. Model değiştirmek = slot değiştirmek; **kod değişmez**.
- `REINMANN_DEFAULT_SLOT` env değişkeni slot seçimini dışarıdan ezer.
- `registry.model(role_id)` provider'a göre sınıf üretir: `ollama` /
  `openai_compatible` (varsayılan), `vllm`, `nvidia` (NvidiaNimModel,
  `https://integrate.api.nvidia.com/v1`, `NVIDIA_API_KEY`), `openrouter`.
- Sözleşme: sağlayıcı ham metni kendisi parse edip `Extracted` döndürür (INV-29);
  kirletici temizleme tek yerde.
- Şemalar: `src/reinmann/agents/schemas/*.json` (proof_attempt, attack_report,
  lean_package, hypothesis, skeptic_review, verifier_package, research_report,
  failure_pattern).

---

## 6. Doğrulama ve graf katmanı

- **Çift graf:** `SpeculationGraph` (keşif düğümleri: TESTABLE_CONJECTURE,
  EMPIRICALLY_SUPPORTED, COUNTEREXAMPLE_CANDIDATE, INCONCLUSIVE) ve
  `ResearchGraph` (kanıt DAG). Aralarında **VerificationFirewall** var: sadece
  `ORACLE_VERIFIED` + artifact hash taşıyan düğümler kanıt grafına terfi eder;
  diğerleri engellenir ama silinmez.
- **Kâhinler:** `verify/cas_oracle.py` (SymPy sembolik özdeşlikler, artifact hash'li),
  `verify/flint_arb_oracle.py` / `certified_isolation.py` (aralık-topu aritmetiğiyle
  **sertifikalı kök sayımı**: argüman prensibi; [14,100]→29 kök = bilinen N(100) ile
  uyumlu; sertifikalanamayan paneller dürüstçe UNKNOWN).
- **Katalog:** `catalog/lemma_catalog.py` — SQLite, `claims`/`attempts` ayrık
  (şema v13, 27 tetikleyici, `BEFORE DELETE` korumaları). Durum döngüsü:
  OPEN → … → `VERIFIED_COMPUTATION` (≥1 ORACLE_VERIFIED/INTERVAL_CERTIFIED denemesi
  + REFUTED yokluğu) veya KNOWN_THEOREM/FALSE_KNOWN. Kaçak tespit edilen çıktılar
  **karantinaya** gider.
- **Negatif kontroller: Astra suiti (8/8):** bilinen hatalı sahte girdiler sisteme
  enjekte edilir; hedef hepsinin engellenmesi (şu an 8/8 DEFENDED).

---

## 7. Kanıtlanmış boru hattı akışı (Round 16 itibarıyla)

1. `Mathematician.request_zero_inventory` → olay
2. `Experimentalist` → `certified_zero_count` (Arb/argüman prensibi) →
   `line_inventory` + envanter çapraz kontrolü
3. Soak runner'da LLM akışı: Pass 1 Mathematician serbest çıkarım →
   (şema tutmazsa) Pass 2 Formatter katı şema → kaçak taraması (ilk-şahıs
   planlama metni tespiti, matematik izin listeli) → Adversary denetimi →
   CAS oracle → firewall terfisi → katalog kaydı.

Araştırma konuları `curriculum/milestones.py`'den gelir (de Bruijn–Newman ısı akışı,
PDE konvansiyonu: `∂t H + 1/4 ∂xx H = 0`, Λ ≤ 0.22).

---

## 8. Kanıt durumu (ölçülenler)

- **72/72 test PASS** (`tests/`, pytest).
- Nemotron-550B soak: 30.96 dk, 38 tur, 96.089 token, **%0.0 format reddi**
  (`reports/nemotron_soak_report.json`).
- GLM-5.3 kısa soak (14 Eki 2026): 1 tur, %0 format reddi, ORACLE_VERIFIED +
  firewall terfisi; ancak **tur başına ~8 dk** (NVIDIA gecikmesi). Pass 1 şemayı
  kaçırdı, Pass 2 Formatter kurtardı. Raporlar: `reports/glm_soak_report.json`,
  `reports/glm_soak_live.md`.
- Sonnet 5.5 hakemli denetim: Faz 0 **Şartlı Kabul**, Faz 1 onaylı. Log/rapor
  kök-neden analizi belgelenmiş (FileHandler(mode="w") hatası bulunup düzeltildi).

---

## 9. Bilinen zayıflıklar (dürüst liste)

1. **İki paralel ajan mimarisi:** `agents/base.py` (şemalı `Agent` sınıfı; ama
   **betonda alt sınıf yok** — hiçbir dosya `class X(Agent)` içermiyor) ve ayrı,
   sade sınıflar (`agents/mathematician/agent.py` gibi, `bus.events` kullanan).
   Hangisi "canon" netleşmemiş. Bakım borcu.
2. `_version_hint`: sınıf-düzeyi, bellek-içi; restart'ta sıfırlanır —
   event-sourced sistemde gri alan.
3. `_strip_schema` satır-bazlı parantez sayımıyla kırpıyor; prompt formatı değişirse
   sessizce yanlış kırpabilir.
4. Rollerin çoğu iskelet; çalışan akış 4 rol.
5. GLM-5.3'te API gecikmesi yüksek; uzun soak için tur-sayısı tabanlı limit önerilir.

---

## 10. Nasıl çalıştırılır

```powershell
# Ortam
.venv\Scripts\python.exe           # sanal ortam hazır
# .env: NVIDIA_API_KEY, OPENROUTER_API_KEY, KAGGLE_* ... (ROOT/.env)

# Model değiştirmeden slot seçimi
$env:REINMANN_DEFAULT_SLOT = "glm-5.3"   # veya nemotron-550b, math-v3, ...

# Sağlık + smoke test
.venv\Scripts\python.exe scratch\smoke_glm53.py

# Tam soak (dakika cinsinden)
.venv\Scripts\python.exe scripts\run_glm_soak.py --duration 15

# Testler
.venv\Scripts\python.exe -m pytest tests\ -q   # 72/72 beklenir
```

Raporlar `reports/` altına atomik yazılır; kalp atışı `reports/heartbeat_glm.txt`.

---

## 11. Dosya fihristi (en önemliler)

| Dosya | Ne |
|---|---|
| `src/reinmann/agents/base.py` | Ajan taban sınıfı, 7 kural, retry zinciri |
| `src/reinmann/agents/README.md` | Rol şablonu + kurallar |
| `src/reinmann/core/event.py` | Event zarfı, ALLOWED_EMITTERS |
| `src/reinmann/llm/registry.py` + `roles.yaml` | rol→slot→provider çözümleme |
| `models/MANIFEST.yaml` | slot'lar, ölçümler, model kartları |
| `src/reinmann/graph/{speculation_graph,research_graph,firewall}.py` | çift graf + güvenlik duvarı |
| `src/reinmann/verify/{cas_oracle,certified_isolation,flint_arb_oracle}.py` | deterministik kâhinler |
| `src/reinmann/catalog/lemma_catalog.py` | SQLite bilgi kataloğu |
| `scripts/run_glm_soak.py` / `run_nemotron_soak.py` | soak koşucuları |
| `spec/` | roller, izinler, olay sözleşmesi (tek doğruluk kaynağı) |
| `docs/00-invariants.md` … `docs/90-…` | değişmezler ve tasarım dokümanları |
| `REINMANN_PROJECT_MASTER_STATUS_AND_OBJECTIVE.md` | durum özeti (her round güncellenir) |
| `PROJECT_REINMANN_COMPLETE_SYSTEM_HANDOVER_REPORT.md` | tam devir raporu |

---

## 12. Yeni modele talimat (okuyan AI için)

1. **Sözleşmeler kodun üstündedir:** Rol eklemek = klasör + manifest kaydı; mevcut
   sözleşmeyi değiştirmeden davranış değiştirme.
2. **Model adı koda yazılmaz** (INV-23); slot değiştir.
3. **Doğrulanmamış hiçbir çıktıya "kanıt" deme.** LLM'in işi üretmek, kâhinlerin
   işi onaylamak. Firewall'ı atlamak yasak.
4. **Değişmezleri koru:** INV-01/03/04/09/11/13/14/23/29/32 — `docs/00-invariants.md`.
5. **Sayıları uydurma:** ölçülmemiş metrik `measured: {}` olarak kalır.
6. Test koşmadan "tamam" deme: hedef `72/72 PASS`.
