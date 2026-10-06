# 41 — Kaggle T4×2 Ölçüm Prosedürü

Makine-okunur karşılığı: `ops/kaggle/notebook/bench.py` (kaynak) ve
`ops/kaggle/notebook/kernel.ipynb` (üretilmiş çalışan notebook).
Çevrimdışı doğrulama: `tools/kaggle_check.py` (61 test, GPU gerekmez).
Gönderim/izleme: `tools/kaggle_push.py`, `tools/kaggle_watch.py`.

## 1. Bu prosedür neden var

`spec/resources.json → profiles.laptop_5700u_32gb_4b` laptop profilini
**ölçülmüş** olarak tutar. İlkesi şudur:

> *"Kabilite beyan değil ölçümdür. Uydurulmuş değer en sık sessiz hatadır."*

T4×2 profili ise henüz **yoktur**. Bu prosedür o profilin **nasıl
ölçüleceğini** tanımlar. Kuralların bağlayıcılığı gereği, T4 rakamları
tahmin edilip yazılmayacak — ölçülecek. Bu doküman o ölçümün
tarifidir.

Ayrıca bu, `OPEN-07` ("4B ölçümleri 3B ile alınmış") kalıntılarını
temizleyen bir ölçümdür: laptop rakamları `math-v3` (4B) ile yeniden
alınmış, T4 de aynı modelle alınacaktır.

## 2. Ölçüm öncesi ölçülenler (bu oturumda, yerelde)

Bunlar tahmin değil, **yapılan** ölçümlerdir. Notebook'un ilk çalıştırmasının
patlamaması için gereklidir.

| Konu | Ölçülen | Sonuç |
| --- | --- | --- |
| `transformers` 4.57.6 (lokal) | `Qwen3_5*` sınıfları | **Yok** → 5.x şart |
| `transformers` 5.18.0 | `Qwen3_5*` sınıfları | **22 sınıf var** |
| Model sınıfı | `AutoModelForCausalLM` + `generate` | **Çalışıyor** |
| `AutoProcessor` | image processor yüklemesi | **Çöktü** (torchvision+Pillow yok) |
| Checkpoint yapısı | safetensors başlığı (indirmeden okundu) | **723 tensor**, tek parça 8.455 GB |
| Parametre dağılımı | şekillerden hesaplandı | metin **4.206B** (7.83 GB fp16), vision **0.334B** (0.62 GB fp16) |
| Vision kulesi | `model.visual.*` | **297 tensor** — hiç kullanılmıyor |
| `lm_head` | checkpoint'te var mı | **Yok** → tied embeddings (`embed_tokens` çıktı katmanı) |
| **Gerçek yükleme** | `AutoModelForCausalLM.from_pretrained` | **missing 0, unexpected 0, mismatched 0** |
| `config.json` | katman tipi | 32 katman = 24 `linear_attention` + 8 `full_attention` |
| `config.json` | GQA | 4 KV başlık × 256 head_dim |
| KV cache @16k | 8 tam dikkat katmanı | ≈ 0.5 GB |
| T4 belleği | 16 GB | iki replika (7.83 GB × 2) sığar |
| Compute capability | T4 = sm_75 | **bf16 tensor core yok** → FP16 kullanılır |
| Rol prompt dosyaları | bozuk karakter (U+FFFD) | **0** (konsol gösterimi karışıklığıydı) |
| `//` yorum ayrıştırıcı | regex sürümü | **Tek satırda bozuk** → tarayıcıya geçildi |

### 2.0.1 Ağırlık sayımı güvenlik ağı (en tehlikeli hata)

Eksik (`missing`) anahtarlar **rastgele başlatılır**. Hata vermez, uyarı
zaten gider; model sessizce **yanlış matematik** üretir ve sözleşme testi
yine yeşil geçebilir. Bu yüzden notebook yalnızca "yüklendi" demekle
yetinmez, anahtar **sayılarını** raporlar:

```python
model, info = AutoModelForCausalLM.from_pretrained(
    ..., output_loading_info=True)      # eksik/şaşmış/boyut uyuşmazlığı
```

Eksik anahtarların hepsi `vision` içeriyorsa sorun yoktur. **Metin**
ağırlığı eksikse sonuç güvenilmez sayılır ve `errors[]`'e yazılır.

