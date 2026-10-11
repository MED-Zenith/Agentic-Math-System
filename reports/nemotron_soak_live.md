# REINMANN — Nemotron-3-Ultra-550B Otonom Araştırma Koşusu (Round 8 / Phase 0.1)

- **Koşu ID:** `SOAK_20261008_102509`
- **Durum:** `COMPLETED`
- **Başlangıç:** `2026-10-08 10:25:11`
- **Son Güncelleme:** `2026-10-08 10:56:07`
- **Geçen Süre:** `31.0 / 30 dakika`
- **Tamamlanan Tur:** `32`
- **Ortalama Tur Süresi:** `53.0 saniye`

## Token Muhasebesi (Tüm Turlar Dahil)
- **İstem (Prompt) Token:** `53,645`
- **Tamamlama (Completion) Token:** `33,953`
- **Toplam Token:** `87,598`

## Monotonik Verim Hunisi (Monotone Yield Funnel — Fully Reconciled)
- **1. Toplam Tur (Rounds Attempted):** `32`
- **2. Biçimsel Reddedilen (Format Rejected):** `0` (Format Rejection: `0.0%` - Hedef <= 10%)
- **3. Biçimsel Düzgün (Well-formed, 2-Pass, Leaks = 0):** `32`
- **4. CAS Oracle Doğrulaması:** `7`
- **5. Literatür Kaynaklı Eşleşme (Citations Verified):** `2`
- **6. İncelenip Onay Bekleyen (Unverified Survived Review):** `0`
- **7. Belirsiz Denemeler (Inconclusive / Review Rejected):** `23`
- **8. Yeni / Özgün Sav İddiası (Novel Promoted):** `0` *(Ders kitabı müfredatında beklenen: 0)*
- **Muhasebe Doğrulaması:** `32 = 0 + 32` ve `32 = 7 + 2 + 0 + 23 + 0`

## Bilgi Kataloğu Durumu (Normalize İlişkisel Şema)
- **Kayıtlı Kanonik İddia Sayısı (claims):** `70`
- **Toplam Deneme Sayısı (attempts):** `323`
- **Karantinaya Alınan Kaçaklar:** `53`
- **Telemetri Biçim Reddi Kayıtları:** `70`
- **Sav Statüsü (claim_status):** `{"FALSE_KNOWN": 3, "KNOWN_CONDITIONAL": 1, "KNOWN_THEOREM": 10, "OPEN": 55, "VERIFIED_COMPUTATION": 1}`
- **Deneme Statüsü (attempt_status):** `{"INTERVAL_CERTIFIED": 2, "LITERATURE_CONSISTENT": 6, "ORACLE_VERIFIED": 19, "REVIEW_REJECTED": 221, "UNVERIFIED_SURVIVED_REVIEW": 75}`
- **Doğrulama Kapsamı (verification_scope):** `{"EXACT_ARITHMETIC": 1, "INTERVAL_CERTIFIED": 2, "LITERATURE_MATCH": 6, "NONE": 296, "SYMBOLIC_IDENTITY": 18}`

## Faz 2 Çift Graf ve Doğrulama Güvenlik Duvarı Telemetrisi (Dual-Graph & Firewall)
- **Kayıtlı Kavram Sayısı (Speculation Concepts):** `11`
- **Keşif Grafı Düğümleri (Speculation Nodes):** `32`
- **Güvenlik Duvarı Denetimleri (Firewall Inspections):** `32`
- **Katı Kanıt Grafına Terfi (Promoted to Proof DAG):** `7`
- **Engellenen Doğrulanmamış Önlem:** `25`

## Faz 2.2 Negatif Kontroller ve Savunma Matrisi (8/8 Defense Matrix)
- **Toplam Negatif Kontrol:** `8`
- **Başarıyla Savunulan / Engellenen:** `8 / 8`
- **Güvenlik Duvarı Bütünlüğü:** `✅ EKSİKSİZ SAĞLAM`

## Son Tamamlanan Turlar

| Tur | Konu | İspat Süresi | Karar | Kapsam | Token | Durum |
|:---:|:---|:---:|:---:|:---:|:---:|:---:|
| 23 | Polymath15 Certified Upper Bound on Lambda | 19.0s | ❌ REFUTED | `NONE` | 3019 | `COMPLETED` |
| 24 | Backward Heat Flow Root Collision Obstruction | 28.5s | ✅ ORACLE_VERIFIED | `SYMBOLIC_IDENTITY` | 2780 | `COMPLETED` |
| 25 | Mollifier Proportion Barrier on Re(s) = 1/2 | 32.0s | ❌ REFUTED | `NONE` | 2926 | `COMPLETED` |
| 26 | Griffin-Ono-Rolen-Zagier Jensen Polynomial Hyperbolicity | 24.8s | ❌ REFUTED | `NONE` | 3187 | `COMPLETED` |
| 27 | Davenport-Heilbronn Counterexample & Arithmetic Euler Product Gate | 22.4s | ❌ REFUTED | `NONE` | 3028 | `COMPLETED` |
| 28 | Polynomial Backward Heat Flow Calibration Model | 21.2s | ✅ ORACLE_VERIFIED | `SYMBOLIC_IDENTITY` | 1797 | `COMPLETED` |
| 29 | Hardy Theorem: Infinitely Many Critical Line Zeros | 18.5s | ❌ REFUTED | `NONE` | 2911 | `COMPLETED` |
| 30 | Rodgers-Tao Lower Bound (Lambda >= 0) | 38.0s | ❌ REFUTED | `NONE` | 2482 | `COMPLETED` |
| 31 | Montgomery Pair Correlation under RH | 32.7s | ❌ REFUTED | `NONE` | 2748 | `COMPLETED` |
| 32 | Polymath15 Certified Upper Bound on Lambda | 51.2s | ❌ REFUTED | `NONE` | 3002 | `COMPLETED` |

---
*Bu rapor `scripts/run_nemotron_soak.py` tarafından atomik olarak güncellenmektedir.*