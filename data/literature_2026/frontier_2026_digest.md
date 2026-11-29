# 2026 Frontier Literature Digest (arXiv Source Extraction)

Bu belge, doğrudan arXiv üzerinden indirilen 2026 tarihli LaTeX kaynak paketlerinden (`data/literature_2026/`) çıkarılan kesin teorem ifadelerini, analitik yöntemleri ve Lean 4 formalizasyon bilgilerini içerir.

---

## 1. Anthropic / Claude — Kritik Hat Basit Sıfır Oranı (%67.25)
- **arXiv ID:** `arXiv:2608.13637`
- **Kaynak Dosya:** `data/literature_2026/2608_13637/paper-v5-draft18.tex`
- **Başlık:** *More than two thirds of the zeros of the Riemann zeta function are simple and on the critical line*
- **Yazarlar:** Levent Alpöge, Ralph Furman (Argüman ve ispat Anthropic'in Claude modeli tarafından otonom olarak keşfedilmiş, Jarred Sumner araştırmayı yönlendirmiş, Eric Easley Lean 4 formalizasyonunu (`v4.33.0-rc2`, mathlib `51e6992efd06`) koordine etmiştir).
- **Ana Teorem (Theorem A & Theorem B):**
  1. Gösterge penceresi $\psi_0 = \mathbf{1}_{[-1/2, 1/2]}$ ile koşulsuz (RH varsayımı olmadan):
     $$N_0^s(T, 2T) \ge \left(\frac{2}{3} - o(1)\right) N(T, 2T), \qquad N_d(T, 2T) \ge \left(\frac{5}{6} - o(1)\right) N(T, 2T)$$
  2. Montgomery–Taylor penceresi $\psi_{\mathrm{MT}}(s) = \cos(\sqrt{2}s)\mathbf{1}_{[-1/2, 1/2]}(s)$ ile:
     $$c_{\mathrm{MT}}^{-1} := \frac{1}{2} + \frac{1}{\sqrt{2}}\cot\left(\frac{1}{\sqrt{2}}\right) \approx 1.327495\ldots$$
     $$N_0^s(T, 2T) \ge (2 - c_{\mathrm{MT}}^{-1} - o(1)) N(T, 2T) = (0.672504\ldots - o(1)) N(T, 2T)$$
     $$N_d(T, 2T) \ge \frac{1}{2}(3 - c_{\mathrm{MT}}^{-1} - o(1)) N(T, 2T) = (0.836252\ldots - o(1)) N(T, 2T)$$
- **Kilit Matematiksel Mekanizma (Weil Hermityen Formu + Rank-Trace Eşitsizliği):**
  - Klasik mollifier (Levinson-Conrey $\theta < 1/2$) veya sıfır yoğunluğu tahminleri **kullanılmaz**.
  - Weil açık formülü, $[T, 2T]$ aralığında eşit aralıklı Gabor test ailesi üzerinde $d \times d$ reel simetrik $\widetilde{G} = P + Q$ matrisine sıkıştırılır.
  - Kritik hat dışı sıfır çiftleri $\{\rho, 1 - \bar{\rho}\}$ Sylvester eylemsizlik yasası gereği $(1, 1)$ imzalı bloklar üretir ($\npl(Q) \le p$).
  - Hermityen $P_1 \succeq 0$ ve $\npl(Q') \le b$ için **Rank–Trace Eşitsizliği (Lemma L)**:
    $$\mathrm{rank}\,P_1 \ge 2\mathrm{tr}\,P_1 + 4\mathrm{tr}\,Q' - 4b - \|P_1 + Q'\|_{\mathrm{HS}}^2$$
  - Zincir eşitsizliği:
    $$N_0^s + o(N) \ge \mathrm{rank}\,P_1 \ge 4\mathrm{tr}\,\widetilde{G} - 2N - \|\widetilde{G}\|_{\mathrm{HS}}^2 = (2 - R(\psi) - o(1))N$$
- **Yöntemin Sınırı (Section 1.4 - What the results are not):**
  - Bu yöntem $o(N)$ sayıda kritik hat dışı sıfıra karşı duyarsızdır ve RH'nin yanlış olduğu Davenport–Heilbronn ile Epstein zeta fonksiyonları için de geçerlidir. Dolayısıyla tek başına $\Lambda = 0$ (tam RH) kanıtı yerine geçmez, ancak koşulsuz çift korelasyon ve basit sıfır yoğunluğunda en keskin alt sınırı verir.

---

## 2. OpenAI & Baiying Liu — Quasi-Riemann Hipotezi Sıfırsız Yarı-Düzlem ($\mathrm{Re}(s) > 0.874957$)
- **arXiv ID:** `arXiv:2610.12234` (OpenAI `math` QRH 30 Eylül 2026 çalışmasının optimizasyonu)
- **Kaynak Dosya:** `data/literature_2026/2610_12234/combine_v2-2.tex`
- **Başlık:** *Improved zero-free half-planes for the quasi-Riemann hypothesis*
- **Yazar:** Baiying Liu (Purdue University, 10 Ekim 2026; Lean formalizasyonu mevcuttur).
- **Ana Sonuç:**
  - OpenAI'ın kübik-teta (cubic-theta) argümanı $\mathbb{Q}(\sqrt{-3})$ üzerindeki sonlu mertebeli Hecke $L$-fonksiyonları ve Dirichlet $L$-fonksiyonları (Riemann $\zeta(s)$ dahil) için $b = 1/8, \ell = 1/6$ parametreleriyle tekdüze $\mathrm{Re}(s) > 7/8 = 0.875$ sıfırsız yarı-düzlemini kurmuştur.
  - Parametre uzayının $(b, \ell, \kappa)$ tam optimizasyonu ile sınır şu değere indirilmiştir:
    $$B_{\mathrm{new}} = \frac{18\xi_{\mathrm{new}} + 7}{18\xi_{\mathrm{new}} + 9} = 0.874957019420098946\ldots < \frac{7}{8}$$
    Burada $\xi_{\mathrm{new}} \in (0.38858, 0.38859)$, şu kübik denklemin tek reel köküdür:
    $$1188\xi^3 - 2160\xi^2 + 171\xi + 190 = 0$$
    Kapalı formda:
    $$\xi_{\mathrm{new}} = \frac{20}{33} + \frac{\sqrt{1391}}{33}\cos\left(\frac{1}{3}\arccos\frac{28470}{1391^{3/2}} - \frac{2\pi}{3}\right)$$

---

## 3. Frei, Sofos, Widmer — Quasi-RH'nin Sayı Cisimleri ve Sınıf Gruplarına Uygulamaları
- **arXiv ID:** `arXiv:2610.18491`
- **Kaynak Dosya:** `data/literature_2026/2610_18491/main.tex`
- **Başlık:** *Some applications of the quasi-Riemann hypothesis to class groups and small generators of number fields*
- **Yazarlar:** Christopher Frei, Efthymios Sofos, Martin Widmer (14 Ekim 2026).
- **Ana Sonuç:** OpenAI ve Cureton–Thorner'ın quasi-RH sıfırsız yarı-düzlem sonuçlarını kullanarak sınıf gruplarındaki $\ell$-burulma (torsion) üzerindeki Ellenberg–Venkatesh sınırlarını koşulsuz hale getirir.
