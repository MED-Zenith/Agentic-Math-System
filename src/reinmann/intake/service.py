"""
src/reinmann/intake/service.py — Inbox dosya inceleme + bulten yayinlama.

BU MODULUN TEK SARTI
--------------------
Hicbir cikti, hicbir satir "dogrulandi" demez. Inceleme bir DOGRULAMA
islemi degildir; yalnizca bir KAYIT islemidir. Bu yuzden uretilen her
sozlukte zorunlu olarak:

    epistemic_status      = "UNVERIFIED_INTAKE_NOTE"
    requires_oracle_check = True

bulunur. Gercek dogrulama tek yoldur: Lean4 cekirdegi veya sertifikal
CAS/Arb oracle'i (verify/certificate.py -> PROMOTABLE_SCOPES). Boylece
modul, var olan cekirdek dosyalarina (core/, graph/, verify/, catalog/,
llm/registry.py) DOKUNMAZ; onlari yalnizca SALT-OKUNUR kaynak olarak
kullanir ve hicbirini import etmez.

SADECE STANDART KUTUPHANE: pathlib, json, hashlib, shutil, sqlite3,
datetime (+ tip ipuclari icin typing).

AKIS
----
    inbox/pending/*.md|txt|tex|lean|json
        -> scan_pending_files()      alfabetik, deterministik
        -> inspect_file()            sha256 + ozet, processed/'e tasir
                                     (bos/okunamayan -> quarantine/')
        -> publish_bulletin()        processed/*.report.json + raporlar +
                                     (varsa) SQLite sayimlari -> Markdown/JSON
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

# ---------------------------------------------------------------------------
# SABITLER (kopalanamaz — tek kaynak burasi)
# ---------------------------------------------------------------------------

#: Incelenecek dosya uzantilari. Diger her sey yok sayilir.
ALLOWED_SUFFIXES: tuple[str, ...] = (".md", ".txt", ".tex", ".lean", ".json")

#: INV-01: bu modulun uretebilecegi TEK epistemik etiket.
EPISTEMIC_STATUS = "UNVERIFIED_INTAKE_NOTE"

#: Klasor duzeni.
PENDING = "pending"
PROCESSED = "processed"
QUARANTINE = "quarantine"

#: Rapor oneki. publish_bulletin() yalnizca bunlari toplar.
REPORT_SUFFIX = ".report.json"

#: Her raporun ve her bultenin tasidigi sabit uyari. Markdown ciktisinda
#: dosyanin icerigiyle birlikte basilir; boylece bulteni okuyan kisi ozetin
#: bir DOGRULAMA DEGIL, bir KAYIT oldugunu gormezden gelemez.
DISCLAIMER = (
    "Bu bulten YENI IDDIA URETMEZ ve hicbir iddiayi DOGRULAMAZ. "
    "Buradaki tum intake notlari UNVERIFIED_INTAKE_NOTE durumundadir; "
    "matematiksel dogrulama yalnizca Lean4 cekirdegi veya sertifikal "
    "CAS/Arb oracle'i ile mumkundur."
)

#: R:REPORTER kurali — bulten yalnizca VAROLAN kayitlari yeniden yazar.
REPORTER_RULE = "R:REPORTER: salt-okunur; hicbir yeni iddia uretilmez."

#: Deterministik ozette aranan anahtar kelimeler ( satir basinda biri ).
_THEOREM_KEYWORDS = (
    "theorem", "lemma", "proposition", "corollary", "claim",
    "conjecture", "axiom", "definition", "proof", "remark", "example",
)


# ---------------------------------------------------------------------------
# YARDIMCILAR
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    """Zaman damgasi (UTC, ISO-8601). Deterministik testler bunu kullanmaz."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ensure_layout(inbox_dir: Path) -> None:
    """pending / processed / quarantine klasorlerini garanti eder."""
    for name in (PENDING, PROCESSED, QUARANTINE):
        (inbox_dir / name).mkdir(parents=True, exist_ok=True)


