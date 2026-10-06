# REINMANN — Nemotron-3-Ultra-550B Otonom Araştırma Koşusu (Round 8 / Phase 0.1)

- **Koşu ID:** `SOAK_20261006_182230`
- **Durum:** `COMPLETED`
- **Başlangıç:** `2026-10-06 18:22:32`
- **Son Güncelleme:** `2026-10-06 18:23:40`
- **Geçen Süre:** `1.2 / 1 dakika`
- **Tamamlanan Tur:** `1`
- **Ortalama Tur Süresi:** `64.4 saniye`

## Token Muhasebesi (Tüm Turlar Dahil)
- **İstem (Prompt) Token:** `1,819`
- **Tamamlama (Completion) Token:** `952`
- **Toplam Token:** `2,771`

## Monotonik Verim Hunisi (Monotone Yield Funnel)
- **1. Toplam Tur (Rounds Attempted):** `1`
- **2. Biçimsel Düzgün (Well-formed, 2-Pass, Leaks = 0):** `1` (Format Rejection: `0.0%` - Hedef <= 10%)
- **3. CAS Oracle Doğrulaması:** `0`
- **4. Literatür Kaynaklı Eşleşme (Citations Verified):** `0`
- **5. Belirsiz Denemeler (Inconclusive):** `1`
- **6. Yeni / Özgün Sav İddiası (Novel Promoted):** `0` *(Ders kitabı müfredatında beklenen: 0)*

## Bilgi Kataloğu Durumu (Normalize İlişkisel Şema)
- **Kayıtlı Kanonik İddia Sayısı (claims):** `104`
- **Toplam Deneme Sayısı (attempts):** `183`
- **Karantinaya Alınan Kaçaklar:** `35`
- **Telemetri Biçim Reddi Kayıtları:** `29`
- **Sav Statüsü (claim_status):** `{"FALSE_KNOWN": 4, "KNOWN_CONDITIONAL": 2, "KNOWN_THEOREM": 31, "OPEN": 67}`
- **Deneme Statüsü (attempt_status):** `{"INCONCLUSIVE": 85, "INTERVAL_CERTIFIED": 3, "LITERATURE_CONSISTENT": 36, "ORACLE_VERIFIED": 4, "REVIEW_REJECTED": 6, "UNVERIFIED_SURVIVED_REVIEW": 49}`
- **Doğrulama Kapsamı (verification_scope):** `{"INTERVAL_CERTIFIED": 3, "LITERATURE_MATCH": 36, "NONE": 140, "SYMBOLIC_IDENTITY": 4}`

## Son Tamamlanan Turlar

| Tur | Konu | İspat Süresi | Karar | Kapsam | Token | Durum |
|:---:|:---|:---:|:---:|:---:|:---:|:---:|
| 1 | Hardy Theorem: Infinitely Many Critical Line Zeros | 56.6s | ❌ REFUTED | `NONE` | 2771 | `COMPLETED` |

---
*Bu rapor `scripts/run_nemotron_soak.py` tarafından atomik olarak güncellenmektedir.*