# REINMANN — Nemotron-3-Ultra-550B Otonom Araştırma Koşusu (Round 8 / Phase 0.1)

- **Koşu ID:** `SOAK_20261007_001620`
- **Durum:** `COMPLETED`
- **Başlangıç:** `2026-10-07 00:16:22`
- **Son Güncelleme:** `2026-10-07 00:47:17`
- **Geçen Süre:** `31.0 / 30 dakika`
- **Tamamlanan Tur:** `38`
- **Ortalama Tur Süresi:** `43.6 saniye`

## Token Muhasebesi (Tüm Turlar Dahil)
- **İstem (Prompt) Token:** `58,303`
- **Tamamlama (Completion) Token:** `37,786`
- **Toplam Token:** `96,089`

## Monotonik Verim Hunisi (Monotone Yield Funnel — Fully Reconciled)
- **1. Toplam Tur (Rounds Attempted):** `38`
- **2. Biçimsel Reddedilen (Format Rejected):** `0` (Format Rejection: `0.0%` - Hedef <= 10%)
- **3. Biçimsel Düzgün (Well-formed, 2-Pass, Leaks = 0):** `38`
- **4. CAS Oracle Doğrulaması:** `5`
- **5. Literatür Kaynaklı Eşleşme (Citations Verified):** `3`
- **6. İncelenip Onay Bekleyen (Unverified Survived Review):** `0`
- **7. Belirsiz Denemeler (Inconclusive / Review Rejected):** `35`
- **8. Yeni / Özgün Sav İddiası (Novel Promoted):** `0` *(Ders kitabı müfredatında beklenen: 0)*
- **Muhasebe Doğrulaması:** `38 = 0 + 38` ve `38 = 5 + 3 + 0 + 35 + 0`

## Bilgi Kataloğu Durumu (Normalize İlişkisel Şema)
- **Kayıtlı Kanonik İddia Sayısı (claims):** `69`
- **Toplam Deneme Sayısı (attempts):** `195`
- **Karantinaya Alınan Kaçaklar:** `35`
- **Telemetri Biçim Reddi Kayıtları:** `29`
- **Sav Statüsü (claim_status):** `{"FALSE_KNOWN": 3, "KNOWN_CONDITIONAL": 1, "KNOWN_THEOREM": 9, "OPEN": 56}`
- **Deneme Statüsü (attempt_status):** `{"INTERVAL_CERTIFIED": 2, "LITERATURE_CONSISTENT": 3, "ORACLE_VERIFIED": 1, "REVIEW_REJECTED": 114, "UNVERIFIED_SURVIVED_REVIEW": 75}`
- **Doğrulama Kapsamı (verification_scope):** `{"EXACT_ARITHMETIC": 1, "INTERVAL_CERTIFIED": 2, "LITERATURE_MATCH": 3, "NONE": 189}`

## Son Tamamlanan Turlar

| Tur | Konu | İspat Süresi | Karar | Kapsam | Token | Durum |
|:---:|:---|:---:|:---:|:---:|:---:|:---:|
| 29 | Backward Heat Flow Root Collision Obstruction | 21.4s | ❌ REFUTED | `NONE` | 2911 | `COMPLETED` |
| 30 | Mollifier Proportion Barrier on Re(s) = 1/2 | 28.9s | ❌ REFUTED | `NONE` | 3025 | `COMPLETED` |
| 31 | Griffin-Ono-Rolen-Zagier Jensen Polynomial Hyperbolicity | 29.0s | ✅ LITERATURE_CONSISTENT | `LITERATURE_MATCH` | 2613 | `COMPLETED` |
| 32 | Davenport-Heilbronn Counterexample & Arithmetic Euler Product Gate | 59.8s | ❌ REFUTED | `NONE` | 2821 | `COMPLETED` |
| 33 | Hardy Theorem: Infinitely Many Critical Line Zeros | 42.6s | ❌ REFUTED | `NONE` | 2843 | `COMPLETED` |
| 34 | Rodgers-Tao Lower Bound (Lambda >= 0) | 22.6s | ✅ LITERATURE_CONSISTENT | `LITERATURE_MATCH` | 2129 | `COMPLETED` |
| 35 | Montgomery Pair Correlation under RH | 37.1s | ❌ REFUTED | `NONE` | 2669 | `COMPLETED` |
| 36 | Polymath15 Certified Upper Bound on Lambda | 31.8s | ❌ REFUTED | `NONE` | 2706 | `COMPLETED` |
| 37 | Backward Heat Flow Root Collision Obstruction | 9.9s | ❌ REFUTED | `NONE` | 2893 | `COMPLETED` |
| 38 | Mollifier Proportion Barrier on Re(s) = 1/2 | 61.4s | ❌ REFUTED | `NONE` | 2851 | `COMPLETED` |

---
*Bu rapor `scripts/run_nemotron_soak.py` tarafından atomik olarak güncellenmektedir.*