def _unique_report_path(processed_dir: Path, stem: str, digest: str) -> Path:
    """Ayni adi tasiyan iki dosya birbirinin raporunu EZMEZ.

    `foo.md` ve `foo.txt` ikisi de `foo.report.json` uretmek ister; ikinci
    gelen `foo.<sha8>.report.json` adini alir. publish_bulletin her ikisini
    de `*.report.json` globuyla toplar.
    """
    candidate = processed_dir / f"{stem}{REPORT_SUFFIX}"
    if not candidate.exists():
        return candidate
    try:
        existing = json.loads(candidate.read_text(encoding="utf-8"))
        if existing.get("sha256") == digest:
            return candidate  # ayni icerik -> yeniden yazmak zararsiz
    except (OSError, ValueError):
        pass
    return processed_dir / f"{stem}.{digest[:8]}{REPORT_SUFFIX}"


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _move_into(source: Path, target_dir: Path) -> Path:
    """Dosyayi hedef klasore TASIR (kopya birakmaz), yolunu dondurur."""
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / source.name
    if target.exists():
        target.unlink()  # ayni adli eski dosyayi ezme; onu at
    shutil.move(str(source), str(target))
    return target


def _is_theorem_line(line: str) -> bool:
    """Satir bir theorem/lemma/... bildirimi mi?

    "Theorem: foo" / "lemma bar" / "(**Proposition** baz)" hepsi eslesir:
    ilk token noktalama ve vurgu isaretlerinden arindirilir.
    """
    stripped = line.strip()
    if not stripped:
        return False
    first = stripped.split()[0].strip("*_`([{").rstrip(":,.;").lower()
    return first in _THEOREM_KEYWORDS


def _deterministic_summary(text: str) -> tuple[str, list[str], list[str]]:
    """Cevrimdisi ozet: basliklar + theorem/lemma satirlari + ilk 500 karakter.

    LLM YOK. Ayni girdi -> ayni ozet (replay testleri icin onemli).
    Doner: (ozet_metni, basliklar, theorem_satirlari)
    """
    lines = text.splitlines()

    headings = [
        ln.strip() for ln in lines
        if ln.strip().startswith("#")
    ]
    theorem_lines = [
        ln.strip() for ln in lines
        if _is_theorem_line(ln)
    ]

    parts: list[str] = []
    if headings:
        parts.append("Basliklar: " + " | ".join(headings[:8]))
    else:
        parts.append("Baslik yok.")

    if theorem_lines:
        parts.append(
            "Formel satir sayisi: " + str(len(theorem_lines))
            + " — ilk: " + theorem_lines[0][:160]
        )
    else:
        parts.append("theorem/lemma/proposition satiri bulunamadi.")

    parts.append("Ilk 500 karakter: " + text[:500].replace("\n", " ").strip())

    return "\n".join(parts), headings, theorem_lines


def _llm_summary(text: str, llm_fn: Callable[[str], Any]) -> str | None:
    """llm_fn'i dener; BASARISIZ/çEVRIMDIŞI ise None doner (fail-open).

    LLM ozeti ASLA dogrulama sayilmaz; cagiran taraf yine de
    requires_oracle_check=True yazar.
    """
    try:
        out = llm_fn(text)
    except Exception:  # noqa: BLE001 — saglayici cokertken dosya kaybolmaz
        return None
    if out is None:
        return None
    text_out = out if isinstance(out, str) else str(out)
    text_out = text_out.strip()
    return text_out or None


# ---------------------------------------------------------------------------
# 1) scan_pending_files
# ---------------------------------------------------------------------------

def scan_pending_files(inbox_dir: Path) -> list[Path]:
    """inbox/pending altindaki incelenebilir dosyalari alfabetik dondurur.

    Kurallar:
      - yalnizca ALLOWED_SUFFIXES (.md .txt .tex .lean .json)
      - .gitkeep ve nokta ile baslayanler haric
      - alfabetik sirali (deterministik)
      - pending yoksa bos liste (hata degil)
    """
    inbox_dir = Path(inbox_dir)
    pending_dir = inbox_dir / PENDING
    if not pending_dir.is_dir():
        return []

    out: list[Path] = []
    for entry in pending_dir.iterdir():
        if not entry.is_file():
            continue
        name = entry.name
        if name == ".gitkeep" or name.startswith("."):
            continue
        if entry.suffix.lower() not in ALLOWED_SUFFIXES:
            continue
        out.append(entry)

    return sorted(out, key=lambda p: p.name)


# ---------------------------------------------------------------------------
# 2) inspect_file
# ---------------------------------------------------------------------------