### 2.0.2 Ölçülen bir yanlış negatif (yöntem notu)

İlk kontrol (`tools/probe_ckpt_keys.py`) ham anahtar adlarını
karşılaştırdı ve şu sonuca vardı:

> *"23 metin anahtarı eksik → `AutoModelForCausalLM` bu checkpoint'i
> sağlıklı yüklemez."*

**Bu yanlıştı.** `transformers` 5'te ad eşleme sınıf özniteliğinde
değil, yükleme motorunda (`transformers/core_model_loading.py`:
`ConversionOps`, `PrefixChange`, `GroupWeightRename`). Motor
`model.language_model.*` → `model.*` dönüşümünü kendisi yapıyor.

Kesin yöntem (`tools/probe_load_path.py`, **9/9 geçti**): gerçek
adlandırmaya sahip *yapay* bir checkpoint üretip gerçek yükleme yolunu
çalıştırmak — 8.4 GB indirmeden. Sonuç: `missing 0, unexpected 0`.

Ders: **yükleme motorunu çalıştırmadan yükleme davranışı hakkında
hüküm verme.** Özellikle iki hata biçimi (sessizce yok saymak ↔ rastgele
başlatmak) zıt sonuç verir; hangisinin olacağını ancak çalıştırma söyler.

### 2.0.3 Ağ hızı: bu bir dizüstü sorunu

Xet taşıyıcısı bu makinede ~**66 KB/s** ile süründü (xet günlüğü:
`connection struggling`, 3.8 GB saatlerce). Tam indirme bu hızla
saatlerce sürecekti, bu yüzden durduruldu.

Bu **Kaggle sorunu değildir** — Kaggle'ın ağı hızlıdır. Yine de
indirme gereksinimini 8.4 GB'den ~90 KB'a indirmek mümkün oldu:
safetensors dosyasının **başlığı** tüm anahtar adlarını içerir, dosyanın
başındadır. `tools/probe_ckpt_header.py` HTTP Range isteğiyle ilk 8 MB'yi
okur (başlık 89.456 bayt) ve kalan anahtar listesini diske yazar. Aynı
bilgi, indirmeden.

### 2.1 Kritik çıkarım: vision kulesi kullanılmıyor

`AutoProcessor` çöktüğü için **metin-only** yol (`AutoModelForCausalLM`)
seçildi ve gerçek yükleme ile doğrulandı (missing 0). Ölçülen
kazanç: **297 tensor, 0.62 GB fp16** yüklenmiyor. `OPEN-11` bu ölçümle
 kapanır.

### 2.2 Kritik çıkarım: T4'te nicelememe gerekmez

Laptop Q4_K_M (4.3 bit) kullanıyor çünkü VRAM yok. T4'te 16 GB VRAM
var; FP16 (8.4 GB) rahat sığar. Bu, `spec/resources.json`'ın
"politika donanımı bilmez" ilkesinin doğrudan uygulamasıdır: model
biçimi bir kabilite kararıdır.

## 3. Erişim: elle yazılan 401 yanıltmıştı

İlk ölçüm şöyleydi:

| Uç nokta | Sonuç |
| --- | --- |
| `POST /oauth2/introspect` | 200 JSON |
| `POST /kernels/push` (elle yazıldı) | **401** |

Buradan "token yazma yetkisi yok, notebook gönderilemez" sonucu
çıkarıldı ve kullanıcıya tarayıcı adımı önerildi. **Bu sonuç yanlıştı.**

Gerçek neden: kurulu `kaggle` CLI **1.7.4.5** sürümündü ve `KGAT_`
Bearer token'ını desteklemiyordu — HTTP Basic gönderiyor, Kaggle HTML
döndürüyordu (`Expecting value: line 1 column 1`). PyPI'da 2.x serisi
var. `kaggle==2.2.4` kurulunca `kagglesdk` üzerinden
`get_access_token_from_env` ile Bearer desteği geldi ve push çalıştı:

```
Kernel version 1 successfully pushed.
https://www.kaggle.com/code/muhafz/reinmann-t4-x2-benchmark
```

Elle denenen dört biçimin (multipart, zip, `X-Kaggle-ApiVersion`,
Basic) hepsinin 401 dönmesi **"yetki yok" kanıtı değildi**; "bu istemci
veya bu protokol yanlış" demekti. İkisi ayrılabilir değildi ama
ayrılmaya çalışılmadı.

