"""
src/reinmann/utils/number_formatter.py — Tek kaynak sayı biçimlendirme (GLM audit F6.1).

NEDEN MERKEZİ?
  Raporlarda/telemetride aynı büyüklük bir yerde "0.06", başka yerde
  "6.02e-2", ötekinde "0.0600001" görünüyordu. Precision/rounding/scientific
  notation kararları artık TEK yerden gelir; raporlar arasında karşılaştırma
  güvenilir olur.

KURALLAR (belgelenmiş sözleşme):
  - float gösterimi: anlamlı basamak sayısıyla (default 3), gereksiz sıfırsız.
  - çok küçük/büyük değerler: bilimsel gösterim (>=1e6 veya <1e-4).
  - yüzde: 2 ondalık, "%" öneki YOK (çağıran ekler — birim karışıklığı olmasın).
  - deterministiktir: aynı girdi hep aynı çıktı (locale/THOUSANDS ayrımı yok).
"""
from __future__ import annotations

import math

__all__ = [
    "fmt_float",
    "fmt_sci",
    "fmt_pct",
    "fmt_tok_s",
    "fmt_duration",
    "fmt_int",
]


def fmt_float(value: float, sig: int = 3) -> str:
    """Anlamlı basamaklı float gösterimi; uçlarda bilimsel nota.

    fmt_float(0.0621400)      -> "0.0621"
    fmt_float(3.97e-20)       -> "3.97e-20"
    fmt_float(1234567.0)      -> "1.23e+06"
    """
    x = float(value)
    if math.isnan(x):
        return "nan"
    if math.isinf(x):
        return "inf" if x > 0 else "-inf"
    if x == 0.0:
        return "0"
    ax = abs(x)
    if ax >= 1e6 or ax < 1e-4:
        return fmt_sci(x, sig)
    return f"{x:.{sig}g}"


def fmt_sci(value: float, sig: int = 3) -> str:
    """Sabit anlamlı basamaklı bilimsel gösterim (mantis basamak = sig-1)."""
    x = float(value)
    if x == 0.0:
        return "0"
    return f"{x:.{max(sig - 1, 0)}e}"


def fmt_pct(fraction: float, digits: int = 2) -> str:
    """Kesir → yüzde gösterimi. fmt_pct(0.6308) -> "63.08" (% işareti çağranda)."""
    return f"{float(fraction) * 100.0:.{digits}f}"


def fmt_tok_s(tok_s: float) -> str:
    """Üretim hızı: 2 ondalık (ölçüm raporlarıyla uyumlu)."""
    return f"{float(tok_s):.2f}"


def fmt_duration(seconds: float) -> str:
    """Süre: <60s → "12.3s"; aksi halde "2dk 5s" / "1sa 2dk 5s" (deterministik)."""
    s = float(seconds)
    if s < 60.0:
        return f"{s:.1f}s"
    m, sec = divmod(int(round(s)), 60)
    if m < 60:
        return f"{m}dk {sec}s"
    h, m = divmod(m, 60)
    return f"{h}sa {m}dk {sec}s"


def fmt_int(value: int) -> str:
    """Tam sayı: binlik ayracısız düz gösterim (rapor ayrıştırıcı dostu)."""
    return str(int(value))