def inspect_file(
    file_path: Path,
    inbox_dir: Path,
    llm_fn: Callable[[str], Any] | None = None,
) -> dict:
    """Tek bir dosyayi inceler, ozetler, arsivler ve rapor yazar.

    Adimlar:
      1. baytları oku, sha256 hesapla (artifact_hash)
      2. UTF-8 coz; BOS veya COZULEMIYORSA -> quarantine/'e tasi
      3. ozet: llm_fn(text) verilmişse ve CALISIRSA onu kullan,
         aksi halde deterministik ozet
      4. dosyayi processed/'e tasi
      5. processed/{stem}.report.json yaz

    DONUŞ SÖZLÜĞÜ (INV-01): her durumda epistemic_status ve
    requires_oracle_check tasir. "VERIFIED"/"PROVEN" YAZILMAZ.
    """
    file_path = Path(file_path)
    inbox_dir = Path(inbox_dir)
    _ensure_layout(inbox_dir)

    # --- 1) bayt + hash -----------------------------------------------------
    try:
        raw = file_path.read_bytes()
    except OSError as exc:
        # Dosya okunamadi (izin/kilit/yarim dosya) -> karantina.
        raw = b""
        digest = hashlib.sha256(b"").hexdigest()
        return _quarantine(file_path, inbox_dir, digest,
                           reason=f"okunamadi: {exc}")

    digest = _sha256_bytes(raw)

    # --- 2) UTF-8 coz + bosluk kontrolu -----------------------------------
    try:
        text = raw.decode("utf-8")
        # Windows/editor tarafindan eklenmis BOM (U+FEFF) icerik sayilmaz.
        if text.startswith("\ufeff"):
            text = text.lstrip("\ufeff")
    except UnicodeDecodeError as exc:
        return _quarantine(file_path, inbox_dir, digest,
                           reason=f"UTF-8 cozulemedi: {exc}")

    if not text.strip():
        return _quarantine(file_path, inbox_dir, digest,
                           reason="dosya bos")

    # --- 3) ozet -----------------------------------------------------------
    summary: str | None = None
    summary_mode = "deterministic"
    if llm_fn is not None:
        summary = _llm_summary(text, llm_fn)
        if summary is not None:
            summary_mode = "llm"

    det_summary, headings, theorem_lines = _deterministic_summary(text)
    if summary is None:
        summary = det_summary

    # --- 4) arsivle --------------------------------------------------------
    processed_path = _move_into(file_path, inbox_dir / PROCESSED)

    # --- 5) rapor ----------------------------------------------------------
    report: dict[str, Any] = {
        "status": "INSPECTED",
        "file": processed_path.name,
        "original_name": file_path.name,
        "sha256": digest,
        "artifact_hash": digest,
        "bytes": len(raw),
        "char_count": len(text),
        "extension": file_path.suffix.lower(),
        "summary_mode": summary_mode,
        "summary": summary,
        "deterministic_summary": det_summary,
        "headings": headings[:20],
        "theorem_line_count": len(theorem_lines),
        "theorem_lines": theorem_lines[:10],
        "stored_at": str(processed_path),
        "inspected_at": _now_iso(),
        "disclaimer": DISCLAIMER,
        # --- INV-01: zorunlu epistemik alanlar ---------------------------
        "epistemic_status": EPISTEMIC_STATUS,
        "requires_oracle_check": True,
    }

    processed_dir = inbox_dir / PROCESSED
    report_path = _unique_report_path(processed_dir, processed_path.stem, digest)
    report["report_path"] = str(report_path)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return report


