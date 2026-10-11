# SECURITY — API Anahtarı Rotasyon Talimatı (GLM Audit FAZA 1)

Bu doküman, GLM 5.3 denetiminin tespit ettiği düz metin anahtar maruziyetinin
kod tarafındaki düzeltmesini ve kullanıcı tarafından yapılması gereken
**manuel rotasyon adımlarını** içerir.

## Durum: Git geçmişi TEMİZ (yeniden yazım GEREKMEZ)

Tüm depo geçmişi bilinen anahtar önlerinde tarandı — **0 gerçek anahtar değeri
commit'lenmemiştir**:

| Önnek | Geçmişte | Not |
| --- | --- | --- |
| `sk-or-v1-` (OpenRouter) | 0 eşleşme | yalnızca takip edilmeyen çalışma dosyalarındaydı |
| `nvapi-` (NVIDIA NIM) | 0 eşleşme | " |
| `sk-ws-` (qwencloudapi) | 0 eşleşme | " |
| `kaggle:CiU…` (Kaggle model-proxy) | 0 eşleşme | yalnızca `credentials/` (gitignored) |
| `KGAT_` (Kaggle token) | yalnız prosa | `docs/41-kaggle-t4x2-procedure.md`'de önkek adı geçer, değer yok |
| `6fec…` (Lightning), `f875…` (KGAT değer) | 0 eşleşme | " |

Sonuç: `git filter-repo` / BFG çalıştırmaya **gerek yoktur**.

## Kod tarafında yapılan düzeltme (commit: security)

7 betikteki gömülü anahtar değerleri kaldırıldı; kod artık **yalnızca ortam
değişkenlerinden** okur ve anahtar yoksa **fail-closed** olarak durur:

| Dosya | Değişken | Okunan ortam değişkeni |
| --- | --- | --- |
| `tools/curate_mathmax_dataset.py` | `OPENROUTER_KEY` | `OPENROUTER_API_KEY` |
| `tools/test_openrouter_free_reasoners.py` | `KEY` | `OPENROUTER_API_KEY` |
| `tools/curate_olympiad_multipath.py` | `API_KEY` | `NVIDIA_API_KEY` |
| `tools/curate_round4_reinmann.py` | `NVIDIA_KEY` | `NVIDIA_API_KEY` |
| `tools/curate_qwen_max_1000.py` | `API_KEY` | `QWENCLOUD_API_KEY` |
| `tools/test_qwen_cloud.py` | `API_KEY` | `QWENCLOUD_API_KEY` |
| `tools/test_qwen_concurrency.py` | `API_KEY` | `QWENCLOUD_API_KEY` |

## KULLANICININ YAPMASI GEREKENLER (platformlara erişim yalnızca sizde)

> Otomatik anahtar üretimi mümkün değildir; aşağıdaki adımlar **siz** yapana
> kadar eski anahtarlar GEÇERLİ ve İHLAL EDİLMİŞ sayılmalıdır.

1. **OpenRouter** — <https://openrouter.ai/settings/keys>
   - Eski `sk-or-v1-…` anahtarını **revoke** et.
   - Yeni anahtar üret → kullanıcı kapsamı ortam değişkenine yaz:
     `OPENROUTER_API_KEY`.
2. **NVIDIA NIM** — <https://build.nvidia.com>
   - Eski `nvapi-…` anahtarını sil; yenisini üret → `NVIDIA_API_KEY`.
3. **qwencloudapi / MaaS** — <https://maas.qwencloudapi.com>
   - Eski `sk-ws-…` anahtarını iptal et; yenisini → `QWENCLOUD_API_KEY`.
4. **Kaggle** — <https://kaggle.com/settings>
   - `KGAT_…` token'ını yenile → `KAGGLE_API_TOKEN` (kullanıcı kapsamı
     ortam değişkeni; mevcut 37 karakterlik değer muhtemelen manifest'teki
     token ile aynı — rotasyon sonrası mutlaka güncelle).
5. **Lightning AI** — <https://lightning.ai>
   - `credentials/credentials_manifest.*` içindeki API anahtarını iptal et,
     yenisini ÜRETİP **yalnızca ortam değişkenine** yaz.
6. **Kaggle model-proxy (staging)** — `kaggle:CiU…` token'ı
   (`credentials/` içinde; expiry 2026-10-04 geçmiş görünüyor).
   Hâlâ kullanılıyorsa yeniden üret.

`WANDB_API_KEY`, `HF_TOKEN`, `ANTIGRAVITY_API_KEY`: depoda ve geçmişte
**yoktur** — rotasyon gerekmez.

## Rotasyon sonrası hijyen

- `credentials/credentials_manifest.json` ve `.md` dosyalarını **sil** veya
  içinde değer taşımayan bir env-referans listesine çevir. (Klasör
  `.gitignore`'dadır; risk OneDrive bulut senkronizasyonudur.)
- Yerel sır deposu olarak `.env` (gitignored) VEYA tercihen kullanıcı
  kapsamı ortam değişkenleri kullanın. `.env.example` yalnızca adları taşır.
- Bu dosyalar OneDrive senkronizasyonundadır: OneDrive paylaşım linki
  oluşturulmadığından emin olun.
