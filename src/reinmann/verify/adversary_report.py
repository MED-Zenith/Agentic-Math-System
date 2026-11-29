"""
src/reinmann/verify/adversary_report.py — Adversary denetim raporunun
DETERMINISTIK ayristiricisi.

NEDEN AYRI BIR KATMAN (HARD_DBN 20261015_122527 bulgusu)
    R:ADVERSARY (nemotron-550b) istenen raporu eksiksiz uretti:
        [AUDIT_STATUS]: GAP_FOUND
        [FLAW_MECHANISM]: ...
        [MISSING_DEFINITION]: ...
        [REQUIRED_LEMMA]: ...
        [CIRCULARITY_CHECK]: NONE ...
        [CONCLUSION]: \\boxed{GAP_FOUND}
    Buna ragmen iz dosyasinda "Status: PARSE_ERROR" yaziyordu; cunku
    cagri katmani JSON parse etmeye calisiyor ve basarisiz oluyordu.

    DENETIM RAPORU JSON DEGILDIR. Onu JSON'a zorlamak, icerigi dogru
    ureten bir denetimi teknik bir hataya ceviriyordu. Bu modul raporu
    ETIKETLERI üzerinden ayristirir ve alanlarin TAMAMI geldiyse
    parse_status = "OK" dondurur. JSON denemesi yalnizca IKINCI
    yoldur (rapor JSON'a zorlanmis bir istemde gelirse).

SOZLESME
    parse_adversary_report(text) -> AdversaryReport
      .parse_status : "OK" | "PARSE_ERROR" | "EMPTY"
      .fields       : etiket -> deger (tam metin, kirpilmamis)
      .missing      : bulunamayan etiketlerin listesi
      .audit_status : "GAP_FOUND" | "NO_GAP" | ""
      .boxed        : \\boxed{...} icinden cikarilan sonuc
      .gap_found    : audit_status/boxed GAP_FOUND tasiyorsa True

    KURALLAR (ihlal edilmez)
      - Eksik etiket varsa parse_status ASLA "OK" degildir.
      - Alan degerleri asla ozetlenmez/kisaltilmaz; ham metin saklanir.
      - \\boxed{} sonucu audit_status ile CELISIRSE INCONCLUSIVE sayilir
        (raporun kendi icinde catismasi bir bulgudur, sessizce secilmez).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

__all__ = [
    "AUDIT_FIELDS",
    "AdversaryReport",
    "parse_adversary_report",
]

# Zorunlu etiketler — sistem istemi bunlari birebir ister.
AUDIT_FIELDS: tuple[str, ...] = (
    "AUDIT_STATUS",
    "FLAW_MECHANISM",
    "MISSING_DEFINITION",
    "REQUIRED_LEMMA",
    "CIRCULARITY_CHECK",
    "CONCLUSION",
)

# "[ETIKET]:" veya "[ETIKET]: deger" — satir basinda olmak ZORUNLU DEGIL
# (model etiketi cumle ortasinda da yazabiliyor). Deger, kendi etiketinden
# sonraki ETIKETE kadar uzanir.
_LABEL_RE = re.compile(r"\[([A-Z][A-Z_0-9]{2,})\]\s*:\s*", re.M)
_BOXED_RE = re.compile(r"\\boxed\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}")


@dataclass
class AdversaryReport:
    """Etiket tabanli, deterministik denetim raporu ayristirma sonucu."""

    parse_status: str = "PARSE_ERROR"
    fields: dict[str, str] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    audit_status: str = ""
    boxed: str = ""
    gap_found: bool = False
    conflict: bool = False
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.parse_status == "OK"

    def __getitem__(self, key: str) -> str:
        return self.fields[key]


def _extract_boxed(text: str) -> str:
    matches = _BOXED_RE.findall(text or "")
    return matches[-1].strip() if matches else ""


def parse_adversary_report(text: str) -> AdversaryReport:
    """Denetim raporunu etiketlerinden ayristirir (JSON gerekmez).

    Parametreler
        text : Adversary'nin dondurdugu HAM metin (ic dusunme dahil olabilir)

    Donus
        AdversaryReport — parse_status "OK" ise tum zorunlu alanlar bulundu
        demektir ve eksiksiz metin `.fields` icinde korunur.
    """
    if not text or not text.strip():
        return AdversaryReport(parse_status="EMPTY", error="bos cikti")

    # Etiket konumlari: deger, kendi etiketinden sonraki ETIKETE kadar uzanir.
    marks = list(_LABEL_RE.finditer(text))
    fields: dict[str, str] = {}
    for i, m in enumerate(marks):
        name = m.group(1)
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        value = text[m.end():end].strip()
        if name in fields:
            # Tekrar eden etiket: ilkini koru, sonrakini degerine ekle ki
            # hicbir metin KAYBOLMASIN.
            fields[name] = (fields[name] + "\n" + value).strip()
        else:
            fields[name] = value

    missing = [f for f in AUDIT_FIELDS if not fields.get(f, "").strip()]
    boxed = _extract_boxed(fields.get("CONCLUSION", "") or text)

    raw_status = (fields.get("AUDIT_STATUS", "") or "").upper()
    audit_status = ""
    if "GAP_FOUND" in raw_status:
        audit_status = "GAP_FOUND"
    elif "NO_GAP" in raw_status:
        audit_status = "NO_GAP"

    boxed_norm = boxed.replace("\\", "").strip().upper()
    boxed_status = ""
    if "GAP_FOUND" in boxed_norm:
        boxed_status = "GAP_FOUND"
    elif "NO_GAP" in boxed_norm:
        boxed_status = "NO_GAP"

    conflict = bool(boxed_status and audit_status and boxed_status != audit_status)
    gap_found = (audit_status == "GAP_FOUND") or (boxed_status == "GAP_FOUND")

    if missing:
        return AdversaryReport(
            parse_status="PARSE_ERROR",
            fields=fields,
            missing=missing,
            audit_status=audit_status,
            boxed=boxed,
            gap_found=gap_found,
            conflict=conflict,
            error=f"eksik etiket: {', '.join(missing)}",
        )

    return AdversaryReport(
        parse_status="OK",
        fields=fields,
        missing=[],
        audit_status=audit_status,
        boxed=boxed,
        gap_found=gap_found,
        conflict=conflict,
        error=None,
    )