### Ders

```
Bir API'ye erişim sorunu "401 döndü" diye kapanmaz.
  -> Once GERCEK ISTEMCIYI bul ve onunla dene.
  -> Elle yazilan protokol denemeleri yetki tanisina kanit degildir.
  -> "Olcum dogru, yorum yanlis" ayrimi her seferinde yapilmalidir.
```

Bu oturumde ikinci kez aynı hata yapıldı: `kaggle --verbose` denendi,
`pip install -U kaggle` "başarılı" çıktısı verdi ama sürüm değişmedi,
ve **neden değişmediği araştırılmadı**. Asıl soru oradaydı.

## 3a. Sistem kosularindan cikan dersler (v1-v8)

Sistem notebook'u (`system.ipynb`) T4'te **calistirilabilir duruma
getirmek** icin 8 kosu yapildi. Asagidaki hatalar KALICI olarak
cozuldu ve `tools/kaggle_check.py` (81 test) icinde geri donmeleri
engelleniyor.

### 3a.1 Donanim sinirlari (kod hatasi DEGIL)

| bulgu | kaynak | karar |
| --- | --- | --- |
| FA2 sm_75'te yok | "FA2 is only supported on devices with compute capability >= 8" | `TRITON_ATTN` |
| tp=2 + util=0.90 -> OOM | "402.75 MiB is free" | tek GPU, util 0.80 |
| `XFORMERS` gecersiz | "Unknown attention backend" | `TRITON_ATTN` |
| imajda `pip` yok | venv `ensurepip` basarisiz | venv yolu birakildi |

### 3a.2 Surum iddiam yanlitti

v3-v7 arasinda "vLLM 0.30.0 `hub>=0.34` istiyor, transformers 5.18
`hub>=1.31` istiyor, ikisi ayni ortamda olamaz" denildi. **Yanlitti.**
v7 logu: `vLLM imajda kurulu degil (sorun degil)`. Catisma kendi
`pip install vllm` cagrimizdan geliyordu; imajda vllm hic yoktu.

Yerel olcum tersini kanitladi:
```
tf 5.18.0 hub 1.33.0
AutoModelForCausalLM OK
ResolvedRevision: VAR
```
Ayni kombinasyon **calisiyor**. Kaggle'daki hata surumden degil,
**kirik/kismi kurulumdan** idi.

### 3a.3 Asil bulgu: sys.modules onbellegi (v8)

En zor hata. v8 logu, ayni komutun IKI farkli yerde farkli sonuc
verdigini gosterdi:

```
[OK ] OK 5.18.0 1.33.0 qwen3_5=4     <- alt surec (subprocess)
[OK ] import calisiyor
!! ImportError: ResolvedRevision      <- notebook hucresi
```

Sebep: `transformers` bu notebook'ta **daha once** import edildi
(adim 1), `huggingface_hub` da adim 4'te. Python modulleri
`sys.modules`'de onbelleklenir; pip dosyalari degistirdi ama
**bellekteki eski modul** kullanildi. Disk dogru, bellek yanlis.

Cozum: `sys.modules`'dan `transformers*`, `huggingface_hub*`,
`tokenizers*` dusurulup yeniden import edilir. `torch`'a dokunulmaz.

**Ders:** bir paketi notebook ortasinda kurup **ayni oturumda**
kullanacaksan, onbellek temizligi zorunludur. Ayni is temiz bir alt
surecte calisir; hucrede calismaz.

### 3a.4 Dogrulama sifirdan cikiyor

