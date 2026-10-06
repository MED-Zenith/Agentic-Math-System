# 70 — Aşamalı Plan, Hedef Seçimi ve Kill Kriterleri

## 1. Neden sırayla

Kurgunun §4'ündeki TriggerScore, "doğrulayıcı ne zaman devreye girsin" sorusunu
sofistike biçimde cevaplıyor. Ama şu soruya cevap yok: **sistem ilk gün ne yapacak?**

Mevcut kurgunun en büyük riski, tamamıyla burada: RH üzerine 6 GPU, 9 rol, uçtan uca
kanalizasyon kurmak, sonra haftalar boyunca "iyi çalışıyor gibi görünen" bir döngüde
kaynak yakmak ve gerçekten bir şey üretip üretmediğini ölçememek. Bunun nedeni
`K:kernel_check_rate` gibi bir sayının tanımlı olmamasıydı. Artık var.

## 2. Aşamalar ve çıkış kriterleri

### v0 — Determinizm ve dayanıklılık (kod, model yok)

* Event log, katlama, politika, izin matrisi, replay.
* **Çıkış:** `K:replay_divergence == 0` ve olay kaybı/çift uygulama testleri geçer.
* Bu aşamada tek bir LLM bile bağlanmaz. Alt yapının doğruluğu modelin kalitesinden
  bağımsız doğrulanmalıdır.

### v1 — Dürüst yetenek ölçümü

* Hedef: **bellekte olmayan, literatürde var olan orta zorlukta teoremler (held-out).**
* Formalizasyon zorunlu; `PROOF_CHECKER` açık.
* Metrik: `K:kernel_check_rate` (beklenti: düşük ama **sıfırdan farklı**), `K:false_verified_rate == 0`.
* **Çıkış:** En az bir held-out lemma çekirdek onayı. Sıfır ise neden anlaşılır ve yazılır.

### v2 — Karşıtlık ve yeni sonuç

* Hedef: canary seti + red-team + insan paneli.
* Metrik: `K:novel_lemma_rate` (devam eden çalışma için), `K:refutation_precision ≥ 0.98`.
* **Çıkış:** En az bir "daha önce yayımlanmamış ve doğru" lemma, insan uzman onayıyla.

### v3 — Aktarım ve derinleşme

* Kütüphane (küratör) devreye girer, metot transferi ölçülür.
* Hedef: **birbirinden bağımsız üç problem** üzerinde aynı aracın taşınması.

### v4 — Büyük hedefler (RH sınıfı)

* Yalnızca v0–v3 kriterleri sağlandıysa.

## 3. Hedef seçimi: neden RH başlangıç hedefi olmamalı

RH, darboğazı **kıvılcım** olan bir problemdir. Borçböreğin hesaplanabilirliği, arama
uzayının devasa olması ya da kaynak yetersizliği değildir. Pipeline mühendisliği
kıvılcım üretmez. Bu nedenle RH üzerine başlayan bir sistem, üretken görünen ama
sonuç üretmeyen bir döngüde yıllar geçirir — ve bunu "araştırma" adıyla meşrulaştırır.

Önerilen ilk hedefler (ölçülebilir, dürüst, hızlı geri besleme):

| # | Hedef | Neden |
| --- | --- | --- |
| 1 | **Held-out bilinen teorem** | Sistem belleğinde olmayan, literatürde var olan teorem. Ölçülebilir, adil kıyas. |
| 2 | **Zayıflatılmış ifadeyi güçlendirmek** | Bilinen ispatı hedefi bozarak verin; sistemin boşluğu kapatmasını isteyin. Ucuz, ölçülebilir, teşhis edici. |
| 3 | **Dar bir nişte yeni sonuç** | Ölçülebilir zorluk, ölçülebilir getiri. |
| 4 | **RH ve diğer Millennium problemleri** | Portföy düzeyinde bir bahis; mühendislik kilometre taşı değil. |

## 4. Kill kriterleri (kurguda eksikti)

Dürüst bir plan, ne zaman durulacağını önceden yazmalıdır:

```
  v1 sonunda K:kernel_check_rate == 0 VE iki deneme döngüsü boyunca == 0 ise:
      → 3 olasılık araştırılır: (a) hedef seçimi yanlış, (b) biçimselleştirme
        maliyeti yüksek, (c) üretim kapasitesi yetersiz.
      → 2 hafta içinde hangisi olduğu belirlenmezse kapsam daraltılır.

  v2 sonunda K:refutation_precision < 0.9 ise:
      → Saldırgan rolü durdurulur. Yanlış refütasyon doğru araştırmayı öldürür;
        bu, sistemi ilerletmekten çok durdurur. Önce düzelt, sonra devam.

  v3 sonunda aktarım (metot taşıma) oranı ≈ 0 ise:
      → Kütüphane yaklaşımı başarısızdır; ağırlıklar ve yüzey çeşitlendirmesi
        gözden geçirilir.
```

Kuralların yazılı olması, ileride "başarısız olduk" demek yerine "kriter tetiklendi,
şu kararı aldık" diyebilmeyi sağlar.

## 5. Beklentilerin dürüst ayarımı

Sistemin bugünkü haliyle bir çözüm motoru değil, bir **hipotez üreticisi ve denetim
mecranizmasıdır.** Başarı tanımı:

> Bir insan uzmanın "daha önce yayımlanmamış ve doğru" dediği bir lemma üretmek.

Bu gerçekleşene kadar sistem bir araştırma yardımcısıdır. Şimdiden bunu kabul etmek,
yıl sonunda hayal kırıklığını azaltır; belki de en değerli mühendislik kararıdır.

Bu arada şu beş ilke, sistemin çıktısı ne olursa olsun geçerlidir:

1. Yanlış iddiayı doğru diye asla sunmayacak (`INV-01`).
2. Deneysel bulguyu kanıt diye asla sunmayacak (`INV-15`).
3. Çürütmeyi doğrulama sanmayacak (`INV-10`).
4. Başarısızlığı sileyecek (`INV-05`).
5. Nereye kadar gelindiğini açıkça yazacak (olumsuz sonuç raporu).

Bir matematiksel araştırma sisteminin **en değerli çıktısı** bazen bir çözüm değil,
insanlığın 300 yıldır üstesinden gelemediği bir sorunun hangi tür sorulara indirgenebileceğini
göstermesidir. Sistem bunu yapabiliyorsa — doğru biçimde, dürüstçe, doğrulanabilir biçimde —
projenin amacına ulaşmıştır.
