# REINMANN — Nemotron-3-Ultra-550B Otonom Araştırma Koşusu (Round 8 / Phase 0.1)

- **Koşu ID:** `SOAK_20261007_144720`
- **Durum:** `COMPLETED`
- **Başlangıç:** `2026-10-07 14:47:23`
- **Son Güncelleme:** `2026-10-07 15:02:39`
- **Geçen Süre:** `15.3 / 15 dakika`
- **Tamamlanan Tur:** `16`
- **Ortalama Tur Süresi:** `52.3 saniye`

## Token Muhasebesi (Tüm Turlar Dahil)
- **İstem (Prompt) Token:** `26,499`
- **Tamamlama (Completion) Token:** `16,602`
- **Toplam Token:** `43,101`

## Monotonik Verim Hunisi (Monotone Yield Funnel — Fully Reconciled)
- **1. Toplam Tur (Rounds Attempted):** `16`
- **2. Biçimsel Reddedilen (Format Rejected):** `0` (Format Rejection: `0.0%` - Hedef <= 10%)
- **3. Biçimsel Düzgün (Well-formed, 2-Pass, Leaks = 0):** `16`
- **4. CAS Oracle Doğrulaması:** `2`
- **5. Literatür Kaynaklı Eşleşme (Citations Verified):** `0`
- **6. İncelenip Onay Bekleyen (Unverified Survived Review):** `0`
- **7. Belirsiz Denemeler (Inconclusive / Review Rejected):** `16`
- **8. Yeni / Özgün Sav İddiası (Novel Promoted):** `0` *(Ders kitabı müfredatında beklenen: 0)*
- **Muhasebe Doğrulaması:** `16 = 0 + 16` ve `16 = 2 + 0 + 0 + 16 + 0`

## Bilgi Kataloğu Durumu (Normalize İlişkisel Şema)
- **Kayıtlı Kanonik İddia Sayısı (claims):** `69`
- **Toplam Deneme Sayısı (attempts):** `234`
- **Karantinaya Alınan Kaçaklar:** `35`
- **Telemetri Biçim Reddi Kayıtları:** `29`
- **Sav Statüsü (claim_status):** `{"FALSE_KNOWN": 3, "KNOWN_CONDITIONAL": 1, "KNOWN_THEOREM": 9, "OPEN": 55, "VERIFIED_COMPUTATION": 1}`
- **Deneme Statüsü (attempt_status):** `{"INTERVAL_CERTIFIED": 2, "LITERATURE_CONSISTENT": 3, "ORACLE_VERIFIED": 1, "REVIEW_REJECTED": 153, "UNVERIFIED_SURVIVED_REVIEW": 75}`
- **Doğrulama Kapsamı (verification_scope):** `{"EXACT_ARITHMETIC": 1, "INTERVAL_CERTIFIED": 2, "LITERATURE_MATCH": 3, "NONE": 228}`

## Son Tamamlanan Turlar

| Tur | Konu | İspat Süresi | Karar | Kapsam | Token | Durum |
|:---:|:---|:---:|:---:|:---:|:---:|:---:|
| 7 | Griffin-Ono-Rolen-Zagier Jensen Polynomial Hyperbolicity | 26.2s | ❌ REFUTED | `NONE` | 2677 | `COMPLETED` |
| 8 | Davenport-Heilbronn Counterexample & Arithmetic Euler Product Gate | 26.4s | ❌ REFUTED | `NONE` | 2671 | `COMPLETED` |
| 9 | Hardy Theorem: Infinitely Many Critical Line Zeros | 74.6s | ❌ REFUTED | `NONE` | 2730 | `COMPLETED` |
| 10 | Rodgers-Tao Lower Bound (Lambda >= 0) | 41.4s | ❌ REFUTED | `NONE` | 2301 | `COMPLETED` |
| 11 | Montgomery Pair Correlation under RH | 113.5s | ❌ REFUTED | `NONE` | 2598 | `COMPLETED` |
| 12 | Polymath15 Certified Upper Bound on Lambda | 33.3s | ❌ REFUTED | `NONE` | 2935 | `COMPLETED` |
| 13 | Backward Heat Flow Root Collision Obstruction | 45.3s | ❌ REFUTED | `NONE` | 2824 | `COMPLETED` |
| 14 | Mollifier Proportion Barrier on Re(s) = 1/2 | 30.3s | ❌ REFUTED | `NONE` | 2718 | `COMPLETED` |
| 15 | Griffin-Ono-Rolen-Zagier Jensen Polynomial Hyperbolicity | 42.1s | ❌ REFUTED | `NONE` | 2751 | `COMPLETED` |
| 16 | Davenport-Heilbronn Counterexample & Arithmetic Euler Product Gate | 56.2s | ❌ REFUTED | `NONE` | 2853 | `COMPLETED` |

---
*Bu rapor `scripts/run_nemotron_soak.py` tarafından atomik olarak güncellenmektedir.*