Surum yazdirmak **kanit degil**. v7'de log `surumler: tf 5.18.0
hub 1.33.0` yaziyordu ve import yine basarisizdi. Dogrulama iki kosul
icerir:

1. `from transformers import AutoModelForCausalLM` gercekten calisir
2. `qwen3_5` auto-mapping'de **kayitlidir**

Ikinci kosul sart: `transformers 4.57.6` import olur ama qwen3_5
sinifi YOKTUR (`tools/probe_qwen35.py` ile olculdu).

### 3a.5 Guvenlik notu: iki farkli token

Süreç ortaminda iki farkli `KAGGLE_API_TOKEN` vardi:
shell/process env -> 401 (bozuk), User kapsami -> 200 (gecerli).
Uzunluk (37) ve onek (`KGAT_`) ayniydi; ayirt edici olan tek sey
**karsilastirma** (hash) oldu. `tools/kaggle_watch.py` artik daima
User kapsamini okur. Bir sifrenin gecerliligi onek ve uzunlukla
degil, o sifreyle yapilan istegin sonucuyla anlasilir.

### 3a.6 Dogrulama zinciri (her kosuda genisledi)

Tek bir "import calisiyor" kontrolu yeterli DEGIL. Her kosuda yanlis
kanit uretildi; zincir su sirayla sertlestirildi:

| kosu | iddia | neden yanlis |
| --- | --- | --- |
| v7 | `surumler: tf 5.18.0 hub 1.33.0` | surum dogru, import yine basarisiz |
| v8 | `import OK` (subprocess) | hucrede basarisiz (sys.modules onbellegi) |
| v9 | `import + qwen3_5=4` | `safe_open(backend=)` patliyor |

Guncel zincir (notebook'ta uygulandi, `tools/kaggle_check.py` 86 test):

1. `from transformers import AutoModelForCausalLM` gercekten calisir
2. `qwen3_5` auto-mapping'de **kayitlidir** (4.x import olur ama sinif yok)
3. `safetensors.safe_open` imzasi `backend`/`device` parametresini **kabul eder**
4. `model.safetensors` boyutu **>= 2 GB** (0 bayt = LFS pointer = rastgele agirlik riski)
5. Yukleme sonrasi `missing_keys` **0** ve metin anahtarlari eksik **degil**

### 3a.7 En tehlikeli sessiz hata

Eksik agirlik dosyasiyla `from_pretrained` **HATA VERMEZ**; rastgele
agirlik uretir. Sistem calisir, sozlesme testi gecer, graph katlanir —
ama model matematik yapmaz. Bu yuzden dosya boyutu yuklemeden ONCE
denetlenir ve eksikse yukleme yapilmaz (`errors[]`'e yazilir).

Bu, projedeki `INV-01`/`INV-13` ilkesinin donanim katmanindaki karsiligi:
**beyan degil, olcum.** Dosya "indirildi" demiyor, olculuyor.

## 4. Çalıştırma prosedürü

### 4.1 Hazırlık (bilgisayarında)

```powershell
python tools/kaggle_push.py         # sürüm + token + dosya + 61 test
python tools/kaggle_push.py --push  # gönder ve çalıştır
python tools/kaggle_watch.py        # bitene kadar izle, sonucu indir
```

`kaggle_push.py` push'tan önce şunları doğrular: CLI 2.x, token geçerli,
notebook dosyaları mevcut, `kaggle_check.py` 61/61.

`kaggle_check.py` şunları doğrular:

- Notebook JSON geçerli, 14 hücre
- 9 rol prompt'u **gömülü** ve repo ile birebir aynı (kopma yok)
- Sözleşme ayrıştırıcı 13 gerçek model çıktı biçiminde doğru davranıyor
- Ağırlık sayımı güvenlik ağı yerinde (`output_loading_info`)
- Her kod hücresi ayrı ayrı derleniyor
- Gizli anahtar / Kaggle dataset / `git clone` **yok**
- `PROMPTS` hücresi `import torch`'tan önce geliyor

### 4.2 Kaggle'da

Kod tarafı tamam: `kaggle kernels push` gönderir **ve çalıştırır**,
`kaggle kernels status` ilerlemeyi verir, `kaggle kernels logs`
yürütme günlüğünü döker. Tarayıcıya gerek yok.

Tarayıcıdan bakmak istenirse:
**https://www.kaggle.com/code/muhafz/reinmann-t4-x2-benchmark**

### 4.3 Ne kadar sürer

| Aşama | Süre |
| --- | --- |
| pip (transformers + accelerate + flash-linear-attention) | 2–4 dk |
| Model indirme (8.4 GB, HF) | 2–5 dk |
| Yükleme (2 replika) | 1–2 dk |
| Ölçümler (canlı kontrol, 3× decode, 3× prefill, 3× sözleşme, eşzamanlılık, 16k bağlam, 2× zonlama) | 10–20 dk |
| **Toplam** | **≈ 20–35 dk** |

Kaggle GPU kotası harcanır: günlük 30 saatlik GPU sınırından bu ~0.5 saat.

## 5. Notebook ne ölçer

| # | Ölçüm | Neden |
| --- | --- | --- |
| 1 | Ortam (GPU, sürüm, FLA) | Sonuçların hangi yazılımda alındığı belli olsun |
| 2 | Model yükleme (süre, parametre, VRAM) | `model_slots` kabilitesinin dayanağı |
| 3 | **Canlı kontrol** | Model metin üretiyor mu — hız ölçümünden önce |
| 4 | Decode (3×) | Laptop 5.7 tok/s ile karşılaştırma |
| 5 | Prefill (512/2048/8192) | Decode'den **ayrı** ölçülür; `generate` içinde karışır |
| 6 | Laptop karşılaştırması | Uygulanabilirlik kararı |
| 7 | **Sözleşme testi** (gerçek rol prompt'u) | JSON şema uyumu |
| 8 | **Eşzamanlılık** (2 replika, 2 akış) | `OPEN-08`'in gerçek cevabı |
| 9 | Uzun bağlam (16k dolu) | 16k kapasite beyan değil ölçüm |
| 10 | Zonlama + determinizm | `INV-14`; Ollama'da stokastikti |

### 5.1 Neden iki replika

`OPEN-08` şu soruyu açık bıraktı: *"5 slot hız kazandırmıyor (1.06×),
çözüm tasarlanmadı."* Laptop'ta slot'lar aynı ağırlıkları paylaşıyordu;
T4×2'de **iki ayrı T4'e birer tam replika** konulabilir (8.4 GB × 2 =
16.8 GB, 2 × 16 GB'e sığar). Bu, "slot paylaşımı" ile "slot = ayrı
donanım" ayrımını ölçer. Sonuç ne çıkarsa çıksın **kayda geçer** —
kazanç yoksa kazanç yoktur ve mimari buna göre kurulur.

## 6. Karşılaştırmanın sınırı

Notebook iki şeyi **birlikte** değiştirir:

```
  donanim    : CPU (Vega 8, VRAM yok)  ->  GPU (T4 ×2, 16 GB)
  hassasiyet : Q4_K_M (4.3 bit)        ->  FP16 (16 bit)