def _quarantine(file_path: Path, inbox_dir: Path, digest: str, reason: str) -> dict:
    """Bos/okunamayan dosyayi quarantine/'e tasi ve kalici rapor yaz.

    Rapor processed/'e yazilir (inspect_file ile ayni sozlesme): boylece
    publish_bulletin'in `processed/*.report.json` globu karantinayi da
    yakalar ve bultende gorunur.
    """
    target = None
    try:
        target = _move_into(file_path, inbox_dir / QUARANTINE)
    except OSError:
        # Tasa zaten yerinde degilse de cikti bicimi bozulmaz.
        target = inbox_dir / QUARANTINE / file_path.name

    report = {
        "status": "QUARANTINED",
        "file": file_path.name,
        "sha256": digest,
        "artifact_hash": digest,
        "reason": reason,
        "quarantined_to": str(target),
        "quarantined_at": _now_iso(),
        "disclaimer": DISCLAIMER,
        # --- INV-01: karantina da bir DOGRULAMA degil --------------------
        "epistemic_status": EPISTEMIC_STATUS,
        "requires_oracle_check": True,
    }

    try:
        processed_dir = inbox_dir / PROCESSED
        processed_dir.mkdir(parents=True, exist_ok=True)
        report_path = _unique_report_path(processed_dir, file_path.stem, digest)
        report["report_path"] = str(report_path)
        report_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        # Rapor yazilamazsa sonuc sozlugu yine de gecerli ve tamdir.
        pass

    return report


# ---------------------------------------------------------------------------
# 3) publish_bulletin
# ---------------------------------------------------------------------------

def _read_soak_reports(reports_dir: Path) -> dict:
    """reports_dir altindaki *_soak_report.json dosyalarini SALT-OKUNUR ozetler.

    "Son tur" = en guncel LAST_UPDATED'a sahip kosu. ORACLE_VERIFIED sayisi
    catalog_stats.attempts_by_status'tan okunur (yoksa attempts_by_status).
    """
    reports_dir = Path(reports_dir)
    summary: dict[str, Any] = {
        "source_glob": "*_soak_report.json",
        "runs_found": 0,
        "latest_run_id": None,
        "latest_status": None,
        "last_round": None,
        "oracle_verified": 0,
        "runs": [],
    }
    if not reports_dir.is_dir():
        return summary

    files = sorted(reports_dir.glob("*_soak_report.json"))
    latest: dict | None = None
    latest_key = ""

    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue

        catalog = data.get("catalog_stats") or {}
        by_status = catalog.get("attempts_by_status")
        if not isinstance(by_status, dict):
            by_status = data.get("attempts_by_status")
        oracle = 0
        if isinstance(by_status, dict):
            try:
                oracle = int(by_status.get("ORACLE_VERIFIED", 0))
            except (TypeError, ValueError):
                oracle = 0

        try:
            rounds = int(data.get("completed_rounds", 0))
        except (TypeError, ValueError):
            rounds = 0

        summary["runs_found"] += 1
        summary["oracle_verified"] += oracle
        summary["runs"].append({
            "file": f.name,
            "run_id": data.get("run_id"),
            "status": data.get("status"),
            "completed_rounds": rounds,
            "oracle_verified": oracle,
        })

        key = str(data.get("last_updated") or data.get("start_time") or f.name)
        if key > latest_key:
            latest_key = key
            latest = {
                "file": f.name,
                "run_id": data.get("run_id"),
                "status": data.get("status"),
                "completed_rounds": rounds,
                "oracle_verified": oracle,
                "last_updated": data.get("last_updated"),
                "model_identifier": data.get("model_identifier"),
            }

    if latest:
        summary["latest_run_id"] = latest.get("run_id")
        summary["latest_status"] = latest.get("status")
        summary["last_round"] = latest.get("completed_rounds")
        summary["latest"] = latest

    return summary


