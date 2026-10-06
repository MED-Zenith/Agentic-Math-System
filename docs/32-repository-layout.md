# Depo düzeni (repository layout)

Bu klasör **neden böyle** ve **"X'i nereye koyacağım?"** sorusunun cevabıdır.
Klasör ağacı bir stil tercihi değil, `spec/` içindeki sözleşmelerin fiziksel karşılığıdır:
bir sözleşmenin kodu tam olarak bir klasördür.

```
Reinmann/
├─ README.md                    kısa tanıtım, çalıştırma, doğrulama
├─ pyproject.toml               bağımlılık grupları (çekirdek / gpu / verify / flywheel)
│
├─ spec/                        TEK DOĞRULUK KAYNAĞI (makine-okunur, 11 JSON)
├─ docs/                        aynı sözleşmenin anlatımı (11 doküman)
├─ tools/                       spec'i doğrulayan araçlar (linter + fold testleri)
│
├─ src/reinmann/
│  ├─ config/                   donanım profilleri: laptop / workstation / cluster
│  ├─ core/                     olay zarfı, kimlik, saat/tos enjeksiyonu, hatalar
│  ├─ bus/                      olay veri yolu + outbox (memory | nats | kafka)
│  ├─ graph/                    GRAPH_WRITER: katlama, göç, sorgu
│  ├─ policy/                   saf politika: öncelik, TriggerScore, lane, kilitlenme
│  ├─ scheduler/                kuyruk, lease, worker kaydı, ölçekleme, pencere
│  ├─ audit/                    bağımsız denetleyici (döngü, kapsam, politika)
│  ├─ gate/                     tek dış çıkış: güven katmanı + karantina
│  ├─ verify/                   PROOF_CHECKER: Lean/Isabelle + sertifika deposu
│  ├─ metrics/                  metrik, canary, SLO
│  ├─ agents/                   11 ROL PAKETİ
│  ├─ llm/                      MODEL TAKMA KATMANI + sağlayıcılar
│  ├─ flywheel/                 kurasyon / eğitim / terfi / model kaydı
│  ├─ lean/                     lake projeleri + betikler
│  ├─ experiments/              hesaplamalı laboratuvar koşumu
│  ├─ prompts/                  rol prompt'ları (sürümlü, hash'lenir)
│  └─ schemas/                  olay ve yük şemaları
│
├─ models/                      SOKULACAK MODEL (bkz. models/README.md)
│  ├─ MANIFEST.yaml             yuva tanımları
│  ├─ local/<model-id>/         ağırlık + tokenizer + MODEL_CARD.md
│  └─ cache/
│
├─ tests/
│  ├─ unit/                     saf fonksiyonlar (policy, öncelik, kapsam puanı)
│  ├─ contract/                 spec sözleşmesine uyum (olay şeması, durum, izin)
│  ├─ replay/                   determinizm: aynı log → aynı graph
│  ├─ canary/                   bilinen-yanlış iddia seti (K:false_verified_rate)
│  └─ fixtures/                 test verisi, örnek event log'ları
│
├─ data/                        (gitignored) çalışma verisi
│  ├─ eventlog/                 TEK DOĞRULUK KAYNAĞI (append-only)
│  ├─ graph/                    graph anlık görüntüsü (türetilmiş)
│  ├─ artifacts/                Lean paketleri, loglar, sertifikalar
│  └─ lean_cache/               mathlib .olean önbelleği
│
├─ var/                         (gitignored) çalışma zamanı
│  ├─ logs/  scratch/  leases/
│
├─ ops/                         dağıtım ve operasyon
│  ├─ docker/  launchd/  systemd/  runbooks/
│
└─ scripts/                     geliştirme yardımcıları (bootstrap, seed, replay)
```

## Karşılık tablosu: sözleşme → klasör

| Sözleşme | Klasör | Değişmez |
| --- | --- | --- |
| `spec/event_contract.json` | `core/`, `bus/`, `schemas/` | `INV-09` |
| `spec/statuses.json` + `status_transitions.json` | `graph/` | `INV-02` |
| `spec/graph_schema.json` | `graph/` | `INV-05`, `INV-06`, `INV-18` |
| `spec/permissions.json` | `agents/registry.py` | `INV-03` |
| `spec/roles.json` | `agents/` (+ servisler ayrı) | `INV-04` |
| `spec/provenance.json` | `core/` (zarf) + `llm/` | `INV-13` |
| `spec/attack_taxonomy.json` | `agents/adversary/`, `audit/` | `INV-10` |
| `spec/resources.json` | `config/`, `scheduler/` | `INV-23`…`INV-28` |
| `spec/metrics.json` | `metrics/` | — |
| `spec/invariants.json` | `graph/`, `policy/`, `verify/`, `gate/` | hepsi |
| `spec/gaps.json` | `docs/90-gap-traceability.md` | — |

## "Nereye koyacağım?" — hızlı cevap

| Eklemek istediğin şey | Koyacağın yer |
| --- | --- |
| Yeni rol davranışı | `src/reinmann/agents/<rol>/agent.py` |
| Prompt değişikliği | `src/reinmann/prompts/roles/<rol>.md` (sürüm artar, hash değişir) |
| Yeni olay tipi | önce `spec/event_contract.json`, sonra `schemas/` |
| Yeni metrik | önce `spec/metrics.json`, sonra `metrics/` |
| Yeni model | `models/local/<id>/` + `models/MANIFEST.yaml` + `llm/roles.yaml` |
| Yeni Lean projesi | `src/reinmann/lean/projects/<problem>/` |
| Yeni test | `tests/contract/` (sözleşme) veya `tests/replay/` (determinizm) |
| Yeni donanım profili | `src/reinmann/config/profiles/<ad>.yaml` |

## Kural: spec önce gelir

Yeni bir sözleşme değişikliği **önce** `spec/*.json`'da yapılır, sonra kod. Aksi hâlde
kod ile sözleşme ayrışır ve `tools/spec_lint.py` kuru bir doküman denetimine dönüşür.
Linter bu yüzden iki şeyi birden kontrol eder: doküman↔spec tutarlılığı ve
spec'in iç tutarlılığı (geçiş tablosu, rol kapsaması, yasaklı kenarlar).
