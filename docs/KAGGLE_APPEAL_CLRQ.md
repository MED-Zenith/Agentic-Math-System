# Kaggle Appeal — Routing ID: CLRQ

**Kimden:** Muhafız (kullanıcı: `muhafz`)
**Konu:** Appeal for account reinstatement and notebook review — Routing ID CLRQ
**İlgili içerik:** Notebook `reinmann-27b-v5gold-tpu` (2026-10-16 20:12), automated content review, "resource abuse" gerekçesiyle unpublished + account ban.

> Bu metni Kaggle'ın **Contact Us / appeal** formuna yapıştır. İngilizce, kısa ve saygılı tutuldu;
> iddiayı çürütmeye çalışmıyor, hatayı kabul edip düzeltmeyi gösteriyor.

---

## Appeal text (copy this)

**Subject: Appeal of account ban and unpublished notebook — Routing ID CLRQ**

Hello Kaggle Team,

I am writing to appeal the ban on my account (`muhafz`) and the unpublishing of my
notebook `reinmann-27b-v5gold-tpu` (Routing ID: CLRQ).

**I accept the finding.** On re-reading the notebook against the Community Guidelines,
I can see why it was flagged: one cell started an inference server and exposed it
through a public tunnel. I now understand that using Kaggle compute to host or serve
a model is a violation of the resource-abuse policy, regardless of whether the service
is commercial or private.

**Context, for what it is worth:** the notebook is part of a private, non-commercial
research project on fine-tuning a mathematical reasoning model with LoRA on a TPU.
The serving cell was written for my own one-off evaluation of the resulting adapter
from another machine; it was never used to operate a public service. In practice the
training run never completed and **no TPU quota was consumed (the quota page shows
0 of 20 hours used)**.

**What I have already done to fix it:**
1. Removed the serving/tunnel cell entirely. The notebook now only trains and packages
   the resulting adapter as a downloadable output file; it makes no network calls and
   exposes no endpoint.
2. Removed the artifacts related to publishing an endpoint (the JSON file with a live
   URL, the tunnel download, and the server launch).
3. The updated, compliant notebook is ready and can be shared with your review team.

**My commitment:** I will not use Kaggle compute for hosting or serving models, or for
any purpose that competes with Kaggle's infrastructure, and I will keep my notebooks
within the Community Guidelines going forward.

**Request:** please reinstate my account and, if you consider it appropriate, restore
the notebook with the compliant version. I would be glad to provide the updated notebook
for your review before it is re-run.

Thank you for your time and for reconsidering.

Best regards,
Muhafız (`muhafz`)
Account user ID: 34347678

---

## Notlar (senin için)

1. **Asla ikinci hesap açma.** Aynı kişiye ait yeni hesap, ban'ı kalıcılaştırır (ToS ihlali).
2. **VPN/IP değiştirme, tekrar deneme yok.** Appeal dışında hiçbir kanal yok.
3. İtirazı gönderdikten sonra genellikle yanıt 1-3 hafta sürer; bazen hiç gelmez.
4. Onay gelirse **ilk iş**: uyumlu notebook'u (v12, sunumsuz) push etmek ve tek seferde
   çalıştırmak. Reddedilirse Kaggle TPU yolu bu hesap için kapalıdır.
5. Bu arada proje durmak zorunda değil: `.env`'de `LIGHTNING_API_KEY` duruyor ve depoda
   `train_qlora.py` (Qwen2.5-Math-7B 4-bit QLoRA) hazır. Lightning'in ücretsiz GPU'su
   27B'yi kaldırmaz ama 7B'lik bir eğitimle hattı canlı tutabilir. Karar senin.
