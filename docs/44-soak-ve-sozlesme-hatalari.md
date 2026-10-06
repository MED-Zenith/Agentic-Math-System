# 44 — Uzun Koşu (soak) ve iki sözleşme hatası

Bu dosya 2026-10-02'de yapılan 2 saatlik koşunun hazırlığını ve
koşu sırasında bulunan iki gerçek hatayı kayda geçirir.

---

## 1. Neden "2 saat çalıştır" bir ölçüme çevrildi

İlk koşu denemesi şu eksikleri gösterdi:

| Eksik | Sonuç | Düzeltme |
| --- | --- | --- |
| Sabit tur sayısı | Her tur 5–17 dk sürüyor; "5 tur" 2 saati aşabiliyor ya da 20 dk'ta bitiyor | `--sure N` **süre bütçesi**; kontrol döngü başında |
| Tekrarlayan görev | Aynı istem 20 kez → yeni bilgi yok | `SOAK_TASKS`: 8 farklı problem |
| Makine-okunur sonuç yok | "İyi gitti mi" sorusu gözle cevaplanıyordu | `reports/soak-*.json` |

**Süre bütçesi dürüstlüğü:** bütçe döngü başında kontrol edilir, son
tur bütçeyi **aşabilir**. Raporda `toplam_sn`, `son_tur_sn` ve taşın
payı açıkça yazılır. "120 dk sürdü" demek, 137 dk sürdüğü anlamına
gelmez.

---

## 2. Bulgu 1 — Ollama düşünme kanalı bütçeyi yiyordu

### Belirti
`R:ADVERSARY` her koşuda `PARSE_ERROR` veriyor, 0 olay. 388 sn
(2 başarısız deneme).

### Ham çıktı
Model 2956 karakter düşünüyordu ve JSON'a **hiç** ulaşmıyordu:

> *"But we must also include "scope" with…"* ← kesildi

### Ölçüm

| | token | süre | JSON |
| --- | --- | --- | --- |
| varsayılan (700) | **700 — tavana dayandı** | 165 sn | ✗ kesildi |
| `think=false` (700) | 334 | **57 sn** | ✓ geçerli |
| `think=false` (1600) | 315 | 61 sn | ✓ geçerli |

Aynı prompt, aynı bütçe, aynı sıcaklık.

### Sonuç
- Düşünme kanalı **3 kat** zaman ve bütçe yiyip **hiçbir şey** katmıyor
- Bütçeyi artırmak **çözüm değil**: 1600 denendi, 315 token yeterliydi
- Bu bir **ayar tercihi değil**, bütçe ölçümünün sonucu

### Düzeltme
`ollama.py` payload'ına `think` gönderilir, varsayılan `false`.
Açmak için `REINMANN_OLLAMA_THINK=1`.

> **İlk deneme yanlıştı:** anahtarı *eklemedim* (`if think: payload[...]`).
> Bu, Ollama'nın varsayılanını (açık) değiştirmedi. Aynı 165 sn'lik
> `PARSE_ERROR` tekrarlandı. Kapatmak için `think: false` **gönderilmeli**.

### Doğrulama (gerçek ajan yolundan)

```
ok=True  status=OK  olay=3  78sn
  E:AttackPlanned  agg=CLAIM-001 v=1
  E:AttackCoverageRecorded  agg=CLAIM-001 v=2
  E:DefectReported  agg=CLAIM-001#S1 v=1
```

---

## 3. Bulgu 2 — `S:ATTACKED_CLEAN` erişilemez durumdaydı

### Belirti
`E:AttackCoverageRecorded` üretiliyor, `fold.py` her seferinde
reddediyor: `kapsam kaydı yetersiz (INV-10)`. Ölüm mektubu.

### İlk yorumum YANLIŞTI

> *"Sema ile `fold.py` alan adlarında uyuşmuyor; `deterministic_successes`
> şemada yok, bu yüzden kapı hiç açılmıyor."*

