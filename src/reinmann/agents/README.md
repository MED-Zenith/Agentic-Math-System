# `src/reinmann/agents/` — Ajan sistemi

11 rol. Her rol **ayrı bir paket**, hepsi **aynı 8 dosyalık şablona** göre. Roller
`spec/roles.json` ve `spec/permissions.json` ile tanımlıdır; bu klasör o sözleşmenin
Python karşılığıdır.

## Roller

| Paket | Rol | Kimlik | Varlık tipi |
| --- | --- | --- | --- |
| `researcher/` | Araştırmacı | `R:RESEARCHER` | LLM |
| `hypothesis_generator/` | Hipotez Üretici | `R:HYPOTHESIS_GENERATOR` | LLM |
| `skeptic/` | Şüpheci | `R:SKEPTIC` | LLM |
| `mathematician/` | Matematikçi | `R:MATHEMATICIAN` | LLM |
| `adversary/` | Karşıtçı | `R:ADVERSARY` | LLM |
| `experimentalist/` | Deneyselci | `R:EXPERIMENTALIST` | hesaplama (CPU) |
| `verifier/` | Doğrulayıcı | `R:VERIFIER` | LLM + arama |
| `proof_engineer/` | Kanıt Mühendisi | `R:PROOF_ENGINEER` | LLM + Lean |
| `library_curator/` | Kütüphane Küratörü | `R:LIBRARY_CURATOR` | LLM + analiz |
| `reporter/` | Raporlayıcı | `R:REPORTER` | salt-okunur analiz |
| `orchestrator/` | Orkestratör | `R:ORCHESTRATOR` | kontrol düzlemi |

Servisler ajan değildir, bu yüzden burada **değildirler**: `policy/`, `scheduler/`,
`gate/`, `graph/`, `verify/`, `audit/`, `metrics/`, `bus/`. Bu ayrım bilinçlidir —
`INV-04` gereği graph'e yalnızca `graph/` yazar; ajanlar yalnızca olay üretir.

## Her rol paketinin şablonu (8 dosya)

```
<rol>/
  __init__.py
  agent.py         # rolün davranışı: girdi olay → çıktı olay
  prompt.py        # bu rolün prompt şablonu (sürümlü, hash'lenir)
  schema.py        # bu rolün ürettiği/istediği olayların doğrulaması
  tools.py         # role izin verilen dış araçlar (izin matrisinden türetilir)
  sandbox.py       # görev ömürlü özel çalışma alanı (INV-11)
  errors.py        # role özel hata sınıfları ve yeniden deneme politikası
  tests.py         # rolün sözleşme testleri
```

## Zorunlu kurallar (her rol için aynı)

1. **Durumsuz.** Rol, kendi durumunu görev çalışma alanında tutar, global graph'e
   yazamaz. Durum `E:` olaylarıyla akır (`INV-11`).
2. **Doğrudan konuşmaz.** Başka role mesaj göndermez; olay üretir, `bus/` dağıtır
   (`INV-03`). Nereye gönderebileceği `spec/permissions.json`'dan okunur.
3. **Durum yazmaz.** `agent.py` hiçbir zaman durum alanı üretmez; durumu `graph/`
   katlar (`INV-04`).
4. **Provenance zorunlu.** Her üretilen olay model ailesi, sıcaklık, seed, prompt
   hash'i ve araç zinciri taşır; eksikse event bus reddeder (`INV-13`).
5. **Bağlam geçmiş değildir.** Ajan, kendi `sandbox/`'ındaki dosyalara işaretçi listesi
   verilir; tam geçmiş bağlama gömülmez (`INV-12`).
6. **Kendini doğrulamaz.** Hiçbir rol `S:KERNEL_CHECKED` üretemez; yalnızca
   `verify/` yazar (`INV-01`). Hiçbir rol kendi iddiasına `S:VERIFIED` yazamaz.
7. **Güven puanı yayınlamaz.** Belirsizlik, `coverage` + `limitations` +
   `evidence_kind` alanlarıyla yapısal olarak raporlanır (`INV-14`).

## Rol kayıt defteri

`registry.py` her rolü şu bilgilerle kaydeder:

```python
RoleSpec(
    role_id="R:ADVERSARY",
    package="reinmann.agents.adversary",
    input_events=[...],                 # spec/event_contract.json'dan
    output_events=[...],
    allowed_peers={...},                # spec/permissions.json'dan
    llm_slot=..., sampling={...},       # llm/roles.yaml'dan (model plug-in)
    resource_requirement={...},         # config/profiles/*.yaml'dan
    timeout_s=..., max_attempts=...,
)
```

Rol sözleşmesi **koda gömülmez**; JSON/YAML'dan okunur. Kod tabanındaki değişiklik
"yeni davranış"tır, "yeni rol" değildir. Yeni rol eklemek = klasör + manifest kaydı.
