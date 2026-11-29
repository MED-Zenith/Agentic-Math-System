# MODEL_CARD — `math-v3`

> `llm check` bu dosyayı zorunlu tutar. Eksik alan varsa model kabul edilmez
> (`INV-13`: provenance zorunluluğu — 6 ay sonra "bu iddia hangi modelin hangi
> sürümüyle üretildi" sorusu cevaplanabilmelidir).

## Kimlik

| Alan | Değer |
| --- | --- |
| Yuva | `math-v3` |
| Ollama adı | `math-v3` |
| GGUF yolu | `F:/models/MATH-Q4_K_M.gguf` |
| Boyut | 2.52 GB (Q4_K_M, 5.13 bit/ağırlık) |
| Mimari | `qwen3_5` — hibrit lineer/full attention |
| Parametre sınıfı | 4.2B (32 katman, hidden 2560) |
| Lisans | `other` — **kartta belirtilmemiş, doğrulanmadı** |
| Eğitim kesim tarihi | **bilinmiyor** |

## Kaynak

| Alan | Değer |
| --- | --- |
| Depo | `https://huggingface.co/ben072292/Qwen3.5-4B-Base-mixed-math-v3` |
| Base model | `Qwen/Qwen3.5-4B-Base` |
| Eğitim verisi | `mixed_math_prefix_2048` (kart adından) |
| Yöntem | tam fine-tune (`full`), ardından **DPO** |
| Hiperparametreler | lr 5e-7, batch 16, 1 epoch, cosine, seed 42, Transformers 5.6.0, PyTorch 2.11 |
| İndirme tarihi | 2026-09-30 |

> Model kartındaki eğitim verisi ve sonuç bölümleri boştur. **Ne veriyle ne
> ölçüldüğü bilinmiyor.** Aşağıdaki yetenek ölçümleri bizim kendi
> ölçümlerimizdir, karttan değil.

## Dönüştürme

```
convert_hf_to_gguf.py <kaynak> --outfile F:\models\MATH-f16.gguf --outtype f16 --no-mtp
llama-quantize.exe MATH-f16.gguf MATH-Q4_K_M.gguf Q4_K_M
```

**`--no-mtp` zorunludur.** `config.json` içinde `mtp_num_hidden_layers: 1`
bulunur ama checkpoint'te 33. blok (MTP kafası) **yoktur** (dil gövdesi 0..31,
`mtp.*` tensor sayısı 0). Bu bayrak verilmezse dönüştürücü `block_count = 33`
yazar ve model yüklenmez:

```
error loading model: check_tensor_dims: tensor 'blk.32.attn_norm.weight' not found
```

Kayıt: `spec/gaps.json → open_items/OPEN-09`. 426 tensor, kuantizasyon 110 sn.

## Ölçülen performans (2026-09-30, `tools/bench.py`)

| Ölçüm | Değer |
| --- | --- |
| Tek slot sürekli hız | 5.70 token/s |
| Prefill (bağlam okuma) | 284.12 token/s |
| 5 slot toplam | 6.06 token/s (**1.06×**) |
| Soğuk başlangıç | 20.6 sn |
| Yüklüyken bellek | 3.5 GB |
| Çalışan en büyük bağlam | 16384 |
| Throttle oranı | ~0.94 |

**Prefill/decode oranı 50:1.** Bağlam okumak üretimden 50 kat ucuz.
Tasarım kuralı: **uzun oku, kısa yaz** (`docs/31` §9).

**Slot açmak hız kazandırmıyor (1.06×).** Slot sayısı performans değil,
dayanıklılık ölçeğidir. Gerekçe `INV-26`; kayıt `OPEN-08`.

## Ölçülen yetenek (2026-09-30, `tools/probe.py`)

| Takım | 3B denetim tabanı | **math-v3** |
| --- | --- | --- |
| `t1` rol davranışı | 0.667 | **0.743** |
| `t2` çürütme | 0.625 | **1.000** |
| `t3` Lean | 0.390 | **0.723** |
| **toplam** | 0.561 | **0.822** |

Fine-tune işe yaramış. En büyük kazanç Lean'de (+0.33).

## Dil kararı — İngilizce (2026-09-30)

**Karar: model ile tüm etkileşim İngilizce.** Prompt'lar, sistem mesajları,
şema açıklamaları ve ince ayar verisi İngilizce yazılır. Raporlar ve insan
incelemesi Türkçe kalabilir.

**Gerekçe:** model bir İngilizce base fine-tune. İlk duman testinde Türkçe
soru verildiğinde cevabı önce İngilizce'ye çevirdi ("That's Turkish for..."),
sonra cevapladı. Bu davranış:

* token israfıdır (her turda çeviri katmanı),
* epistemik gürültüdür — model çeviride hata yaparsa iddia çeviriyle birlikte bozulur,
* `K:false_verified_rate` mantığını zedeler: "doğru çevirdim mi" diye ayrı bir
  denetim katmanı gerekir.

**Sonuç:** model dilini konuşmak, model dilinde konuşmaktan **daha güvenlidir.**
Bu, `INV-01`'in (kanıtı yalnız çekirdek onaylar) dil versiyonudur: modelin
çeviri yapması, onayladığımız şey olmaktır.

**Türkçe desteği gerekirse** ayrı bir çeviri ajanı konumunda (matematiksel
iddialar için) eklenebilir; sistem prompt'larına gömülemez.

## Bilinen sınırlamalar (ölçülmüş)

**1. Vision kule kullanılmıyor.** Model multimodal (`Qwen3_5ForConditionalGeneration`,
297 vision tensor, 24 katmanlık görüntü kulesi). Sistem yalnızca metin kullanır;
bu kule ~0.4 GB boşa yer kaplıyor. Çıkarılması `N:CONTEXT` ve bellek bütçesini
etkiler — ilk fırsatta yapılmalı. Kayıt: `OPEN-11` / `GAP-37`.

**2. Base fine-tune — sohbet davranışı zayıf.** İlk duman testinde kullanıcı
Türkçe sordu, model cevabı önce İngilizce'ye çevirdi. Yukarıdaki dil kararı
bunu kalıcı olarak çözer.

**3. Yapısal çıktı zayıf — ince ayarın birinci hedefi.**
Roller JSON şema bekliyor; model düz metin üretiyor:

| Eksik | Test |
| --- | --- |
| Adım sayacı (düz metin, numaralı liste yok) | `t1.mati.proof_step` |
| Lemma sayacı (yapılandırılmış `L1:`/`L2:` üretmiyor) | `t1.mati.lemma_split` |
| Karşıtçı somut koşulu söylemiyor | `t1.karitci.gap.somut_kosul` |

**4. Zonlama eğilimi — `INV-14` ihlali ölçüldü.**
`t1.mati.proof_step` için 5, `t1.mati.lemma_split` için 8 zonlama ifadesi
("probably", "likely", "maybe"). Sistem güven puanı yayınlamayı yasaklıyor;
model bunu ihlal ediyor. İkinci ince ayar hedefi.

**5. Lean niceleyici tutarsız.** `∀`/`forall` tanımı `t3.lean.quantifier`'da
kaçırıyor. `t3.lean.basic` çıktının kod bloğuyla başlamıyor. Üçüncü hedef.

**6. Küçük model tavanı.** 5.70 token/s, 3B tabana göre 1.8× yavaş. Hibrit
mimari (24 lineer + 8 full attention) CPU'da pahalı. Uzun bicimsel ispat taslağı
üretimi pratik değil: 2000 token ≈ 350 sn.

**7. Lean puanı YALNIZCA metin desenidir — doğrulanmamış.** `t3` testleri
`theorem`, `∀`, `simp` gibi dizelerin varlığını kontrol eder; **derleme yapmaz.**
`t3.lean.quantifier` 0.50 alsaydı "model Lean bilmiyor" dersiniz; oysa gerçek
durum "model doğru Lean metni üretiyor mu, bilmiyoruz." Bu, `INV-01`'in tam
tersidir: modelin kendi çıktısını kabul etmedik. Kayıt: `GAP-38`.

## Yeniden üretim

```
# 1. GGUF üret
convert_hf_to_gguf.py <hf-klasör> --outfile MATH-f16.gguf --outtype f16 --no-mtp
llama-quantize.exe MATH-f16.gguf MATH-Q4_K_M.gguf Q4_K_M

# 2. Ollama'ya bağla
ollama create math-v3 -f Modelfile

# 3. Ölç
python tools/bench.py --model math-v3 --slots 5 --emit reports
python tools/sync_spec.py --measurements reports/bench_math-v3.json
python tools/probe.py --model math-v3 --suite t1 t2 t3 --emit reports
```

## Rol ataması

```yaml
R:MATHEMATICIAN: { slot: math-v3, temperature: 0.2 }
R:PROOF_ENGINEER:{ slot: math-v3, temperature: 0.2 }
R:ADVERSARY:     { slot: math-v3, temperature: 0.7 }
```

Tek slot üç role bağlı. Bu **bilinçli** bir seçimdir: 32 GB RAM'de 5 ayrı
model yüklenemez. Bedeli, `docs/20` §13 gereği bu roller arasında düşük
yüzey örtüşmesi vardır ve **bağımsız kontrol sayılmaz.**
