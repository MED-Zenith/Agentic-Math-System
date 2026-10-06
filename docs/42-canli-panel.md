# 42 — Canlı panel (localhost)

Panel **görünümdür, veri kaynağı değildir.**

Bu ayrım kırılamaz. Panel hiçbir şey yazmaz; yalnızca olay
günlüğünü okur ve gösterir. Böylece:

- `INV-04` (durumun tek yazma yolu `graph/fold.py`) bozulmaz
- Panel kapalıyken de sistem çalışır; sadece **görünmez**
- Panelde görülen her şey, sistemde gerçekten olan şeydir

## 1. Başlatma

```
panel\baslat.bat        ← çift tıkla
```

Sıra: Ollama kontrolü → panel sunucusu → tarayıcı açılır → gerçek
ajanlar çalışır.

Adres: <http://localhost:8765>

## 2. Ekran

```
┌──────────────────────────────────────────────────────────────┐
│ Reinmann  canlı panel   olay: 40   son durum: ...  ● bağlı  │
├──────────────────────────────────────────────────────────────┤
│ İLERLEME (graph/fold.py çıktısı)  düğüm:12 PROPOSED:9      │
│                                    KERNEL_CHECKED:3         │
├─────────────────────────────────────┬────────────────────────┤
│                                     │ 23:47 PROOF_CHECKER   │
│   ┌───────────┐                     │   CAN-C02 -> Passed   │
│   │Orchestrator│                    │ 23:47 MATHEMATICIAN   │
│   └─────┬─────┘                     │   E:ProofStep…        │
│   ┌─────┴─────┬───────────┐         │ 23:47 GRAPH_WRITER    │
│ Matematikçi  Kanıt Müh.  Karşıtçı  │   durum: {…}          │
│      └────┬──────┴───┬──────────┐  │ 23:47 ORCHESTRATOR    │
│   Doğrula  Çekirdek  Şüpheci      │   bitti. 12 düğüm     │
└─────────────────────────────────────┴────────────────────────┘
```

**Kutu durumları**

| Görünüm | Anlamı |
| --- | --- |
| parlayan (mavi halka) | şu an çalışıyor |
| yeşil çerçeve | son 45 sn'de hata/uyarı yok |
| **turuncu** çerçeve | model şemaya uymadı — *sistem sağlam* |
| **kırmızı** çerçeve | sistem/aktarım hatası |
| kesikli çerçeve | rol henüz uygulanmadı |

Turuncu ile kırmızının ayrılması bir güzellik değil, doğruluk
meselesidir. Karşıtçının `PARSE_ERROR` vermesi **sistem hatası
değildir**: model beklenen biçimde yanıt vermedi. Bunu kırmızı
göstermek, panelin kendisine yalan söyler.

## 3. İki tür kayıt — karıştırılmaz

`docs/60` §1 bu ayrımı zorunlu kılar:

| | Ne | Nereden |
| --- | --- | --- |
| **İLERLEME şeridi** | araştırma ilerledi mi | `graph/fold.py` çıktısı |
| **sağdaki log** | kim kimi neden çağırdı | `panel/orchestrator.py` |

İlerleme şeridi **türetilmez, ölçülür**. `graph/fold.py`'nin
çıktısı gelmezse şerit eski değerini korur; ekranda ilerleme
varmış gibi gösterilmez.

## 4. Dosyalar

| Dosya | Rol |
| --- | --- |
| `panel/serve.py` | HTTP + SSE sunucu, panel arayüzü. **Yazmaz.** |
| `panel/orchestrator.py` | Ajanları çalıştırır, olayı JSONL'e yazar |
| `panel/log/events.jsonl` | kalıcı olay günlüğü (yeniden başlatmada korunur) |
| `panel/baslat.bat` | çift tıkla |
| `tools/panel_check.py` | 27 test |

## 5. Mimari kural

```
ajan -> olay (Event) -> JSONL -> panel
```

Günlüğü yazan **tek** yer orkestrator'dır ve o da ajanların kendi
çıktı olaylarını yazar. Panel `POST` kabul etmez:

```
$ curl -X POST localhost:8765/x
HTTP 405  {"hata":"panel yazmaz; olay log tek yazma yoludur"}
```

Bu bir `tools/panel_check.py` testidir. Panel bir gün yanlışlıkla
yazmaya başlarsa sessizce geçilmez.

## 6. Bulunan ve düzeltilen hatalar