```

Bu yüzden "kaç kat hızlı" rakamı **saf donanım hızını tek başına
ölçmez.** Şu soruyu cevaplar:

> *"Reinmann T4'te uygulanabilir mi?"* → EVET / HAYIR

Şu soruyu cevaplamaz:

> *"T4, aynı iş yüküyle laptop'tan kaç kat hızlı?"* → bunun için
> **her iki tarafta da aynı biçim (Q4_K_M) ve aynı çalışma zamanı
> (llama.cpp)** gerekir.

Notebook bu sınırı `CONFOUND` sabitiyle raporun başında ve sonunda
yazar. Karışıklığı gizlemek, sonucu olduğundan iyi göstermekten
iyidir: Q4→FP16 geçişi T4'te doğru tercihtir (VRAM varken nicelemeye
gerek yok), yalnızca çarpanı **üstte** tahmin eder.

## 7. Çıktılar

- Konsol: 10 ölçümün tamamı + karşılaştırma tablosu
- `/kaggle/working/reinmann_t4x2_results.json` — makine-okunur tam kayıt

Hata durumunda bile rapor **yazılır**: her adım `try/except` içindedir,
`errors[]` dolu olur ve diğer ölçümler devam eder. Notebook ortada
patlamaz.

## 8. Ölçüm sonrası yapılacaklar

1. Sonuçları `spec/resources.json → profiles.t4x2_kaggle` altına
   **ölçülen** değerlerle yaz (tahmin değil).
2. `OPEN-07` (3B/4B karışımı) ve `OPEN-08` (slot kazancı) durumunu
   güncelle.
3. `RESOURCE_SCHEDULER` için yeni kabilite profili tanımla — politika
   kodu değişmez (`INV-23`).
4. T4'te ölçülen `prefill/decode` oranı 10:1'in altına düşerse
   "uzun oku, kısa yaz" kuralı gevşer ve bu dokümana not düşülür.
