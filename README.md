# Reinmann — Otonom Matematiksel Araştırma Sistemi

Dağıtık, çoklu ajanlı, olay güdümlü bir araştırma mimarisi: durum bir yönlü etiketli
çizgede (`N:*`) atomik olarak korunur, ajanlar durumsuz (stateless) hesaplama
birimleridir.

Bu depo **mimari spesifikasyon** ve **onu doğrulayan araçları** içerir; ürün kodu içermez.

## Nerede ne var

```
  spec/     makine-okunur sözleşmeler (JSON) — tek doğruluk kaynağı
  docs/     okunabilir açıklamalar — spec'in anlatımı
  tools/    spec'i doğrulayan araçlar (linter + davranışsal test)
  src/      11 ajan + 8 servis (uygulama iskeleti)
  models/   SOKULACAK MODEL — tek yuva, kod değişikliği gerektirmez
  tests/    unit · contract · replay · canary
  data/ var/ ops/ scripts/   çalışma verisi, operasyon, geliştirme
  reports/  ölçüm çıktıları (bench + probe)
```

Dizin ve sözleşme eşlemesi: `docs/32-repository-layout.md`.
Model takma: `models/README.md`. Rol paketleri: `src/reinmann/agents/README.md`.

### Uygulanan katman: LLM sözleşmesi

`spec/llm_contract.json` → `src/reinmann/core/` + `src/reinmann/llm/`.

| Dosya | Görevi |
| --- | --- |
| `core/response.py` | Ham çıktı → ayrıştırma: `<think>` soyma, fence soyma, JSON çıkarma, kesilme tespiti |
| `core/schema.py` | Minimal JSON Schema doğrulayıcı (stdlib; eksik alan **doldurulmaz**) |
| `llm/base.py` | Sağlayıcı arayüzü + retry geri bildirimi |
| `llm/providers/ollama.py` | Ollama adaptörü + **otomatik bütçe tırmanışı** |
| `llm/registry.py` | Yuva çözümleyici (kod tabanında model adı sabit yazılmaz) |
| `llm/roles.yaml` | Rol → slot + sıcaklık + token bütçesi + sema |
| `prompts/roles/*.en.md` | Rol prompt'ları (**İngilizce** — model dili) |

**Ana yapıya dokunulmadı.** `spec/llm_contract.json → must_not_change` dört maddeyi
kaydeder: rol ayrımı, durum modeli, `PROOF_CHECKER` tekliği, olay sözleşmesi.
Bu katman hepsinin **altında** çalışır.

| Dosya | İçerik |
| --- | --- |
| `spec/statuses.json` | 15 durum, tek otorite, emekli sözlük eşlemesi |
| `spec/status_transitions.json` | Topal geçiş tablosu + çelişki önceliği |
| `spec/graph_schema.json` | Düğüm/kenar tipleri, "kenar olmaktan çıkanlar", DAG politikası |
| `spec/event_contract.json` | Olay zarfı + 60 olaylık katalog (emits/handles) |
| `spec/roles.json` | 11 ajan + 8 servis, yetenek sınırları |
| `spec/permissions.json` | SK tabanlı izin matrisi + yasak kenarlar |
| `spec/provenance.json` | Zorunlu provenance alanları |
| `spec/attack_taxonomy.json` | 16 saldırı sınıfı + yüzey + kapsam kuralları |
| `spec/resources.json` | Kabilite modeli, donanım profilleri, bozulma merdiveni, pencere kuralları, laptop profili |
| `spec/metrics.json` | 23 metrik, 4 SLO, anti-vanity kuralları |
| `spec/invariants.json` | 28 değişmez + nasıl uygulanır |
| `spec/gaps.json` | 32 eksiğin kaydı + 12 çelişki + 7 açık/kapalı iş |

| Doküman | İçerik |
| --- | --- |
| `docs/00-invariants.md` | Doğruluğun tek kaynağı ve 22 değişmez |
| `docs/10-research-graph.md` | Bağlam modeli, kenarlar, rollback (budama yok) |
| `docs/11-event-contract.md` | Zarf, idempotency, görev şeması ve durum makinesi |
| `docs/12-status-model.md` | Tek durum otoritesi, geçiş tablosu, kısmi sonuç sorunu |
| `docs/20-agent-contracts.md` | 9 rolün düzeltmeleri + 2 yeni rol + izin matrisi |
| `docs/30-policy-layer.md` | Saf politika, öncelik fonksiyonu, escalation, replay |
| `docs/31-resource-model.md` | Kaynak modeli, kabilite eşleştirme, bozulma merdiveni, laptop profili |
| `docs/32-repository-layout.md` | Dizin ağacı, sözleşme↔klasör eşlemesi, "nereye koyacağım" |
| `docs/40-formal-verification.md` | Lean merkezli yeniden çerçeveleme |
| `docs/50-flywheel.md` | Veri kurasyonu ve terfi kapısı |
| `docs/60-metrics.md` | Metrikler, SLO'lar, panolar, kaynak gerçekliği |
| `docs/70-phased-plan.md` | Aşamalar, hedef seçimi, kill kriterleri |
| `docs/90-gap-traceability.md` | Eksiplik izlenebilirliği |

## Tasarımın tek cümlesi

> Bir dil modelinin ürettiği hiçbir şey, bir çekirdeğin onaylamadığı hiçbir şey,
> bir insanın imzalayacağı hiçbir şey olarak sunulamaz.

## Üç temel kural

1. **`S:KERNEL_CHECKED` yalnızca Lean/Isabelle çekirdeği yazar.** Hiçbir LLM rolü
   "kanıtlandı" diyemez. Bu, sistemin matematiksel kapasitesini bir **sayıya**
   (`K:kernel_check_rate`) çevirir — ölçülemeyen şey iyileştirilemez.
2. **Çürütme de kanıt ister.** Yanlış refütasyon, doğru bir araştırmayı öldürür; bu
   yüzden `S:REFUTED` yalnızca sertifikalı karşı örneklerle yazılır
   (`K:refutation_precision ≥ 0.98`).
3. **Saldırı bir tavır değil, bir kayıttır.** `S:ATTACKED_CLEAN` ancak kayıtlı saldırı
   kapsamı dolduysa yazılabilir. "İncelemedim" ile "inceledim, kalmadı" ayrımı
   teknik bir alan olarak tanımlıdır.

## Doğrulama

```
  python tools/spec_lint.py       # doküman ↔ spec tutarlılığı
  python tools/fold_check.py      # durum katlama motoru + değişmezler
  python tools/sched_check.py     # kabilite eşleştirme + kaynak politikası
  python tools/contract_check.py  # LLM sözleşmesi (yerel + canlı)
```

| Araç | Sonuç |
| --- | --- |
| `spec_lint.py` | **0 hata, 0 uyarı** |
| `fold_check.py` | **16/16 test geçti** |
| `sched_check.py` | **11/11 test geçti** |
| `contract_check.py` | **17/17 test geçti** (12 yerel + 5 canlı) |

### Model ölçüm araçları

```
  python tools/bench.py --model math-v3 --slots 5 --emit reports
  python tools/sync_spec.py --measurements reports/bench_math-v3.json
  python tools/probe.py --model math-v3 --suite t1 t2 t3 --emit reports
  python tools/json_probe.py math-v3
```
