"""
response.py — model ham ciktisini guvenilir bicime cevirir.

BU KATMAN NE YAPAR
    Model metin uretir. Metin su kirleticileri tasirabilir:
      - <think>...</think> akil yurutme blogu
      - ```json ... ``` sarmalama
      - yarim/kesik cikti (token butcesi dolduysa)
      - JSON'a benzeyen ama olmayan metin
    Bu modul bunlari sirayla ayiklar, JSON parse eder ve sonucu
    ETIKETLI dondurur. Sessizce toparlama YAPMAZ.

NEDEN AYRI KATMAN
    spec/llm_contract.json bunu uygular. Roller bu modulu cagirir; model
    ciktisini dogrudan okumaz. Boylece (a) cikti temizleme kurali tek yerde
    durur, (b) her rol ayni kurallari uygular, (c) model degisse bile
    ayristirma mantigi degismez.

BAGIMLILIK: yalnizca stdlib.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

__all__ = [
    "ParseStatus", "Extracted", "extract", "strip_think", "strip_fence",
    "split_think", "merge_reasoning",
]


class ParseStatus(str, Enum):
    """Ciktinin hali. Her durum AYRI sayilir; hepsi gecerli yollardir."""

    OK = "OK"                              # temiz JSON
    OK_AFTER_CLEAN = "OK_AFTER_CLEAN"      # kirletici soyuldu, sonra temiz
    TRUNCATED = "TRUNCATED"                # token butcesi doldu -> KIRPIK (model hatasi degil)
    SCHEMA_INVALID = "SCHEMA_INVALID"      # parse oldu ama sema tutmadi
    PARSE_ERROR = "PARSE_ERROR"            # JSON degil
    EMPTY = "EMPTY"                        # hicbir sey uretilmedi
    REFUSED = "REFUSED"                    # model reddetti


# --- kirletici kalipleri -----------------------------------------------------
_THINK_FULL = re.compile(r"<think>.*?</think>", re.S | re.I)
_THINK_INNER = re.compile(r"<think>(.*?)</think>", re.S | re.I)
_THINK_OPEN = re.compile(r"<think>", re.I)
_FENCE = re.compile(r"```(?:json|JSON)\s*(.*?)\s*```", re.S)
_WHOLE_FENCE = re.compile(r"^\s*```([A-Za-z0-9_-]*)[ \t]*\n(.*?)\n?[ \t]*```\s*$", re.S)


def split_think(text: str) -> tuple[str, str, bool]:
    """<think> bloklarini AYIRIR ve düşünmeyi KAYBETMEZ.

    Doner: (thinking, govde, etiket_var_mi)

    NEDEN AYRI BIR FONKSIYON
      Deep-thinking modelleri (z-ai/glm-5.3 vb.) ic dusunmeyi son cevaptan
      AYRI bir alanda dondurur (bkz. merge_reasoning). Önceden bu metin
      ya tamamen atiliyordu (20 dakikalik dusunme cop oluyordu) ya da
      govdeye yapistirilip JSON ayristirmasini bozuyordu. Artik dusunme
      AYRI ALANDA korunur ve govdeden KIRPILIR.

    IKI DURUM VAR:
      1. Tam etiket cifti  -> aradaki her sey thinking'e toplanir
      2. Kapanmamis etiket -> son etiketten sonrasi hem thinking hem govde

    DIZI DISI BIR KORUMA: govde tarafi tam eski strip_think ile aynidir.
    """
    if not text:
        return "", text or "", False

    inner = _THINK_INNER.findall(text)
    if inner:
        body = _THINK_FULL.sub("", text)
        return "\n\n".join(part.strip() for part in inner if part.strip()), body, True

    if _THINK_OPEN.search(text):
        # Kapanmamis etiket: son etiketten sonrasi (kirpilmis cikti)
        i = text.rfind("<think>")
        body = text[i:]
        # etiketten sonraki ilk satiri atla
        j = body.find(">")
        body = body[j + 1:] if j >= 0 else ""
        body = body.lstrip()
        return body, body, True

    return "", text, False


def merge_reasoning(content: str, reasoning: str) -> str:
    """API'nin AYRI dondurdugu ic dusunme + sonucu TEK ham metinde birlestirir.

    Gerekce (HARD_DBN 2026-10-15): NVIDIA NIM ve OpenAI-uyumlu sunucular
    derin-dusunen modellerde yaniti iki alanda boler:
        choices[0].message.reasoning_content (veya .reasoning) -> IC DUNSEME
        choices[0].message.content                           -> SON CEVAP
    Saglayici yalnizca `content` okudugu icin 1378 sn'lik gercek dusunme
    TAMAMEN COPE gidiyordu. Bu birlestirme kanit zincirini (thinking) ve
    nihai metni (content) TEK ham dizide tasir; ayristirma katmani ikisini
    yeniden ayirir (bkz. split_think).

    KURALLAR
      - reasoning bos ise girdi DEGISTIRILMEZ.
      - content bos ise yalnizca dusunme dondurulur.
      - content zaten <think> iceriyorsa ve reasoning ICINDE ZATEN VARSA
        ekleme YAPILMAZ (ayni metin iki kez yazilmaz).
      - content zaten <think> iceriyorsa ama reasoning AYRI bir metinse
        ONUNCA ayri bir blok olarak yazilir. Gerekce: model bazen yanitini
        <think>...</think> icinde, bazen de reasoning_content alaninda
        getirir; ikisinden birini DUSURMEK ic dusunmeyi COPE atmak demektir
        (HARD_DBN 20261015'te olan da buydu).
    """
    c = (content or "").strip()
    r = (reasoning or "").strip()
    if not r:
        return c
    if not c:
        return f"<think>\n{r}\n</think>"
    if _THINK_OPEN.search(c):
        return c if r in c else f"<think>\n{r}\n</think>\n\n{c}"
    return f"<think>\n{r}\n</think>\n\n{c}"


def strip_think(text: str) -> tuple[str, bool]:
    """<think> blogunu soyer.

    Doner: (govde, etiket_var_mi)

    IKI DURUM VAR:
      1. Tam etiket cifti  -> aradaki her sey atilir
      2. Kapanmamis etiket -> son etiketten SONRASI alinir

    Neden 2. durum oluyor: model token butcesi bitmeden etiketi kapatmamis
    olabilir. Bu durumda cikti zaten TRUNCATED sayilmali; burada yine de
    en saglam bolum geri dondurulur.

    DIZI DISI BIR KORUMA: JSON'nun icinde geçen bir <think> dizgesi
    (orn. bir ipucu metninde) yanlis soyulmez — cift tirnak icindeyse korunur.

    NOT: dusunme metnini KAYBETMEK isteyenler split_think() kullanmalidir;
    bu fonksiyon geri uyum icin govdeyi dondurur.
    """
    _, body, had_think = split_think(text)
    return body, had_think


def strip_fence(text: str) -> tuple[str, bool]:
    """```json ... ``` sarmalini soyer; duz metin icindeki ```python ... ``` bloklarina dokunmaz."""
    m = _FENCE.search(text)
    if m:
        return m.group(1), True
    m_whole = _WHOLE_FENCE.match(text)
    if m_whole:
        lang = (m_whole.group(1) or "").strip().lower()
        if lang not in ("python", "py"):
            return m_whole.group(2), True
    return text, False


# --- JSON icinde yorum/tiral: LLM'in cok yaygin kirleticisi ---------------
# OLCULDU: model, JSON nesnesinin ICINE `// aciklama` satirrlari yaziyor.
# JSON'da yorum yoktur; bu, modelin kendi egitim verisinden (kaynak kodla
# egitilmis veri) gelen bir aliskanlik. Bu bir MODEL HATASI degil, bir
# SOZLESME UYUMSUZLUGUDUR: ayristirici bunu temizler, model degil.
#
# SINIR: ACIKLAYAN bu kirleticiler KALDIRILIR. SEMA DEGILDIR — hicbir
# deger uydurulmaz, hicbir alan isgara edilmez. Sema denetimi ayrica
# calisir; temizlik gecse bile sema tutmazsa cikti REDDEDILIR.
_LINE_COMMENT = re.compile(r"(?<![:\"'])//[^\n\r]*")
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_TRAILING_COMMA = re.compile(r",(\s*[}\]])")


class ParseFailure:
    """json.loads yerine gecen, hatayi tasiyan degil-nesne."""

    def __init__(self, reason: str):
        self.reason = reason


def parse_lenient(text: str):
    """Once katı JSON dener. Basarisizsa ACIKLAYAN katmanlar temizler ve
    tekrar dener. Hala basarisizsa ParseFailure doner.

    TEMIZLENENLER (yalnizca bunlar):
      1. // satir yorumlari  (tirnak disinda)
      2. /* blok yorumlari
      3. sondaki virguller     ,}
    UYGULANMAZ:
      - tirnak icindeki her sey (sola kacan slash dahil)
      - eksik alan / yanlis tip (bu sema katmaninin isi; RET edilir)
    """
    try:
        return json.loads(text)
    except json.JSONDecodeError as first:
        cleaned = _BLOCK_COMMENT.sub("", text)
        cleaned = _strip_line_comments(cleaned)
        cleaned = _TRAILING_COMMA.sub(r"\1", cleaned)
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as second:
            # Hangisi daha aciklayici?
            reason = second.msg if second.pos and cleaned != text else first.msg
            return ParseFailure(f"{reason} (pos {first.pos})")


def _strip_line_comments(text: str) -> str:
    """// satirini siler ama TIRNAK ICINDEKI //'a dokunmaz.

    Gerekce: string degerlerinde '://' (URL) siklikla gecer. Kirpma
    karakter duzeltmesiyle degil, tirnak takibiyle yapilir.
    """
    out = []
    i, n = 0, len(text)
    in_str = False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        out.append(ch)
        i += 1
    return "".join(out)


# --- asil cikarma ------------------------------------------------------------
@dataclass
class Extracted:
    """Cikarma sonucu. Alanlar bos olabilir; durum her zaman doludur."""

    status: ParseStatus
    data: Any | None = None
    raw: str = ""
    cleaned: str = ""
    error: str | None = None
    notes: list[str] = field(default_factory=list)
    # Ic dusunme (<think>...</think>) KORUNUR. Onceki surumde tamamen
    # atiliyordu; derin-dusunen modellerde (glm-5.3) bu, uretimin en
    # degerli kismi. DUNUSME + SONUC AYRI AYRI ERISILEBILIR olmali.
    thinking: str = ""

    # Saglayicinin bildirdigi bitis nedeni ('stop' | 'length' | ...).
    # 'length' = token butcesi doldu -> cikti KIRPILMIS olabilir; iz dosyasinda
    # "kisitmadan aktarildi" diyen bir bolum bunu ayirt edemiyorsa yaniltir.
    finish_reason: str | None = None

    @property
    def ok(self) -> bool:
        return self.status in (ParseStatus.OK, ParseStatus.OK_AFTER_CLEAN)

    @property
    def content(self) -> str:
        """Nihai (dusunmesiz) cikti metni.

        `cleaned` govdeyi (think + fence soyulmus) tutar. DUNUSME AYRI
        BIRILDIYSA govdeye DUSMEK YOKTUR: ham metne dusen bir `content`,
        dusunmeyi tekrar icine katmis olur (bu, canli kosuda Part 1
        ciktisinin `<think>` etiketiyle baslamasiyla belirlendi).
        Dusunme hicbir zaman ayrilmadiysa hicbir temizleme yapilmamis
        olabilir; o durumda ham metne dusulur.

        Kacak tarayicisi YALNIZCA bu alana bakabilir — `thinking` ASLA
        taranmaz.
        """
        if self.thinking:
            return self.cleaned or ""
        return self.cleaned or self.raw

    @property
    def has_thinking(self) -> bool:
        return bool(self.thinking.strip())

    @property
    def needs_retry(self) -> bool:
        """Yeniden istenmeli mi? TRUNCATED ve SCHEMA_INVALID dahil."""
        return self.status in (
            ParseStatus.TRUNCATED,
            ParseStatus.SCHEMA_INVALID,
            ParseStatus.PARSE_ERROR,
            ParseStatus.EMPTY,
        )

    def summary(self) -> str:
        n = ", ".join(self.notes) if self.notes else "-"
        return f"{self.status.value:<16} {n}"


def extract(raw: str, schema: dict | None = None,
            done_reason: str | None = None) -> Extracted:
    """Ham model ciktisini uygulanabilir nesneye cevirir.

    Parametreler
        raw         : modelin dondurdugu ham metin
        schema      : dogrulanacak sema (schema.py bicimi). None ise atlanir.
        done_reason : saglayicinin bildirdigi bitis nedeni ('length' = butce doldu)

    Donus
        Extracted  — status + data + error + notes

        `thinking` alaninda ic dusunme KORUNUR; `content` ozelligi ise
        dusunmesiz nihai metni verir. Serbest matematik (duz metin) uretimi
        icin status PARSE_ERROR olabilir — bu bir HATA DEGILDIR: `content`
        doludur ve tam metin korunur (bkz. ReasoningContent spec).
    """
    notes: list[str] = []
    if not raw or not raw.strip():
        return Extracted(ParseStatus.EMPTY, raw=raw or "",
                         finish_reason=done_reason,
                         error="bos cikti", notes=["EMPTY"])

    thinking, body, had_think = split_think(raw)
    if had_think:
        notes.append("think ayrildi (korundu)")

    body, had_fence = strip_fence(body)
    if had_fence:
        notes.append("fence soyuldu")

    # JSON nesnesi ara
    start = body.find("{")
    if start < 0:
        return Extracted(ParseStatus.PARSE_ERROR, raw=raw, cleaned=body,
                         thinking=thinking, finish_reason=done_reason,
                         error="JSON nesnesi bulunamadi",
                         notes=notes + ["obje yok"])

    depth = 0
    end = -1
    in_str = False
    esc = False
    for i in range(start, len(body)):
        ch = body[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i
                break

    if end < 0:
        # Kapanis parantezi yok -> kirpilmis olabilir
        truncated = done_reason == "length" or len(body) >= 4000
        return Extracted(
            ParseStatus.TRUNCATED if truncated else ParseStatus.PARSE_ERROR,
            raw=raw, cleaned=body, thinking=thinking,
            finish_reason=done_reason,
            error="acik kalan { (kapanis yok)",
            notes=notes + (["butce doldu"] if truncated else ["kapanis eksik"]))

    json_text = body[start:end + 1]
    data = parse_lenient(json_text)
    if isinstance(data, ParseFailure):
        return Extracted(ParseStatus.PARSE_ERROR, raw=raw, cleaned=body,
                         thinking=thinking, finish_reason=done_reason,
                         error=f"JSON parse: {data.reason}", notes=notes)

    status = ParseStatus.OK_AFTER_CLEAN if (had_think or had_fence) else ParseStatus.OK

    if schema:
        from .schema import SchemaWarning, validate  # gec import: dongusel bagimlilik yok
        warns = SchemaWarning()
        errors = validate(data, schema, warn=warns)
        if warns:
            notes.extend(f"sema uyarisi: {w}" for w in warns)
        if errors:
            return Extracted(ParseStatus.SCHEMA_INVALID, data=data, raw=raw,
                             cleaned=body, thinking=thinking,
                             finish_reason=done_reason,
                             error="; ".join(errors[:4]),
                             notes=notes + ["sema tutmadi"])

    return Extracted(status, data=data, raw=raw, cleaned=body,
                     thinking=thinking, finish_reason=done_reason, notes=notes)