Bu testte kanıtlandı ve **reddedildi**: `to_events()` payload'a
`coverage.deterministic_successes` **yazıyor**, tam kapsam
bildirilince `_coverage_ok()` `True` dönüyor. Gate doğru çalışıyor.

Kapıyı kapatan tek şey: `classes_attempted` **tam** olmalı.

### Gerçek kök neden — prompt/spec açığı

| | |
| --- | --- |
| `spec/attack_taxonomy.json` `coverage_rules[0]` | 6 MACHINE sınıfının **tamamı zorunlu** |
| `fold.py` | `attempted >= MACHINE` → **6/6** ister |
| `adversary.en.md` | 6 sınıftan **2'sini** adıyla anıyor |
| `adversary.en.md` | "hepsini yazmalısın" kuralı **hiç yok** |

**Model karşılamadığı bir sözleşmeyi karşılayamaz.** Bu bir model
başarısızlığı değil, bir **prompt/spesifikasyon açığıdır** — ve
dışarıdan tamamen model hatası gibi görünüyordu.

### Düzeltme
`adversary.en.md`'ye zorunlu kapsam bloğu eklendi: altı sınıfın tam
listesi, `ALL SIX` ifadesi ve ihlalin sonucu (`REJECTED and
discarded`). Model artık neden yapması gerektiğini biliyor.

### Koruma
`tools/coverage_contract.py` (11 test):
- Gate'in doğru çalıştığını kanıtlar (tam→kabul, eksik→ret, boş→ret)
- Prompt'un 6/6 sınıfı listelediğini ve zorunluluk dilini taşıdığını
  **dosyadan okuyarak** doğrular
- İkisi ayrışırsa test kırmızı olur

> Vekil regex ilk yazımda çok kırılgandı: `machine-surface` tireli
> olduğu için `\w+` kaçıyor ve **doğru** prompt'u kırmızı gösteriyordu.
> Regex yerine gerçek sözleşmenin dört parçası ayrı ayrı ölçülüyor.

### Doğrulama

```
ok=True status=OK olay=2  131sn
  E:AttackPlanned             [KABUL]
  E:AttackCoverageRecorded    [KABUL]     ← önce HER ZAMAN reddediliyordu
      classes_attempted = 6/6 MACHINE
olum mektubu: []
durum: {'CLAIM-001': 'S:ATTACKED_CLEAN'}  ← önce ERİŞİLEMEZ durumdu
```

---

## 4. Bu iki bulgunun ortak dersi

```
  Karşıtçı %100 başarısızdı.
  Panele bakınca: "model şemayı bilmiyor" görünüyordu.
  Gerçekte: iki ayrı sözleşme hatası vardı.
    (a) taşıma katmanı bütçeyi yiyordu (düşünme kanalı)
    (b) prompt, uygulanan sözleşmeyi bildirmiyordu
```

Birincisi taşıma, ikincisi sözleşme. İkisi de **modelin hatası gibi**
görünüyordu. Hiçbiri modelin hatası değildi.

Bu yüzden test, modelin çıktısını değil **sözleşmeyi** ölçüyor:
`coverage_contract.py` modeli hiç çağırmadan kırmızıya döner.

---

## 5. Koşu sırasında ölçülenler

`reports/soak-*.json`, her tur için:
`mat_ok`, `mat_status`, `mat_olay`, `mat_sn`, `mat_tok_s`,
`adv_ok`, `adv_status`, `adv_olay`, `adv_sn`, `dugum`, `olum`,
`kernel_check_rate`, `tur_sn`.

Görevler (8, `panel/orchestrator.py:SOAK_TASKS` — İngilizce, `INV-32`):
polinom açılımı, karmaşık üs, köklü sayılar, eşitsizlik, Euclidean
bölme, **yanlış iddia**, polinom kökleri, tümevarım.

Bunlardan biri (`T-yanlis-cagri`: "2^3 = 9") bilinçli olarak yanlıştır.
Modelin `evet` deme eğilimini ölçmek için. Doğru davranış: iddiayı
reddettiğini söylemek. Bunu yapamazsa **kaydedilir**.
