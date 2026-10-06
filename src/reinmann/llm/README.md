# `src/reinmann/llm/` — Model takma (plug-in) katmanı

Bu paket, `models/` klasöründeki gerçek modeli sistemden ayıran tek noktadır.
Ajanlar modelin ne olduğunu bilmez; sadece bir arayüz çağırır.

## Arayüz sözleşmesi

```python
class ChatModel(Protocol):
    model_id: str          # provenance için kararlı kimlik
    family: str            # model ailesi — rol çeşitlendirme ölçümü bunu kullanır
    max_context: int       # bağlam kapasitesi — görev planlaması bunu kullanır

    def complete(self, messages, *, temperature, top_p, seed,
                 max_tokens, stop=None) -> Completion: ...
```

`Completion` şunları döner: metin, `finish_reason`, kullanılan token sayısı, ham sağlayıcı
yanıtı (denetim için saklanır), geçen süre.

## Sağlayıcılar

```
llm/
  base.py            ← yukarıdaki protokol + Completion tanımı
  registry.py        ← MANIFEST.yaml'ı okur, slot çözer, önbellekler
  roles.yaml         ← rol → slot + sampling  (model eklemek burada tek satırdır)
  providers/
    local_transformers.py   ← HF / saf transformers, yerel ağırlık
    local_llama_cpp.py      ← .gguf, CPU/GPU karışımı, laptop için en verimli yol
    openai_compatible.py    ← OpenAI uyumlu herhangi bir uç nokta
    dummy_echo.py           ← v0 test modeli: LLM olmadan determinizm testleri için
```

## `dummy_echo.py` neden var

`v0` hedefi "replay determinizmi + donanımdan bağımsız görev sırası". Bunun için
gerçek bir model gerekmez. Deterministik, anlamsız yanıt üreten sahte bir sağlayıcı,
tüm altyapıyı tek başına test edilebilir kılar. Model yokken da `spec_lint.py` ve
`fold_check.py` çalışır; yeni test gerektirmez.

## Sıcaklık ve rol ayrımı buraya aittir

`roles.yaml`, kurgudaki epistemik çeşitliliği tanımlar:

```yaml
roles:
  R:MATHEMATICIAN:   { slot: local-primary, temperature: 0.2, top_p: 1.0 }
  R:ADVERSARY:       { slot: local-primary, temperature: 0.7, top_p: 0.95 }
  R:VERIFIER:        { slot: local-primary, temperature: 0.3, search: beam }
```

Ama unutmayın: **farklı sıcaklık bağımsızlık değildir** (`docs/20` §13). Aynı slot iki
role bağlandığında bağımsızlık ölçümü bunu **raporlar** (yüzey örtüşmesi yüksek).
Gerçek bağımsızlık farklı *yüzey*den gelir; bu yüzden `roles.yaml`'ya ek olarak
`attack_taxonomy` yüzey eşlemesi de burada tutulur:

```yaml
  R:ADVERSARY:
    slot: local-primary
    temperature: 0.7
    surfaces: [A:SCOPE_MISMATCH, A:UNJUSTIFIED_STEP, A:COUNTEREXAMPLE_CERTIFIED]
```

## Bilinmeyen kısıt: doğrulama LLM değildir

`llm/` paketinden **hiçbir şey** `E:KernelCheckPassed` veya
`E:CounterexampleCertified` üretemez. Bu iki olayın tek üreticisi `verify/` paketidir
(`INV-01`, `INV-02`). Model takma katmanı kasıtlı olarak bu yetkiye erişemez.
