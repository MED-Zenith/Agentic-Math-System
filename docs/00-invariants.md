# 00 — Sistem Değişmezleri (Invariants)

Bu dosya sistemin "yanlış çalışsa bile ayakta kalır" kurallarıdır. Her madde ihlali
mimari hatadır; `spec/invariants.json` aynı listeyi makine-okunur biçimde tutar ve
`tools/spec_lint.py` dokümanlarla bu listeyi karşılaştırır.

## Tek değişmez: doğruluğun tek kaynağı vardır

`S:KERNEL_CHECKED` yalnızca ve yalnızca `PROOF_CHECKER` servisinin `E:KernelCheckPassed`
olayı ile yazılır (`INV-01`). Bu servis Lean/Isabelle çekirdeğidir; bir dil modeli değildir.

Sonuç: sistemde **hiçbir LLM rolü "kanıtlandı" diyemez.** Matematikçi en yüksek
`S:FORMALIZED` durumuna yazabilir. Karşıtçı, Şüpheci, Doğrulayıcı, Raporlayıcı hiçbiri
`S:KERNEL_CHECKED` üretemez.

Bu, sağladığı iki şeyden fazlasını sağlar:

1. **Sayılabilir başarı metriği.** Sistemin matematiksel kapasitesi artık bir izlenim değil,
   bir sayıdır: `K:kernel_check_rate`. Bugün bu sistemin bu metriğini tanımlamak mümkün değil.
2. **Uydurma tespiti.** Bilinen yanlış iddialar (canary) sistemde gezdirilir; sistem bunlara
   "ispatlandı" derse `K:false_verified_rate > 0` olur. Hedef tam olarak 0'dır.

## Diğer değişmezler (özet)

| Kimlik | Kural | Neden |
| --- | --- | --- |
| `INV-02` | `S:REFUTED` yalnızca sertifika ile yazılır (çekirdek onaylı karşı örnek). Dilsel itiraz yetmez. | Yanlış refütasyon, doğru bir iddiayı öldürür. En tehlikeli hata budur. |
| `INV-03` | Ajanlar birbirini doğrudan çağırmaz; her etkileşim olaydır ve izin matrisine tabidir. | Rol sınırı, kalite kontrolüdür. |
| `INV-04` | Tek yazma yolu `GRAPH_WRITER`'dır. Raporlayıcı dâhil hiçbir ajan grafiğe yazamaz. | Durum otoritesi tek olmalı (`GAP-02`). |
| `INV-05` | Çürütülen/geçersiz kılınan düğüm **silinmez**. Budama yasaktır. | Negatif izler flywheel'in yakıtıdır (`GAP-03`). |
| `INV-06` | Her iddia bir `N:CONTEXT`'e bağlanır. Bağlamsız ifade saklanmaz. | Anlamsal kayıp, en sinsi tuzaktır (`GAP-18`). |
| `INV-07` | Policy saf ve deterministiktir; yan etki üretmez. | Replay yoksa debug yoktur (`GAP-13`). |
| `INV-08` | Zaman ve rastgelelik dışarıdan enjekte edilir. | Deterministik replay için zorunlu. |
| `INV-09` | Olay teslimi en-az-bir kez; `event_id` ile dedup. Sürüm çelişkisi sessizce son olmaz. | Çift yazım ve sessiz veri kaybı. |
| `INV-10` | `S:ATTACKED_CLEAN`, kayıtlı kapsam dolmadan yazılamaz. | "İncelenmedi" ≠ "incelendi" (`GAP-06`). |
| `INV-11` | Ajanlar özel sandbox'ta çalışır; araç durumu global grafiğe sızmaz. | Grafik, arac kirliliğiyle değil bilgiyle dolar. |
| `INV-12` | Ajan bağlamı geçmiş değil, **işaretçi listesidir.** | 6×T4 ile uzun bağlam bağdaşmaz (`GAP-08`). |
| `INV-13` | Provenance eksik düğüm/olay yazılamaz. | Uçtan uca denetlenebilirlik. |
| `INV-14` | 0–1 güven puanı yayınlanamaz; belirsizlik yapısal raporlanır. | Sahte hassasiyet (`CTR-08`). |
| `INV-15` | Deney kanıt değildir; Deneyselci kendi inisiyatifiyle deney başlatmaz. | Kötüye kullanımı önler. |
| `INV-16` | Tek dış çıkış `SOURCE_GATE`; indirilen içerik kod olarak çalıştırılamaz. | Dış dünya güvenlik açığı (`GAP-10`). |
| `INV-17` | `EQUIVALENT_TO`, `SUPPORTS`, `GENERALIZES` gibi ilişkiler **kenar değil, iddia düğümüdür.** | Gerekçesiz iddiayı veri modeli seviyesinde meşrulaştırmasın. |
| `INV-18` | Ham döngü değil, **gerekçe döngüsü** hatadır; yapısal türev ayrı semayla temsil edilir. | Yanlış pozitif refütasyonları önler (`GAP-22`). |
| `INV-19` | Escalation sistemi dondurmaz; Tier-0 denetim her zaman ayakta kalır. | Kesitlerde denetimsizlik olmaz (`GAP-09`). |
| `INV-20` | Model terfisi graph'i sıfırlamaz; graph modelden bağımsız kalıcıdır. | Bileşik varlık korunur. |
| `INV-21` | Tercih çiftinde "seçilen" taraf çekirdek onaylı veya insan onaylı olmalı. | Aksi halde kendi gürültümüzü distill ederiz. |
| `INV-22` | Kilitli %10 replay-eval kümesi asla eğitime girmez; kirlilik kontrolü zorunludur. | Ölçümün kendisi kirletilmez. |

## Değişmezleri kim uygular

Politika ve ajanlar değil, **yazma yolu** uygular:

```
  ajan ──► event ──► GRAPH_WRITER ──► [şema doğrulama + provenance kontrolü]
                                   ──► [geçiş tablosu]
                                   ──► [INV-01/02 kontrolü: kaynak kısıtı]
                                   ──► [geçersizse reddet + E:PolicyViolationDetected]
                                   ──► katlama ──► graph view
```

Bir ajan `S:KERNEL_CHECKED` yazmayı denerse yazma yolu reddeder, olayı
`E:EventDeadLettered`'a düşürür, `E:PolicyViolationDetected` üretir. Bu bir güvenlik
ağıdır: modelin dürüstlüğüne değil, sistemin yapısına dayanır.
