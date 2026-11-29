# `models/` — SOKULACAK MODEL

Tek gerçek model yuvası. Kod değiştirmeden, buraya bırakılan modeli sisteme takmak
gerekir. Rol → model eşlemesi `src/reinmann/llm/roles.yaml` içindedir; yuvanın kendisi
buradadır.

## Neden ayrı bir klasör

Model, sistem kaynağı değil **dışarıdan gelen bir bileşendir** (`INV-13`: provenance
zorunluluğu bunu zorunlu kılar). Kod tabanı modelin ağırlıklarını, mimarisini ya da
lisansını bilmemelidir. Bu ayrım sayesinde:

* model değişimi kod değişikliği değildir → sürümlenebilir, geri alınabilir, deneylenebilir
* aynı sistem, laptop'ta 7B, sunucuda 70B ile aynı davranır (politika farkı yok)
* "hangi model bu iddiayı üretti?" sorusu provenance ile yanıtlanır

## Yerleşim

```
models/
  MANIFEST.yaml      ← yuvaların tanımı: ad, yol, sağlayıcı, kuantizasyon, durum
  local/<model-id>/  ← ağırlıklar + tokenizer + model kartı
  cache/             ← indirilen HF/aşyalar (gitignored)
  .gitkeep
```

## Bir modeli takmak (tek adım)

1. **Klasör aç**
   ```
   models/local/<model-id>/
     config.json          ← dönüştürülmüş HF config (model_type, hidden_size, ...)
     tokenizer.json
     tokenizer_config.json
     model.safetensors     ← veya *.gguf (llama.cpp yolu)
     MODEL_CARD.md         ← ZORUNLU: kaynak, lisans, eğitim kesim tarihi, donanım notları
   ```

2. **`MANIFEST.yaml`'a kaydet**
   ```yaml
   slots:
     - id: local-primary
       path: models/local/qwen-math-7b-instruct
       provider: local_transformers      # veya local_llama_cpp | openai_compatible
       quantization: bf16                  # fp16 | bf16 | int8 | int4 | none
       context_tokens: 32768
       vram_gb_required: 16
       status: active                      # active | staging | retired
   ```

3. **`src/reinmann/llm/roles.yaml`'da rolü bu yuvaya bağla**
   ```yaml
   roles:
     R:MATHEMATICIAN:  { slot: local-primary, temperature: 0.2, top_p: 1.0 }
     R:ADVERSARY:      { slot: local-primary, temperature: 0.7, top_p: 0.95 }
   ```
   Kod değişikliği yoktur. Politika hangi rolün hangi yuvayı kullandığını okur.

4. **Doğrula**
   ```
   python -m reinmann.cli llm check        # yükleme, bağlam kapasitesi, VRAM ölçümü
   python -m reinmann.cli llm smoke       # 1 rol, 1 adım, 1 olay üret
   ```

## MODEL_CARD.md'de bulunması zorunlu alanlar

Bu alanlar eksikse model kabul edilmez; `MODEL_CARD.md` eksikse `llm check` hata verir.
Gerekçe: sistem 6 ay sonra "bu iddia hangi modelin hangi sürümüyle üretildi" diye
soracaktır ve cevaplanabilmelidir.

| Alan | Neden |
| --- | --- |
| Kaynak (URL + commit/revizyon) | Yeniden üretilebilirlik |
| Lisans | Dağıtım ve ticari kullanım sınırı |
| Eğitim kesim tarihi | Literatür tazelığini sınırlar |
| Parametre sayısı / mimari | kapasite planlaması |
| Kuantizasyon yöntemi | Hata kaynağı (int4 özellikle) |
| Bilinen sınırlamalar | "şurada güvenilmez" notunun kaydı |
| Ölçülen donanım ve Throughput | gece penceresi planlaması |

## Kurallar

* **`MANIFEST.yaml` tek doğruluk kaynağıdır.** Kod içinde model adı sabit yazılmaz.
* **Tek model yuvası v1 içindir.** `roles.yaml` farklı rollere farklı yuva verebilir
  (ör. Matematikçi yerel, Doğrulayıcı API); bu zaten desteklenir, sadece v1'de
  tek bir fiziksel slot ile başlanır.
* **API modelleri de aynı yuvadan girer**, `provider: openai_compatible` ile.
  Böylece "yerel mi API mi" sorusu politika katmanında değil, yapılandırmadadır.
* **Eski modeller silinmez**: `status: retired` olur. Bir iddianın üreticisi
  bulunabilmelidir (`INV-13`).
* Ağırlıklar **git'e girmez** (`.gitignore`); manifest, kart ve tokenizer girer.
  Böylece repo hafif kalır, model tarihçesi korunur.
* Model terfi edilirse graph sıfırlanmaz (`INV-20`); yeni model eski grafiği devralır.
