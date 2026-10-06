# `src/reinmann/` — Paket haritası

11 ajan + 8 servis. Her servis, `docs/` ve `spec/` içindeki bir değişmezi ya da bir
sözleşmenin karşılığıdır. Bu harita, "hangi klasör ne işe yarar" sorusunun tek cevabıdır.

```
src/reinmann/
├─ config/      profil + ayar yükleme (config/profiles/{laptop,workstation,cluster}.yaml)
├─ core/        zarf, kimlik üretimi, saat/tos enjeksiyonu, hata tipleri
├─ bus/         olay veri yolu (memory | nats | kafka) + outbox garantisi
├─ graph/       GRAFiK YAZMA YOLU: katlama (fold), şema göçü, sorgular   [INV-04]
├─ policy/      saf politika: öncelik, TriggerScore, lane, kilitlenme, tekrar
├─ scheduler/   görev kuyruğu, lease, worker kaydı, ölçekleme, zamanlama
├─ audit/       bağımsız denetleyici: döngü taraması, kapsam denetimi, politika ihlali
├─ gate/        TEK DIŞ ÇIKIŞ: kaynak güven katmanı, indirici, karantina      [INV-16]
├─ verify/      TEK DOĞRULUK KAYNAĞI: Lean/Isabelle, sertifikalar            [INV-01]
├─ metrics/     metrik toplayıcı, canary, SLO
├─ agents/      11 rol paketi (bkz. agents/README.md)
├─ llm/         MODEL TAKMA KATMANI (bkz. llm/README.md)
├─ flywheel/    kurasyon / eğitim / terfi kapısı / model kaydı
├─ lean/        Lean projeleri, lake betikleri, önbellek kurulumu
├─ experiments/ Deneyselcinin hesaplama koşumu (sympy, mpmath, Arb, #eval)
├─ prompts/     rol prompt şablonları (sürümlü, hash'lenir)
└─ schemas/     olay ve yük JSON şemaları (doğrulama için)
```

## Bağımlılık yönü (acyclic olmalı)

```
cli → agents → {llm, bus, core}          ajanlar yalnız bunlara bakar
policy → core                              politika SADECE saf veri görür
scheduler → {policy, bus, core}
graph → {bus, core, spec}
verify → core
audit → {graph, bus, core}
```

Yasak olan: `policy` herhangi bir şeyi **yazmaz** (`INV-07`); `agents` graph'e yazmaz
(`INV-04`); `agents` başka ajanı içe aktarmaz (`INV-03`).

## Her klasörün sorduğu soru

| Klasör | Varlığı doğrulayan şey |
| --- | --- |
| `graph/` | "Bu düğümün durumu nedir?" — katlama saf ve deterministiktir |
| `policy/` | "Sırada hangi görev var?" — saf fonksiyon, yan etki yok |
| `scheduler/` | "Bu görevi hangi worker alacak?" — donanım şeklini bilmez |
| `verify/` | "Bu ispat gerçekten doğru mu?" — tek güvenilir hesaplayıcı |
| `audit/` | "Sistem kendi kurallarına uyuyor mu?" — ajanlardan bağımsız |
| `gate/` | "Bu bilgiye güvenebilir miyiz?" — kaynak güveni ≠ matematiksel doğruluk |
| `metrics/` | "İlerleme var mı?" — kaynak ölçümü değil, üretim ölçümü |
| `llm/` | "Hangi model, hangi rolü, hangi ayarlarla çalıştırdı?" |
| `flywheel/` | "Bu veri eğitime girebilir mi?" — `INV-21` tek kapısı |