Panel "çalışıyor" görünüyordu. Aşağıdakiler **yalnızca ölçülerek**
bulundu.

### 6.1 Sunucu tek iş parçacıklıydı — panel kilitleniyordu

Tarayıcı bir sekme açtığında SSE bağlantısı **sonsuza kadar** açık
kalır. `HTTPServer` tek iş parçacıklı olduğu için o bağlantı tek
yuvayı işgal ediyor, `/api/state` kuyrukta kalıyor ve **zaman aşımına**
uğruyordu.

Belirti yanıltıcıydı: sayfa `olay: 0` gösteriyordu, log dosyası ise
5822 bayttı. Veri vardı, sunucu göndermiyordu.

Çözüm: `ThreadingHTTPServer` + `daemon_threads`.

### 6.2 Orchestrator kutusu ekran dışındaydı

Sabit piksel yerleşimi 1024 px pencerede 7 kutudan birini ve
oklarını ekran dışına atıyordu.

Çözüm: 800×600'luk bir "sahne", `#left` genişliğine göre
`transform: scale()` ile küçültülür. 1024/1280/1920 px için sığma
testle doğrulanır.

### 6.3 İlerleme şeridi hep 0/0/0 gösteriyordu

Üretici `kind="graph"` yerine `kind="durum"` yazıyordu; panel
`"graph"` bekliyordu. **Test yine geçiyordu** — yalnızca iki string
bulunduğu için hiçbir şey bağlanmıyordu.

Çözüm: test artık üretici ve tüketicinin tür birimini **dosyadan
okuyarak** karşılaştırır, ve `emit_graph` gerçek bir `Event`
kurulup çağrılarak sayıların graph'ten geldiği doğrulanır.

### 6.4 Bir hata yüzyıllarca kutuyu kırmızı bırakıyordu

Kutu rengi tüm geçmişe bakıyordu. 23:09'daki tek bir
`PARSE_ERROR`, sonraki başarılı turlardan sonra da kutuyu kırmızı
tutuyordu. Bu "şu an kötü" değil, "bir kez kötüydü" demektir.

Çözüm: 45 sn'lik pencere. Yeni olay yoksa kutu nötrleşir.

### 6.5 Testler kullanıcının günlüğüne sahte aktivite yazıyordu

`panel_check.py`, `--sadece` dalgalarını gerçek `events.jsonl`
dosyasına yazıyordu. Panelde **gerçekmiş gibi görünüyordu**.

Çözüm: `REINMANN_PANEL_LOG_DIR` ortam değişkeni. Sunucu ve
orkestrator aynı geçici dizini izler; kullanıcının günlüğüne
dokunulmaz. Test bunu ayrıca doğrular (bayt sayısı değişmemeli).

### 6.6 Tarayıcı kapanınca sunucu düşüyordu

SSE keepalive ping'i Windows'ta üç farklı hata veriyor
(10054 reset, 10053 aborted, 10055 closed socket). Yalnızca ikisi
yakalandığı için sunucu **15 saniyede bir** traceback basıyor ve
panelden düşüyordu.

Çözüm: `except OSError`. Test 6 ani bağlantı kopması üretip
sunucunun ayakta kaldığını ve akışın sürdüğünü doğrular.

## 7. `--sadece` kaldırıldı

`baslat.bat` önce sahte bir dalga gösteriyordu. Gerçek veri
varken ekranda sahte veri görmek yanlış izlenim yaratır.

Artık `baslat.bat` yalnızca **gerçek** ajanları çalıştırır. Ollama
yoksa açıkça "ajanlar çalıştırılmadı" der ve panel boş kalır —
bu, sahte aktivite göstermekten dürüsttür.

## 8. Bugün ne çalışıyor

3 tur gerçek koşu:

| | |
| --- | --- |
| Lean çekirdek kontrolü | 3/3 `S:KERNEL_CHECKED` |
| Matematikçi | 3 tur × 5 olay = 15 olay |
| Karşıtçı | 3 tur `PARSE_ERROR` → **turuncu uyarı**, 0 olay |
| Ölüm mektubu | 0 |
| Düğüm | 12 (9 `S:PROPOSED`, 3 `S:KERNEL_CHECKED`) |

Karşıtçının modeli şemaya uyduramaması **açıkça raporlanır**. Düzeltilmedi, gizlenmedi: sorun `open` bir iş olarak duruyor.
