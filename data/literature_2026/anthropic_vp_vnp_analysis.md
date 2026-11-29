# Teknik Analiz Dosyası: `VP ≠ VNP over every field` (Anthropic, Kasım 2026)

> [!WARNING]
> **Epistemik Durum (`INV-01`):** Bu çalışma bir yapay zekâ modeli (Claude, Anthropic) tarafından üretilmiş ve Lean 4.33.1 ile resmileştirilmiştir; yazarın kendisinin açıkça belirttiği üzere **henüz hiçbir insan matematikçi tarafından doğrulanmamıştır**. Reinmann bilgi tabanında tüm kayıtlar `UNVERIFIED_INTAKE_NOTE` ve `is_sufficient_for_p_neq_np = False` statüsündedir. Ayrıca sonuç **cebirî devreler** içindir; **Boolean `P vs NP` problemini çözmez** (bkz. Bölüm 2.5 ve §5 aşağıda).

---

## 1. Kaynak, Araç Zinciri ve Resmî Doğrulama Kapsamı

- **Yerel Dizin:** [anthropic_vp_vnp](file:///c:/Users/cagla/OneDrive/Belgeler/GitHub/Reinmann/data/literature_2026/anthropic_vp_vnp/README.md) (`paper.pdf` = 70 sayfa, 324 `.lean` dosyası)
- **Upstream Kaynak:** `https://github.com/anthropics/formal-math/tree/main/vp-vnp`
- **Lean Sürümü & Mathlib:** `leanprover/lean4:v4.33.1` ([lean-toolchain](file:///c:/Users/cagla/OneDrive/Belgeler/GitHub/Reinmann/data/literature_2026/anthropic_vp_vnp/lean-toolchain)), `mathlib4` commit `0df444a360eaa60ab8c11dca51a86af692955474` ([lake-manifest.json](file:///c:/Users/cagla/OneDrive/Belgeler/GitHub/Reinmann/data/literature_2026/anthropic_vp_vnp/lake-manifest.json))
- **Ana Arayüz ve Kanıt Dosyaları:**
  - [Statement.lean](file:///c:/Users/cagla/OneDrive/Belgeler/GitHub/Reinmann/data/literature_2026/anthropic_vp_vnp/Statement.lean): Yalnızca `Mathlib` import eder; `Computes`, `perm`, `hc`, `Beyond`, `MainTheorem`, `Approximates`, `MainTheoremApprox`, `VP`, `VPBar`, `VNP`, `Separation`, `SeparationClosure` tanımlarını verir.
  - [Solution.lean](file:///c:/Users/cagla/OneDrive/Belgeler/GitHub/Reinmann/data/literature_2026/anthropic_vp_vnp/Solution.lean): `mainTheorem`, `mainTheoremApprox`, `separation`, `separationClosure`, `permanent_over_real` teoremlerini `Paper.*` üzerinden kanıtlar.
  - [Challenge.lean](file:///c:/Users/cagla/OneDrive/Belgeler/GitHub/Reinmann/data/literature_2026/anthropic_vp_vnp/Challenge.lean): `Comparator` ve bağımsız `nanoda` çekirdeği doğrulaması için `sorry` içeren imza dosyası (`sorry` yalnızca buradadır).
  - [PrintAxioms.lean](file:///c:/Users/cagla/OneDrive/Belgeler/GitHub/Reinmann/data/literature_2026/anthropic_vp_vnp/scripts/PrintAxioms.lean): Standart dışı aksiyom ve `native_decide` kullanılmadığını, yalnızca `{propext, Classical.choice, Quot.sound}` aksiyomlarına dayanıldığını kontrol eder.
- **Kâğıt vs. Lean Farkları (Kritik Denetim Notları, s. 17 & Ek Q s. 66–70):**
  1. **Yalnızca Lean'de Tamamlanan 4 Program/Makine İspatı:** `Proposition I.1` (`prop_universal`), `Theorem H.2(d),(e)` (`thm_tree`), `Theorem J.3` (`thm_onecut`) ve `Proposition N.4` (`prop_approx_acc`) PDF'te yalnızca algoritmik taslak/maliyet hesabı olarak açıklanır; bu makinelerin birebir doğru çalıştığı **yalnızca Lean kodunda** kanıtlanmıştır. Dolayısıyla *Daralan (Contracting) dal ve ana sonuçlar* bu noktalarda doğrudan Lean çekirdeğine yaslanır.
  2. **Lean'de Olmayan Numaralı İfade:** `Remark N.6` (yaklaşık devre alt sınırının GCT çerçevesinde polinom boyutlu determinant yörünge kapanışlarına uygulanması) PDF'te vardır ama Lean'de resmileştirilmemiştir.
  3. **Sınır $m_0$'ın Efektif Olmaması:** Ana teoremlerdeki $m_0$ eşiği **yapıcı değildir**; çünkü `Theorem D.2` (`thm_alt`) kompaktlık ve Zorn önsavı kullanır ve $\mu$ ile $s$ sabitlerini veya alanın hangi dala düştüğünü efektif olarak vermez.

---

## 2. Ana Sonuçlar

| Teorem / Tanım | Paper | Lean (`Statement` / `Paper`) | İfade ve Asimptotik Sınır |
|:---|:---|:---|:---|
| **Ana Teorem (Tam Devre)** | Thm. 1.1 / M.3 | `MainTheorem` / `thm_allfields` | Mutlak $c > 0$ ve her karakteristik $p$ ($0$ veya asal) için $\exists m_0$: $m \ge m_0$ olmak üzere her $\mathrm{char}(\mathbb{k}) = p$ cisminde $\mathrm{HC}_m$ devresi (ve $p \neq 2$ ise $\mathrm{PERM}_m$ devresi) $> m^{c(\log_2 m)^{1/3}} = 2^{c(\log_2 m)^{4/3}}$ kapı gerektirir. |
| **$\mathrm{VP} \subsetneq \mathrm{VNP}$** | Cor. 1.2 / M.4 | `Separation` / `cor_allclasses` | Her cisim $\mathbb{k}$ üzerinde $\mathrm{VP} \subsetneq \mathrm{VNP}$. ($\mathrm{char} = 2$ dâhil, çünkü $\mathrm{HC}_m$ her cisimde VNP-tamdır.) |
| **Sınır / Yaklaşık Devreler** | Def. 1.3, Thm. 1.4 / N.5 | `Approximates`, `MainTheoremApprox`, `VPBar` / `thm_approx` | $\mathbb{k}((\varepsilon))$ üzerinde $f + \varepsilon g$ ($g \in \mathbb{k}[[\varepsilon]][x]$) hesaplayan devreler için de aynı $> m^{c(\log_2 m)^{1/3}}$ alt sınırı geçerlidir; dolayısıyla her cisimde $\mathrm{VNP} \not\subseteq \overline{\mathrm{VP}}$. |
| **GCT Determinant Sonucu** | Remark N.6 | *Resmileştirilmedi* | $\mathrm{char}(\mathbb{k}) \neq 2$ iken $\mathrm{PERM}_m$, $m^{c(\log_2 m)^{1/3}}$ boyutlu afin matrislerin determinantlarıyla yakınsanamaz (Mulmuley–Sohoni [MS01] yörünge-kapanışı varsayımının yaklaşık/kuazipolinom biçimi; temsil kuramı kullanmadan). |

---

## 3. Kanıt Mimarisi (Tablo 1 & Tablo 3 Haritası)

Kanıt üç büyük katmandan oluşur: **Ortak Geometri (Ek A–D)** $\to$ **Düz veya Daralan Dikotomi** $\to$ **Düz Dal (Ek E)** / **Daralan Dal (Ek F–K)** $\to$ **Tüm Cisimler & Sınır Devreleri (Ek L–N)**.

```
[Ek A-C: Tensörler, Spektral Noktalar φ, Çapraz Teller (Meixner+Frobenius), Ultrafiltre Fan → CAT(0) Fiyat Uzayı]
                                              │
                                              ▼
               [Ek D: Theorem D.2 (thm_alt) — Mat_μ(F₂) üzerinde Dikotomi]
                      ┌───────────────────────┴───────────────────────┐
                      ▼                                               ▼
       [Ek E: Düz Dal (Flat Case)]                    [Ek F-K: Daralan Dal (Contracting Case)]
  Tüm sonlu R^d altkümeleri fiyat ⇒              D(μ) ≤ s D(1) (s² < μ) ⇒
  • f_{k,ℓ} tam-ağ polinomu (≥2k²/9 kesim teli)  • F: U_h(F₂) CAT(0) Poincaré (thm_poincare)
  • Dengeli ayrıştırma (lem_balanced)            • G: Strassen ikiliği → Yeniden yönlendirme yasaları (thm_laws)
  • Kök-merkez yönlendirme (lem_hubs)            • H: SL_h(F₂[s]/(s^{n+1})) kulesi → Ağaç ağları (thm_tree)
  • Küp yüzey-merkezi + lem_few/prop_cube        • I-J: Evrensel teyp otomatı + hesap kesme (thm_cut)
  ⇒ log L = Ω((log m)^{4/3})                     • K: Düşük-derece hızlandırıcı (lem_lowdeg) + sonlu cisim E'de
                                                     dolaylı köşegenleştirme (V = 1 + V, thm_noacc)
                                                 ⇒ log L = Ω((log m)² / log log m)
                      └───────────────────────┬───────────────────────┘
                                              ▼
        [Ek L-N: Tüm Cisimler (Nullstellensatz + HC_m XOR) & Laurent Yaklaşımı (k((ε)))]
```

### Eklerin ve `Paper/*.lean` Modüllerinin Eşleşmesi

| Ek | İçerik & Kilit Teoremler (Tablo 3) | İlgili `Paper/*.lean` Modülleri |
|:---|:---|:---|
| **Ek A** | Spektral noktalar (`def_spectral`), üs psödometriği $d_\varphi \in [0,1]$ (`lem_exponents`), iki merkez yönlendirme (`lem_hubs`), Zorn önsavı ile üst fonksiyonel altı varlık (`prop_gauge`), Strassen ikiliği (`thm_duality`), rastgele nokta genişletmesi (`prop_extend`, `prop_random`). | `Tensors.lean`, `Gauges.lean`, `Prices.lean`, `Extension.lean` |
| **Ek B** | Frobenius sembolleri ($\ln P(E) \le \kappa\sqrt{E}$, `lem_count`), Meixner ortogonal polinomlarıyla kurulan $\mathbf{M} \in \mathbb{Z}[X]$ determinantı üzerinden iki çapraz tel özdeşliği (`prop_identity`) ve çapraz tel eşitsizliği (`prop_crossing`, `eq_Q`). | `Identity.lean`, `Crossing.lean` |
| **Ek C** | İki yapraklı $\mathbb{Z}^2$ fanı ve Mathlib `hyperfilter` serbest ultrafiltresi üzerinden ortalama semirnorm $N$ (`lem_means` paralelkenar yasası) $\to$ **Bruhat–Tits CN eşitsizliği** $|zm|^2 \le \frac{1}{2}|zx|^2 + \frac{1}{2}|zv|^2 - D^2$ (`thm_cn`) ve tam **CAT(0) fiyat uzayına** gömme (`prop_space`). | `Fan.lean`, `Means.lean`, `Curvature.lean`, `Toolkit.lean` |
| **Ek D** | $\mathrm{Mat}_\mu(\mathbb{F}_2)$ üzerinde dikotomi (`def_cases`, `thm_alt`): Daralan hipotez sağlanmazsa tıkızlıkla $D(r)^2 = r$ elde edilir ve CAT(0) düz-dikdörtgen teoremi (`lem_toolkit_f`) $[0,1]^\mu$ katı Öklid küpünü fiyat uzayına gömer. | `Alternative.lean` |
| **Ek E** | **Düz Dal:** Bit-toplamlarının $\mathrm{PERM}_M$'e ($M \ge 3|I|$, $2 \neq 0$, `prop_grid`, `cor_clauses`) ve $f_{k,\ell}$ tam-ağ polinomuna indirgenmesi (`lem_fkl_perm`). Hyafil/VSBR tarzı dengeli ayrıştırma (`lem_balanced`), küp yüzey merkezleri + orta-nokta dışbükeyliği (`lem_few`, `lem_convex`, `prop_cube`) $\to$ $k = r^2, \ell = 100r$ seçimiyle $> 2^{(\log m)^{4/3}/1600^2}$ (`thm_flat_rate`). **Engel aşımı:** Matris düzleştirme rankları (`EGOW18`, `GMOW19`) yerine Zorn ile elde edilen gayri-yapıcı spektral noktalar kullanılır. | `Grids.lean`, `Flat.lean`, `Convex.lean`, `Rate.lean` |
| **Ek F** | **Daralan Dal (1) — CAT(0) Poincaré:** $\mathrm{Mat}_\mu(\mathbb{F}_2)$ daralması $U_h(\mathbb{F}_2)$ üzerinde alt-karesel uzunluk büyümesi $\vartheta_n^2 n = o(n^2)$ verir (`lem_growth`, `lem_words`, `lem_first`); çakışan pencerelerin sabit nokta kümeleri nerdeyse dik açıyla kesişir (`lem_tele`, `lem_angle`), bu da $h$'den bağımsız üniform CAT(0) Poincaré sabiti $C_0$ verir (`thm_poincare`). | `Lengths.lean`, `Groups.lean` |
| **Ek G** | **Daralan Dal (2) — Yasalar:** Strassen ikiliği (`thm_duality`) Poincaré eşitsizliğini sonlu üreteçli $A \subset \mathbb{k}$ alt halkası üzerinde sonlu sayıda tam tensör-ağı **yeniden yönlendirme yasasına** (`def_law`, `thm_laws`) çevirir. | `Laws.lean` |
| **Ek H** | **Daralan Dal (3) — Kule & Ağaç Ağları:** Kaufman–Oppenheim tarzı $G_n = \mathrm{SL}_h(\mathbb{F}_2[s]/(s^{n+1}))$ yan-küme kulesi (`prop_tower`), her aşamada en hafif kenar tipini yasalarla yeniden yönlendirerek yükü $1/2$'ye indirir ve $M$ düğümlü ağı kesim yükü $M^{-\gamma}$ ile daralan sığ ağaç ağlarına açar (`thm_tree`). | `Tower.lean`, `Tree.lean` |
| **Ek I–J** | **Daralan Dal (4) — Hesap Kesme:** Ağırlıklı belirlenimci-olmayan ağaç programları evrensel bir **teyp otomatı** (`prop_universal`) ile simüle edilir; Hopcroft–Paul–Valiant bloklaması (`lem_runnet`) + ağır/hafif alt-ağaç kesimi $\tau$ adımlık $\tau$-yalın hesapları $\le \tau/v^{24}$ adımda $\le \tau v^2/v^H$ adet $v^H$-yalın kısa parçaya böler (`thm_onecut`, `thm_cut`). | `States.lean`, `Universal.lean`, `UniversalSteps.lean`, `Runnet.lean`, `Heavy.lean`, `HeavyProg.lean`, `Pieces.lean`, `Cuts.lean` |
| **Ek K** | **Daralan Dal (5) — Hızlandırıcı & Dolaylı Köşegenleştirme:** Küçük $\mathrm{PERM}_m$ devresi (`cor_clauses`) evrensel otomat polinomu $\Phi$'ye $O(v^a)$ kapılı devre verir. `lem_lowdeg` (en fazla $d$ yapraklı ayrıştırma ağaçlarını açıp sabitleri *tally* içinde sembolik isim olarak tutarak) $v$ ölçeğinde $v^H$ adımı $v^{H-16}$ adımda hesaplayan bir **hızlandırıcı** (`def_acc`, `lem_circuit`) üretir. Sabit isimlerini erteleme (`lem_postpone`) + `thm_cut` hızlandırıcıyı $v^\alpha$ büyük ölçeğine taşır (`prop_next`). $A[\xi]$ halkası maksimal ideale göre sonlu cisim $E$'ye indirgenince $\xi^{2^j}$ periyodik olur; kendine uygulanan program $V = 1 + V$ çelişkisini üretir (`thm_noacc`, `thm_contracting`: $> 2^{c(\log m)^2/\log\log m}$). **Engel aşımı:** Polinomların yalnızca düşük derecesi kullanılır; cebirsel doğal özellik kullanılmaz. | `Circuit.lean`, `CircuitPhi.lean`, `LowDeg.lean`, `LowDegChains.lean`, `Postpone.lean`, `Scales.lean`, `Next.lean`, `NoAcc.lean` |
| **Ek L–N** | Nullstellensatz ile keyfi karakteristik $p$ cisminden asal cismin cebirsel kapanışı $\mathbb{K}$'ya iniş (`lem_transfer`), $\mathrm{char}=2$ dâhil çalışması için $1/2$ gerektirmeyen yönlü XOR araçlarıyla $\mathrm{HC}_M$ indirgemesi (çarpan $40$, `prop_hc_grid`, `cor_clauses_hc`), Laurent serisi $\mathbb{k}((\varepsilon))$ kesimi (`lem_transfer_approx`), düz dal yaklaşık uyarlaması (`lem_few_approx`) ve $\varepsilon \mapsto \varepsilon^r$ + $\varepsilon^0$ katsayı çekimiyle yaklaşık hızlandırıcı iptali (`prop_approx_acc`, `thm_approx`). | `HcGrid.lean`, `Transfer.lean`, `Fields.lean`, `ApproxRound.lean`, `ApproxScales.lean`, `Approximate.lean` |
| **Ek O** | CAT(0) uzayların temel özelliklerinin (`Lemma C.4`: jeodezik tekliği, dörtgen/Reshetnyak karşılaştırması, barycenter, en yakın nokta izdüşümü, $L^2$ çarpım, düz dikdörtgen) CN eşitsizliğinden kısa kanıtları. | `Toolkit.lean` |

---

## 4. Neden `P vs NP`'yi Çözmüyor? (Bölüm 2.5 — Boolean İdeali Engeli)

1. **Formal Polinom vs. Doğruluk Tablosu (`{0,1}`):** $\mathbb{F}_2$ üzerindeki bir Boolean devresinin $\mathrm{HC}_m$'yi yalnızca $\{0,1\}$ girdilerinde doğru hesaplaması yeterlidir. Dolayısıyla devrenin formal polinomu şu ailedeki herhangi bir $g$ olabilir:
   $$g(x) = \mathrm{HC}_m(x) + \sum_i (x_i^2 - x_i)\,h_i(x) \quad \Longleftrightarrow \quad g \equiv \mathrm{HC}_m \pmod{I_{0,1}}, \quad I_{0,1} = \langle x_i^2 - x_i \rangle.$$
2. **`P`-Adımları vs. `C`-Adımları (Şekil 1 Ayrımı):**
   - **`P`-Adımları (`cor_clauses`, `cor_clauses_hc`):** Permütasyon/HC ikameleri $\{0,1\} \to \{0,1\}$ eşlemesini korur. Bu yüzden **determinant** başarısızlığını burada yaşar (determinant madde toplamlarını ifade edemez), ama Boolean devreler `P`-adımlarında kırılmaz.
   - **`C`-Adımları (`lem_balanced` ve `lem_lowdeg`):** Devrenin *içine* bakan bu iki adım, Boolean ideali $I_{0,1}$ yüzünden tamamen kırılır:
     - Örnek: $(x_{1,1}^2 - x_{1,1}) x_{2,1} \cdots x_{k,1} \in I_{0,1}$ tüm $\{0,1\}$ girdilerinde $0$ verir; fakat her blokta doğrusal (set-multilinear) bileşeni $-x_{1,1}x_{2,1}\cdots x_{k,1}$'dir. `lem_balanced` (Düz dal) bu bileşeni kullanır; $g$ üzerinde bu bileşen $\mathrm{HC}_m$'den keyfî ölçüde farklıdır.
     - Aynı şekilde `lem_lowdeg` (Daralan dal) formal düşük dereceli homojen parçayı açar; $(x_i^2 - x_i) h_i$ eklemesi düşük dereceli parçayı tamamen değiştirebilir.
3. **Belirlenimci-Olmayan Ağırlıklı Program Eksikliği:** Daralan dal, ağırlıklı belirlenimci-olmayan programları çürütür; genel bir Boolean devresinin bu tür bir programı kapı-kapı simülasyondan daha hızlı çalıştırdığına dair bilinen hiçbir mekanizma yoktur.

---

## 5. Reinmann Ajan Sistemine Yüklenen Kayıtlar ve Stratejik Sınırlar

Aşağıdaki 5 yapısal kayıt `src/reinmann/knowledge/default_corpus.py`, `data/p_vs_np_knowledge_base.json`, `data/literature_2026/p_vs_np_frontier_digest.md` ve `reports/frontier_v3_pvsnp/p_vs_np_kb.json` içine `UNVERIFIED_INTAKE_NOTE` + `is_sufficient_for_p_neq_np=False` kilidiyle işlenmiştir:

| `entry_id` | Kategori | Ajanlar İçin Aktardığı Mekanizma / Sınır |
|:---|:---|:---|
| `KB_ANTHROPIC_2026_VPVNP_ALL_FIELDS_MAIN` | `ALGEBRAIC_GCT` | Ana teoremler (`MainTheorem`, `MainTheoremApprox`, `Separation`, `SeparationClosure`), $> m^{c(\log_2 m)^{1/3}}$ sınırı, $\mathrm{char}=2$ $\mathrm{HC}_m$ kapsamı, insan denetimsizliği ve Lean-only 4 program kanıtı notu. |
| `KB_ANTHROPIC_2026_SPECTRAL_CAT0_DICHOTOMY` | `BARRIERS_AND_MAGNIFICATION` | Strassen spektral noktaları, Meixner/Frobenius çapraz-tel kimliği, Bruhat–Tits CN $\to$ CAT(0) fiyat uzayı ve $\mathrm{Mat}_\mu(\mathbb{F}_2)$ üzerindeki Düz vs. Daralan dikotomi şablonu. |
| `KB_ANTHROPIC_2026_FLAT_CASE_COMPLETE_NETWORK` | `CIRCUIT_LOWER_BOUNDS` | $f_{k,\ell}$ tam-ağ polinomu, $2k^2/9$ dengeli kesim yoğunluğu, Öklid küpü yüzey-merkezi yönlendirmesi + `lem_few`/`prop_cube`, ve `EGOW18`/`GMOW19` rank bariyerini aşma tekniği. |
| `KB_ANTHROPIC_2026_CONTRACTING_POINCARE_ACCELERATOR` | `META_COMPLEXITY_MCSP` | $U_h(\mathbb{F}_2)$ CAT(0) Poincaré $\to$ Strassen-ikil yasalar $\to$ $\mathrm{SL}_h$ kulesi $\to$ teyp otomatı kesme $\to$ `lem_lowdeg` sembolik hızlandırıcı & sonlu cisim $E$'de $V=1+V$ dolaylı köşegenleştirme. |
| `KB_ANTHROPIC_2026_BOOLEAN_IDEAL_OBSTRUCTION` | `BARRIERS_AND_MAGNIFICATION` | Bölüm 2.5 Boolean ideali $\langle x_i^2 - x_i \rangle$ engeli: neden $\mathrm{VP} \neq \mathrm{VNP}$ ($\mathbb{F}_2$) iken $\mathrm{P} \neq \mathrm{NP}$ çıkmaz, `lem_balanced`/`lem_lowdeg` nasıl bozulur ve Boolean ajanları için bölüm-halkası (quotient-invariant) gereksinimi. |

### Reinmann Ajanları İçin Pratik Sonuçlar
- **B2 Kapı Eleme / V3 Hedef Ağacı (`CIRCUIT_LOWER_BOUNDS`):** Doğrudan V3'teki `3.1n` kapı eleme lemmalarını değiştirmez; ancak spektral nokta / hub-yönlendirme fikirlerinin ancak $\langle x_i^2 - x_i \rangle$'e göre *bölüm-değişmez* fonksiyonel üretilirse Boolean devrelere taşınabileceğini gösterir (`NC-17..22` bariyer uyumu).
- **`META_COMPLEXITY_MCSP` & `ALGEBRAIC_GCT`:** `lem_lowdeg`'deki *sabit isimlerini geciktirme (`lem_postpone`) + çoklu ölçekte kesme (`thm_cut`)* kalıbı, Williams tarzı "algoritmik hızlanma $\Rightarrow$ dolaylı köşegenleştirme" fikrinin cebirsel bir karşılığıdır ve yeni hipotez sentezinde (`LOWER_WING` / `UPPER_WING`) doğrudan ilham kaynağı olarak erişilebilirdir.