def _count_db(db_path: Path) -> dict:
    """SQLite'tan SALT-OKUNUR sayim (claims / attempts).

    mode=ro ile acilir: hicbir sey YAZILMAZ, dosya kilitlenmez.
    Tablo yoksa veya dosya okunamazsa sessizce bos sayim doner —
    bulten uretilmeye devam eder.
    """
    counts: dict[str, Any] = {
        "db_path": str(db_path),
        "connected": False,
        "claims_total": None,
        "attempts_total": None,
    }
    db_path = Path(db_path)
    if not db_path.is_file():
        return counts

    try:
        uri = db_path.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    except sqlite3.Error:
        return counts

    try:
        conn.execute("PRAGMA query_only = ON")
        present = {
            row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        counts["connected"] = True
        for table in ("claims", "attempts"):
            if table in present:
                try:
                    counts[f"{table}_total"] = int(
                        conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                    )
                except sqlite3.Error:
                    counts[f"{table}_total"] = None
        return counts
    except sqlite3.Error:
        return counts
    finally:
        conn.close()


def _read_intake_reports(processed_dir: Path) -> tuple[list[dict], list[dict]]:
    """processed/*.report.json dosyalarini (incelenen, karantineli) ayirir."""
    good: list[dict] = []
    bad: list[dict] = []
    if not processed_dir.is_dir():
        return good, bad

    for f in sorted(processed_dir.glob(f"*{REPORT_SUFFIX}")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        data["_report_file"] = f.name
        (bad if data.get("status") == "QUARANTINED" else good).append(data)
    return good, bad


def _render_markdown(payload: dict) -> str:
    """Bulten govdesini uretir. Markdown uydurmaz — mevcut kayitlari yazar."""
    gen = payload["generated_at"][:10]
    intake = payload["intake"]
    soak = payload["soak"]
    db = payload["catalog_db"]
    q = payload["quarantine"]

    L: list[str] = []
    L.append(f"# REINMANN BULTEN — {gen}")
    L.append("")
    L.append(f"> **{DISCLAIMER}**")
    L.append("")
    L.append(f"*{REPORTER_RULE}*")
    L.append("")
    L.append("---")
    L.append("")

    # --- 1) Inceleme notlari ------------------------------------------------
    L.append("## 1) Gelen kutusu incelemesi (intake)")
    L.append("")
    if not intake["reports"]:
        L.append("_Bu kosuda incelenmis dosya yok._")
    else:
        L.append(f"- Incelenen dosya: **{intake['inspected']}**")
        L.append(f"- Karantinaya alinan: **{intake['quarantined']}**")
        L.append("")
        L.append("| Dosya | sha256 (ilk 12) | Ozet modu | Durum |")
        L.append("| --- | --- | --- | --- |")
        for r in intake["reports"]:
            sha = str(r.get("sha256", ""))[:12]
            L.append(
                f"| `{r.get('file')}` | `{sha}` | {r.get('summary_mode')} "
                f"| {r.get('epistemic_status')} |"
            )
        L.append("")
        L.append("### Notlar")
        L.append("")
        for r in intake["reports"]:
            L.append(f"#### `{r.get('file')}`")
            L.append("")
            L.append(f"- sha256: `{r.get('sha256')}`")
            L.append(f"- bayt: {r.get('bytes')} / karakter: {r.get('char_count')}")
            L.append(f"- baslik sayisi: {len(r.get('headings') or [])}")
            L.append(f"- formel satir: {r.get('theorem_line_count')}")
            L.append(f"- epistemik durum: **{r.get('epistemic_status')}** "
                     f"(oracle kontrolu gerekli: "
                     f"{r.get('requires_oracle_check')})")
            L.append("")
            L.append("> " + str(r.get("summary", "")).replace("\n", "\n> "))
            L.append("")

    # --- 2) Karantina -------------------------------------------------------
    L.append("## 2) Karantina")
    L.append("")
    if not q:
        L.append("_Karantinaya alinan dosya yok._")
    else:
        L.append("| Dosya | sha256 (ilk 12) | Sebep |")
        L.append("| --- | --- | --- |")
        for r in q:
            sha = str(r.get("sha256", ""))[:12]
            L.append(f"| `{r.get('file')}` | `{sha}` | {r.get('reason')} |")
    L.append("")

    # --- 3) Soak (salt-okunur) ---------------------------------------------
    L.append("## 3) Soak kosulari (salt-okunur)")
    L.append("")
    if soak["runs_found"] == 0:
        L.append("_`*_soak_report.json` bulunamadi._")
    else:
        L.append(f"- Bulunan kosu sayisi: **{soak['runs_found']}**")
        L.append(f"- Son kosu: `{soak.get('latest_run_id')}` "
                 f"(durum: {soak.get('latest_status')})")
        L.append(f"- Son tur: **{soak.get('last_round')}**")
        L.append(f"- Toplam ORACLE_VERIFIED: **{soak.get('oracle_verified')}**")
        L.append("")
        L.append("| Kosu | Durum | Tur | ORACLE_VERIFIED |")
        L.append("| --- | --- | --- | --- |")
        for r in soak["runs"]:
            L.append(f"| `{r.get('run_id')}` | {r.get('status')} | "
                     f"{r.get('completed_rounds')} | {r.get('oracle_verified')} |")
    L.append("")

    # --- 4) Katalog (salt-okunur) ------------------------------------------
    L.append("## 4) Bilgi katalogu (salt-okunur)")
    L.append("")
    if not db["connected"]:
        L.append("_Katalog veritabani okunamadi veya verilmedi._")
    else:
        L.append(f"- `claims` kayit: **{db['claims_total']}**")
        L.append(f"- `attempts` kayit: **{db['attempts_total']}**")
        L.append(f"- kaynak: `{db['db_path']}`")
    L.append("")

    # --- 5) Kapanis ---------------------------------------------------------
    L.append("---")
    L.append("")
    L.append(f"_Uretim: `scripts/run_inbox_bulletin.py` — {payload['generated_at']}_")
    L.append("")
    return "\n".join(L)


def publish_bulletin(
    inbox_dir: Path,
    reports_dir: Path,
    bulletins_dir: Path,
    db_path: Path | None = None,
) -> Path:
    """Intake raporlarini + mevcut soak/katalog verisini bultene cevirir.

    Yazar:
      a) bulletins_dir / f"bulletin_{YYYY-MM-DD}.md"   (arsiv — dondurulen)
      b) reports_dir  / "REINMANN_LIVE_BULLETIN.md"    (canli kopya)
      c) reports_dir  / "bulletin_feed.json"           (makine-okunur akis)

    Doner: (a) yazilan Markdown dosyasinin Path'i.
    """
    inbox_dir = Path(inbox_dir)
    reports_dir = Path(reports_dir)
    bulletins_dir = Path(bulletins_dir)

    _ensure_layout(inbox_dir)
    reports_dir.mkdir(parents=True, exist_ok=True)
    bulletins_dir.mkdir(parents=True, exist_ok=True)

    inspected, quarantined = _read_intake_reports(inbox_dir / PROCESSED)
    soak = _read_soak_reports(reports_dir)
    db = _count_db(Path(db_path)) if db_path is not None else {
        "db_path": None, "connected": False,
        "claims_total": None, "attempts_total": None,
    }

    generated_at = _now_iso()
    payload: dict[str, Any] = {
        "generated_at": generated_at,
        "bulletin_date": generated_at[:10],
        "disclaimer": DISCLAIMER,
        "reporter_rule": REPORTER_RULE,
        "produces_new_claims": False,
        "epistemic_status": EPISTEMIC_STATUS,
        "intake": {
            "inspected": len(inspected),
            "quarantined": len(quarantined),
            "reports": inspected,
        },
        "quarantine": quarantined,
        "soak": soak,
        "catalog_db": db,
    }

    markdown = _render_markdown(payload)

    # (a) arsiv — tarihli, ayni gun tekrar calistirmada guncellenir
    archive = bulletins_dir / f"bulletin_{generated_at[:10]}.md"
    archive.write_text(markdown, encoding="utf-8")

    # (b) canli kopya
    live = reports_dir / "REINMANN_LIVE_BULLETIN.md"
    live.write_text(markdown, encoding="utf-8")

    # (c) makine-okunur akis
    feed = {
        "generated_at": generated_at,
        "bulletin_date": generated_at[:10],
        "disclaimer": DISCLAIMER,
        "epistemic_status": EPISTEMIC_STATUS,
        "produces_new_claims": False,
        "artifacts": {
            "archive": str(archive),
            "live_markdown": str(live),
        },
        "intake": {
            "inspected_count": len(inspected),
            "quarantined_count": len(quarantined),
            "items": [
                {
                    "file": r.get("file"),
                    "sha256": r.get("sha256"),
                    "artifact_hash": r.get("artifact_hash"),
                    "summary_mode": r.get("summary_mode"),
                    "summary": r.get("summary"),
                    "epistemic_status": r.get("epistemic_status"),
                    "requires_oracle_check": r.get("requires_oracle_check"),
                    "inspected_at": r.get("inspected_at"),
                }
                for r in inspected
            ],
            "quarantine": [
                {
                    "file": r.get("file"),
                    "sha256": r.get("sha256"),
                    "reason": r.get("reason"),
                    "epistemic_status": r.get("epistemic_status"),
                    "requires_oracle_check": r.get("requires_oracle_check"),
                }
                for r in quarantined
            ],
        },
        "soak": soak,
        "catalog_db": db,
    }
    (reports_dir / "bulletin_feed.json").write_text(
        json.dumps(feed, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return archive