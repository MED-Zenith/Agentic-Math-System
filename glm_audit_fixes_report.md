# GLM AUDIT DÜZELTMELERİ — NİHAİ RAPOR

**Tarih:** 2026 (GLM 5.3 denetim sonrası 7 fazlı düzeltme planı)
**Kapsam:** Anahtar güvenliği → eval sızıntısı → sertifikasyon sistemi → matematiksel
hatalar → tek durum yolu / fail-open kapılar → bağımlılıklar / CLI → test & doğrulama.
**Yöntem:** Her faz atomik git commit'i ile; her davranış değişikliği test güncellemesiyle
mühürlendi; tüm koşular bu raporda kanıtlı.

---

## 0. Commit Envanteri (19 commit)

| # | Commit | Faz | İçerik |
|---|--------|-----|--------|
| 1 | `d26f7fc` | 0 | Önceden commit'lenmemiş 17 dosyalık WIP anlık görüntüsü (sonraki commit'ler atomik kalsın diye) |
| 2 | `40e600a` | 1.1 | 7 betikteki gömülü API anahtarları env-var'a taşındı; rotasyon checklist'i |
| 3 | `3062682` | 1.2 | Eval sızıntısı temizliği (19.715 kayıt) + benchmark contamination gate |
| 4 | `cd0bdf0` | 2.1 | Üç yönlü scope sözlüğü hizalaması (certificate/firewall/schema_v12) |
| 5 | `54083ec` | — | 31 hiç-commit'lenmemiş çekirdek modül izlemeye alındı (klon kırıktı!) |
| 6 | `ea76aeb` | 2.2 | Kernelsiz VERIFIED yolları kapatıldı (6 dosya + 5 test) |
| 7 | `078f78a` | 2.3+3.2 | Uydurma sertifika değerleri gerçek hesaba bağlandı (C₁, dominated convergence, Simpson kesme hatası, vacuous testler) |
| 8 | `1c560cb` | 3.1 | Gerçek radius hesabı + zero_exclusion kesin hassasiyet |
| 9 | `eb88514` | 3.3+3.4 | ζ kutbu kontur denetimi + LIKE kaçışı |
| 10 | `adeda87` | 4.1 | `or True` totolojileri gerçek iddialara çevrildi |
| 11 | `54288f0` | 4.2+4.3 | Fail-open kapılar (vllm available, done_reason no-op, sağlayıcı istisna kalkanı) + `res.usage.tok_s` hatası |
| 12 | `fed843c` | 5.1 | python-flint bağımlılığı (seçim gerekçesi commit'te) + guarded import |
| 13 | `3e22d8b` | 5.2 | reinmann.cli onarıldı (cli.py + __main__.py) |
| 14 | `1ba9900` | 5.3 | pytest bağımlılık grubu + venv kurulumu + testpaths=["tests"] |
| 15 | `55f9bfb` | 7 | discovery_journal çifte-mojibake sabitleri onarıldı |
| 16 | `d7fe228` | 6.1 | Merkezi number_formatter + telemetri sabit-iddiaları veriye bağlandı |
| 17 | `cb65dfc` | 6.2 | Küratöre dry-run/--yes + zaman damgalı yedek + boş-ezme koruması |
| 18 | `a60e801` | 7 | Pilot'un uydurma sertifika yolu kapatıldı + test sözleşmeleri hizalandı |
| 19 | (bu rapor) | 7.2 | glm_audit_fixes_report.md |

---

## 1. FAZA 1 — Acil Güvenlik

### 1.1 Anahtar rotasyonu — kod tarafı TAMAM, platform rotasyonu KULLANICI ADIMI

**Önceki (tools/curate_mathmax_dataset.py:32):**
```python
OPENROUTER_KEY = "sk-or-v1-..."   # düz metin gerçek anahtar
```
**Sonraki:**
```python
OPENROUTER_KEY = os.environ.get("OPENROUTER_API_KEY", "")
if not OPENROUTER_KEY:
    raise SystemExit("OPENROUTER_API_KEY ortam degiskeni ayarli degil (bkz. docs/SECURITY_ROTATION.md)")
```

- **7 dosya** temizlendi (audit'in bulduğu 5 + taramada bulunan ek 2:
  `test_qwen_cloud.py`, `test_qwen_concurrency.py` — aynı qwencloudapi anahtarı).
- **Git geçmişi doğrulamayla TEMİZ:** `sk-or-v1-`, `nvapi-`, `sk-ws-`, `kaggle:CiU`,
  Lightning/KGAT değer önleri tüm geçmişte 0 eşleşme → **filter-repo gerekmedi**
  (kanıt `docs/SECURITY_ROTATION.md`'de).
- **.env içinde anahtar YOKTU** (yalnız URL/model adları) — kullanıcı promptundaki
  varsayım düzeltildi.
- **Yapılamayan:** platformlarda yeni anahtar üretimi/revoke **kullanıcıya ait**
  (checklist: OpenRouter, NVIDIA, qwencloudapi, Kaggle KGAT, Lightning, Kaggle-proxy).
  `WANDB_API_KEY`/`HF_TOKEN`/`ANTIGRAVITY_API_KEY` depoda ve geçmişte yok.

### 1.2 Aimeville / eval sızıntısı — TAMAM

- **Tarama:** `Aimeville` 13 dosyada bulundu; MATH-500/ProofNet parmak izleriyle
  birlikte **18 eğitim dosyasında 19.715 kirli kayıt** tespit edildi (audit'in
  bildirdiği 6 dosyadan fazlası — MATH-500 downstream'e yayılmıştı).
- **Temizlik:** `tools/decontam_eval_sets.py --apply` — satır bazlı atomik yazım;
  silinen her kayıt `<dosya>.contam_removed.jsonl` karantina yedeğinde korunur
  (geri yüklenebilir, veri kaybı yok). Örn. `clean_dataset_for_kaggle.jsonl`:
  3962 → 1766 satır (2196 kirli çıkarıldı).
- **Doğrulama:** `Aimeville` artık yalnız eval kaynaklarında + meşru benchmark
  raporunda; `--check` kapısı **exit 0** (tüm dosyalar TEMİZ).
- **Pipeline kapısı:** `run_official_benchmark.py` koşum öncesi `contamination_gate()`
  çağırır — kirli korpusla benchmark **başlamayı reddeder** (exit 2).
- **Sonuç:** `reports/official_benchmark_results.json` içindeki eski AIME-2024 +
  MATH-500 skorları geçersizdir (kirli korpus ezberini ölçüyordu).

---

## 2. FAZA 2 — Sertifikasyon Sistemi

### 2.1 Üç yönlü kapsam sözlüğü — TAMAM

**Önceki:** certificate.py LEAN_KERNEL tanımlıyordu; firewall.py yalnız 4 kapsamı
kabul ediyordu (LEAN_KERNEL sessizce imkânsızdı); schema_v12 ikisini de tanımıyordu.
**Sonraki:** Tek yetkili kayıt defteri `certificate.py::VERIFICATION_SCOPES` +
`PROMOTABLE_SCOPES`; firewall, defterden okur; schema CHECK'leri hizalı
(LEAN_KERNEL, ANALYTIC_QUADRATURE eklendi); `create_certificate` bilinmeyen
kapsamda fail-fast `ValueError`; `verify_certificate_integrity` bilinmeyen kapsamı
reddeder. Kanıt: `test_08_lean_kernel_certificate_promotes` — LEAN_KERNEL sertifika
artık terfi edebiliyor.

### 2.2 Kernelsiz VERIFIED yolları — KAPALI (4 ayrı yol)

**Yol A — firewall lean dalı. Önceki (firewall.py:553-570):**
```python
# Başarılı Lean terfisi
promoted_node = GraphNode(..., status=NodeStatus.VERIFIED, ...)  # kernel HİÇ çalışmadı
```
**Sonraki:**
```python
if certificate is None or certificate.verification_scope != "LEAN_KERNEL":
    raise PermissionError("Kernelsiz VERIFIED yolu kapalı (INV-01): ...")
```

**Yol B — agent_loop uydurma sertifikası. Önceki (agent_loop.py:436-447):**
```python
cert = tool_cert or create_certificate(..., verification_scope="SYMBOLIC_IDENTITY",
                                       payload={"residual": 0})   # hesapsız residual=0
```
**Sonraki:** uydurma üretimi silindi; LEAN_KERNEL sertifikası veya PROMOTABLE oracle
sertifikası yoksa terfi RED + journal OBSTACLE; koşullu iddialar yalnız
PARTIAL_RESULT olarak terfi eder; 0-terfi turu artık "başarılı" sayılmaz.

**Yol C — formal kapı. Önceki (formal_verification_gate.py:155-158):**
```python
return {"passed": True, "output": msg}   # lean yoksa SİMÜLASYON geçiyordu
```
**Sonraki:** boş kod → vacuous `by trivial` şablonu üretimi YOK; ikili yoksa /
timeout → `{"passed": False, "output": "INCONCLUSIVE..."}`; statik denetim mesajı
artık "kernel-check passed" DEMEZ.

**Yol D — Hardy işaret tanığı. Önceki:** ACB zeta topları hesaplanıp ATILIYORDU;
işaretler sabit ve TERS'ti (`+1, -1`; gerçek: Z(14.0)<0, Z(14.2)>0).
**Sonraki:** `Z(t) = e^{iθ(t)}·ζ(1/2+it)` Arb toplarıyla HESAPLANIR (lgamma ile);
işaretler hesaptan gelir; top 0 içerirse `certified=False`; sertifika
INTERVAL_CERTIFIED kapsamında gerçek `bounds` ile, sertifikasız tanıkta üretim reddi.

**Ek:** Robin n=5040 semantiği — önceden iki motor da "eşitsizlik BOZULDU" derse
`verified=True` dönüyordu (5040 bilinen istisna!); artık `ORACLE_REFUTED` +
`verified=False` (kanıt: canlı koşu — 5040→REFUTED, 5041→VERIFIED).
`_persist_artifact` rolleri/aileleri parametrik → INTERVAL_CERTIFIED artifact'ları
DB'ye yazılabiliyor (önceleri CHECK ihlaliyle sessizce yutuluyordu).

### 2.3 Uydurma sertifika değerleri — gerçek hesaba bağlandı

- `dominated_convergence_verified: True` (sabit) → hesaplanan baskınlık örnekleri
  (monoton sönüm + sonlu kuyruk).
- Kuyruk sınırı **C₁ katsayısı** açık hesaplanıp loglanıyor (önceki sessizce 1'di);
  h-azalanlık koşulu doğrulanır; `compute_rigorous_tail_bound_log` eklendi
  (underflow altında sıralanabilir karşılaştırma).
- **Simpson kesme hatası artık sertifikalı topun İÇİNDE** (Richardson
  |S_2N−S_N|/15, çift-adım kuadratür) — önceki top yalnız kuyruk+yuvarlama
  taşıyordu; `discretization_error_bound` alanı eklendi (gerçek değer ~4e-20).
- 3 **vacuous test** (`assertTrue((bool,str) demeti)` — daima truthy) gerçek
  unpack'e çevrildi; açığa çıkan gerçek hata (phase3 payload'ında zorunlu
  `interval_enclosure/bounds/radius` eksikliği) giderildi.
- Sahte `flint-3.1.2` sürüm beyanları gerçek sürümlere bağlandı.

---

## 3. FAZA 3 — Matematiksel Hatalar

| Bulgu | Önceki | Sonraki | Doğrulama |
|---|---|---|---|
| zero_isolation radius (3.1) | `"radius": 0.0` sabit | `2^-radius_bits` gerçek Arb top yarıçapı | canlı koşu: `radius=9.96e-60`, sertifika VALID |
| zero_exclusion uçları (3.1) | `round(x*1000)/1000` sessiz yuvarlama | `fmpq(*float.as_integer_ratio())` tam kesin | test_phase9 7/7 |
| Robin diff radius (3.1) | sabit 0.0 | gerçek `diff.rad()` payload'dan | canlı koşu |
| C₁ + dominated conv. (3.2) | sabitler | açık C₁ + hesaplanan baskınlık | test 28/28 |
| ζ kutbu winding_number (3.3) | belgesiz, sessizce −1 sapma | s=1 kontur içindeyse fail-closed RED + `zeta_pole_excluded` kaydı | kutup içeren dikdörtgen → IsolationError |
| LIKE jokerleri (3.4) | `%/_` kaçışsız | `ESCAPE '\'` ile kaçış fonksiyonu | %/_-li imzalar yalnız kendi gap'ini çözüyor |

---

## 4. FAZA 4 — Tek Durum Yolu & Fail-Open Kapılar

- **`or True` (2 örnek):** sched_check determinizm testi artık gerçek çoklu-küme
  eşitliği iddiası (11/11 geçiyor — plan fonksiyonu gerçekten sıra-bağımsız);
  fold_integration idempotency kontrolü gerçek applied-sayısı ölçümü.
- **vllm health:** boş model listesi artık "available" DEMEZ (`ok = bool(ids) and
  model_id in ids`).
- **done_reason no-op'ları** (vllm + nvidia_nim) dürüst geçişle değiştirildi.
- **Sağlayıcı istisna kalkanı (audit O5):** `Agent.run()` içinde `model.generate`
  try/except'e alındı — socket timeout / bozuk JSON artık ajanı öldürmez;
  `PROVIDER_ERROR` olarak izlenir, standart geri bildirimli retry ile denenir,
  tükenince fail-closed hata döner.
- **`res.usage.tok_s` (run_2h.py:267):** kanarya sonucunun hızı matematikçi
  hizi olarak basılıyordu (+ NameError riski) → `r.usage.tok_s` (bu adımın sonucu).
- **Bare `except:` taraması:** src/ altında sıfır bare except (kanıtlı).

---

## 5. FAZA 5 — Bağımlılıklar & CLI

- **python-flint:** `[verify]` grubuna `python-flint>=0.9.0` eklendi (SEÇİM GEREÇESİ:
  flint_arb_oracle koşulsuz import yaptığı için doğru çözüm beyan etmek; ayrıca
  tool_executor'daki import GUARDED — flint'siz ortamda orkestratör import'ta
  çökmez, flint araçları net mesajla devre dışı kalır).
- **reinmann.cli:** `cli.py` + `__main__.py` yazıldı — `python -m reinmann --help /
  --version / check / scopes` tümü çalışıyor (kanıt: canlı koşu; `check` ortam
  öz-denetimi + tek yetkili scope defterini basar).
- **pytest:** `test` grubu eklendi; venv'e pytest 9.1.1 kuruldu (uv);
  `testpaths=["tests"]` — tools/ altındaki CANLI AĞ betiklerinin pytest
  koleksiyonuna girmesi engellendi.

---

## 6. FAZA 6 — Vitrin & Küratör

- **Merkezi biçimlendirme:** `reinmann/utils/number_formatter.py`
  (fmt_float/fmt_sci/fmt_pct/fmt_tok_s/fmt_duration/fmt_int — deterministik,
  belgelenmiş sözleşme). Telemetri raporu buna geçti.
- **Telemetri dürüstlüğü (audit R16):** "100% Sound", "All promoted nodes
  cryptographically bound" SABİT iddiaları kaldırıldı → bölüm 4 onay kutuları
  VERİDEN hesaplanır (ImplicitRH reddi sayısı, gerçek sertifika hash'i taşımayan
  düğüm listesi, sorry reddi sayısı).
- **Küratör güvenliği (audit H3):** `curate_clean_qwen35_dataset.py` artık
  DRY-RUN varsayılan (`--yes` gerekli), her hedefe zaman damgalı `.bak` yedeği,
  eksik kaynak UYARISI, 0 örnek → yazma REDDİ. **Tespit:** staging'deki
  `reinmann_master_r2_r3.jsonl` daha önceki korumasız bir koşuda EZİLMİŞ
  (eye_sharp ile bayt-özdeş) — data/ kopyasından kurtarılabilir (gerçekleşmiş
  veri kaybı, raporlanan).

---

## 7. FAZA 7 — Test & Doğrulama Sonuçları

### 7.1 Test paketi
```
pytest tests -q  →  236 passed, 5 skipped, 11 subtests passed  (163 sn)
```
- 5 skip: `tests/unit/test_lemma_catalog.py` içindeki ESKİ katalog API'sine
  yazılmış testler (`get/update_status/search/connect_to_event_bus` hiç var
  olmadı) — görünür, gerekçeli skip (gizli borç değil).
- Üretim DB'si test koşularından korundu: `REINMANN_STATE_DB` env override
  (memory modülleri + katalog) → testler DB KOPIASIYLE çalışır; bu oturumun erken
  koşusunun üretim DB'sine bulaştırdığı satırlar temizlendi, DB HEAD'e geri
  yüklendi.

### 7.2 Doğrulama akışları (canlı koşu)
1. **LEAN_KERNEL terfisi:** kernelsiz `by trivial` → `PermissionError` (proof
   graph boş kaldı ✓); LEAN_KERNEL sertifikası → `VERIFIED` terfi ✓.
2. **zero_isolation:** `success=True`, `radius=9.96e-60` (GERÇEK Arb yarıçapı),
   INTERVAL_CERTIFIED sertifika `VALID` ✓.
3. **Robin:** n=5040 → `verified=False, ORACLE_REFUTED` ✓; n=5041 →
   `verified=True, ORACLE_VERIFIED` ✓.
4. **CLI:** `python -m reinmann --help/--version/check/scopes` exit 0 ✓.
5. **contract_check --offline:** 14/14 ✓; **sched_check:** 11/11 ✓.

### 7.3 Denetim sırasında bulunan ek sorunlar (düzeltildi)
- 31 çekirdek modül HİÇ commit'lenmemişti (`graph/__init__` HEAD'de olmayan
  `speculation_graph` import ediyordu → klon kırıktı) → `54083ec`.
- `formal_verification_gate.py`'de `logger` tanımsızdı (latent NameError) → tanımlandı.
- `discovery_journal.py` sabitlerinde çifte-mojibake → temiz UTF-8 (`55f9bfb`).
- `lemma_catalog.py`'de `Optional` import eksikti → eklendi.
- Pilot'un (de_bruijn_newman_pilot) kendi uydurma residual-0 sertifika yolu →
  agent_loop ile aynı fail-closed sözleşmeye çevrildi (`a60e801`).

---

## 8. KALAN RİSKLER (açık borç listesi)

1. **[KRİTİK — KULLANICI ADIMI] Anahtar rotasyonu:** Eski OpenRouter/NVIDIA/
   qwencloudapi/Kaggle/Lightning anahtarları hâlâ aktif olabilir; kod artık
   env-var okur ama **platformlarda revoke+üretim kullanıcıya ait**
   (`docs/SECURITY_ROTATION.md`). OneDrive senkronu altındaki
   `credentials/credentials_manifest.*` rotasyon sonrası silinmeli.
2. **[YÜKSEK] Eski benchmark skorları geçersiz:** `official_benchmark_results.json`
   kirli korpusla üretildi; model temiz veriyle yeniden eğitilip benchmark
   yenilenene kadar hiçbir AIME-2024/MATH-500 skoru sitasyon yapılmamalı.
3. **[ORTA] Lean 4 çekirdeği kurulu değil:** tüm kernel yolları doğru biçimde
   fail-closed reddediyor, ama gerçek formal doğrulama kapasitesi için
   Mathlib'li Lean kurulumu gerekli (şimdi reddedilen adaylar
   `AWAITING_KERNEL_CHECK` kuyruğunda).
4. **[ORTA] Katalog API hizalaması:** 5 skip'li eski testin hedef aldığı
   `get/update_status/search` arayüzü ya yazılmalı ya testler yeni API'ye
   çevrilmeli.
5. **[ORTA] Kırık araçlar (yarım geçiş, audit C2):** `tools/fold_integration.py` ve
   `tools/formalization_e2e.py` YENİ ajan arayüzünü bekliyor (mevcut ajanlar
   eski) — TypeError/ImportError ile çalışamaz; ajan arayüzü kararına bağlı iş.
6. **[DÜŞÜK] Bayat sayı vitrini:** README'deki 60 olay/23 metrik/28 değişmez/
   32 GAP/7 OPEN sayıları hâlâ eski (gerçekler: 68/28/32/39/12) — orijinal
   planın 6. fazındaki "sayı vitrini tek yazıcı" işi bu oturumda number_formatter
   düzeyinde yapıldı; README sayılarının spec'ten üretimi ayrı bir düzeltmedir.
7. **[DÜŞÜK] sentetik veri kalitesi:** `aime_style_synthetic_15k` tek şablon
   türevi (literal sızıntı yok, çeşitlilik iddiası zayıf — decontam kapsamı dışı).

---

## 9. EĞİTİM İÇİN ONAY

## **READY** (koşullu)

**Gerekçe:**
- Eğitim verisi artık eval-ayrışık: 19.715 kirli kayıt çıkarıldı (yedekleri
  saklı), `--check` kapısı exit 0, benchmark koşucusu kirli korpusla başlamayı
  reddediyor → **temiz veriyle eğitim anlamlı ölçülebilir hale geldi.**
- Sertifikasyon zinciri artık uydurma geçirmez: kernelsiz VERIFIED üretilemiyor
  (4 yol kapalı), sertifika payload'ları gerçek hesaplara bağlı, taze DB şeması
  kayıt yollarıyla uyumlu.
- 236 test yeşil; kırılan her davranış yeni sözleşmeyle mühürlendi.

**Koşullar (eğitim BAŞLAMADAN önce):**
1. `docs/SECURITY_ROTATION.md` checklist'i uygulanmalı (anahtar revoke+üretim) —
   Kaggle'a herhangi bir push bu adımdan ÖNCE yapılmamalı.
2. Eğitim config'lerinin işaret ettiği veri dosyalarının temizlenmiş sürümler
   olduğu doğrulanmalı (decontam sidecar'ları eğitim hattına GİRMEMELİ).
3. Eğitim sonrası benchmark, **sıfırlanan** tabloyla yeniden koşulmalı; eski
   %63.08 skoru artık referans değildir.
