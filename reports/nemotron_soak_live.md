# REINMANN — Nemotron-3-Ultra-550B Otonom Araştırma Koşusu (Round 8 / Phase 0.1)

- **Koşu ID:** `SOAK_20261007_114814`
- **Durum:** `COMPLETED`
- **Başlangıç:** `2026-10-07 11:48:17`
- **Son Güncelleme:** `2026-10-07 12:04:02`
- **Geçen Süre:** `15.8 / 15 dakika`
- **Tamamlanan Tur:** `21`
- **Ortalama Tur Süresi:** `40.0 saniye`

## Token Muhasebesi (Tüm Turlar Dahil)
- **İstem (Prompt) Token:** `29,158`
- **Tamamlama (Completion) Token:** `20,660`
- **Toplam Token:** `49,818`

## Monotonik Verim Hunisi (Monotone Yield Funnel — Fully Reconciled)
- **1. Toplam Tur (Rounds Attempted):** `21`
- **2. Biçimsel Reddedilen (Format Rejected):** `0` (Format Rejection: `0.0%` - Hedef <= 10%)
- **3. Biçimsel Düzgün (Well-formed, 2-Pass, Leaks = 0):** `21`
- **4. CAS Oracle Doğrulaması:** `3`
- **5. Literatür Kaynaklı Eşleşme (Citations Verified):** `0`
- **6. İncelenip Onay Bekleyen (Unverified Survived Review):** `0`
- **7. Belirsiz Denemeler (Inconclusive / Review Rejected):** `21`
- **8. Yeni / Özgün Sav İddiası (Novel Promoted):** `0` *(Ders kitabı müfredatında beklenen: 0)*
- **Muhasebe Doğrulaması:** `21 = 0 + 21` ve `21 = 3 + 0 + 0 + 21 + 0`

## Bilgi Kataloğu Durumu (Normalize İlişkisel Şema)
- **Kayıtlı Kanonik İddia Sayısı (claims):** `69`
- **Toplam Deneme Sayısı (attempts):** `218`
- **Karantinaya Alınan Kaçaklar:** `35`
- **Telemetri Biçim Reddi Kayıtları:** `29`
- **Sav Statüsü (claim_status):** `{"FALSE_KNOWN": 3, "KNOWN_CONDITIONAL": 1, "KNOWN_THEOREM": 9, "OPEN": 55, "VERIFIED_COMPUTATION": 1}`
- **Deneme Statüsü (attempt_status):** `{"INTERVAL_CERTIFIED": 2, "LITERATURE_CONSISTENT": 3, "ORACLE_VERIFIED": 1, "REVIEW_REJECTED": 137, "UNVERIFIED_SURVIVED_REVIEW": 75}`
- **Doğrulama Kapsamı (verification_scope):** `{"EXACT_ARITHMETIC": 1, "INTERVAL_CERTIFIED": 2, "LITERATURE_MATCH": 3, "NONE": 212}`

## Son Tamamlanan Turlar

| Tur | Konu | İspat Süresi | Karar | Kapsam | Token | Durum |
|:---:|:---|:---:|:---:|:---:|:---:|:---:|
| 12 | Polymath15 Certified Upper Bound on Lambda | 30.1s | ❌ REFUTED | `NONE` | 2320 | `COMPLETED` |
| 13 | Backward Heat Flow Root Collision Obstruction | 19.0s | ❌ REFUTED | `NONE` | 2329 | `COMPLETED` |
| 14 | Mollifier Proportion Barrier on Re(s) = 1/2 | 33.2s | ❌ REFUTED | `NONE` | 2398 | `COMPLETED` |
| 15 | Griffin-Ono-Rolen-Zagier Jensen Polynomial Hyperbolicity | 21.5s | ❌ REFUTED | `NONE` | 2474 | `COMPLETED` |
| 16 | Davenport-Heilbronn Counterexample & Arithmetic Euler Product Gate | 9.9s | ❌ REFUTED | `NONE` | 2351 | `COMPLETED` |
| 17 | Hardy Theorem: Infinitely Many Critical Line Zeros | 21.8s | ❌ REFUTED | `NONE` | 2647 | `COMPLETED` |
| 18 | Rodgers-Tao Lower Bound (Lambda >= 0) | 29.9s | ❌ REFUTED | `NONE` | 2358 | `COMPLETED` |
| 19 | Montgomery Pair Correlation under RH | 41.0s | ❌ REFUTED | `NONE` | 2436 | `COMPLETED` |
| 20 | Polymath15 Certified Upper Bound on Lambda | 15.7s | ❌ REFUTED | `NONE` | 2428 | `COMPLETED` |
| 21 | Backward Heat Flow Root Collision Obstruction | 43.5s | ❌ REFUTED | `NONE` | 2786 | `COMPLETED` |

---
*Bu rapor `scripts/run_nemotron_soak.py` tarafından atomik olarak güncellenmektedir.*